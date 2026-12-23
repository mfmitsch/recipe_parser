from __future__ import annotations

import asyncio
import ipaddress
import json
import mimetypes
import os
import re
import socket
import uuid
from urllib.parse import urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup
from google import genai
from google.genai import types

from app.models import GROCERY_CATEGORIES, ParsedRecipe, RecipeIngredient, RecipeSection

MAX_DOWNLOAD_BYTES = 3 * 1024 * 1024  # 3 MB
MAX_REDIRECTS = 5
MAX_TEXT_CHARS = 24000
MAX_JSONLD_CHARS = 12000
MAX_IMAGES = 8
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB per image
MAX_TOTAL_IMAGE_BYTES = 25 * 1024 * 1024  # 25 MB total
ALLOWED_IMAGE_MIME_TYPES = frozenset(
    {
        "image/jpeg",
        "image/png",
        "image/webp",
        "image/heic",
        "image/heif",
        "image/gif",
    }
)
DEFAULT_GEMINI_MODEL = "gemini-helium"

SYSTEM_PROMPT = """You are a precise recipe extractor and simplifier.
Given the text (and optional JSON-LD metadata) from a webpage:
1. Completely ignore introductions, personal stories, ads, affiliate links, popups, newsletters, related recipes, and comments.
2. Determine if the page actually contains a cooking or baking recipe. If not, set is_recipe=false and explain briefly in error_reason.
3. Extract a clean, concise title (no site name suffixes like " | Allrecipes").
4. Write a brief 1-2 sentence overview explaining what the dish is. If the recipe has multiple distinct parts/components (e.g., Croutons + Soup, Cake + Frosting, Marinade + Sauce), explicitly name every part in the overview so the cook knows everything included up front.
5. Extract servings and total_time only if explicitly stated on the page; otherwise return null.
6. Structure the recipe into `sections`:
   - If the recipe has distinct components (separate sub-recipes or labeled groups like "For the Croutons" and "For the Soup"), create a SEPARATE section for each component with a concise `name` (e.g. "Croutons", "Soup") and completely separate `ingredients` and `steps` lists. Never combine separate components into one list or add parenthetical labels like "(for croutons)" / "(for soup)" to ingredient names.
   - If the recipe is a straightforward single-part dish, return a single section with `name` set to null.
7. Within each section, rewrite the cooking instructions into clear, simplified, direct, actionable `steps`:
   - Keep every important temperature, timing, and technique detail.
   - Remove filler, anecdotes, and repetitive phrasing.
   - Break long dense paragraphs into bite-sized single-action steps that are easy to read on a phone while cooking.
   - Do NOT include step numbers (like "1." or "Step 1:") at the start of each step.
8. Within each section, list every ingredient in `ingredients` with exact quantities, units, and prep notes in `item` (free of ads, brand promos, or step numbers):
   - Set `step_numbers` to the 1-based step number(s) within THAT section where the ingredient is used (e.g. [2] if used in step 2, or [5, 9] if divided and used in steps 5 and 9).
   - Set `category` to the single best matching grocery aisle from: Produce, Bakery & Bread, Meat & Seafood, Dairy & Eggs, Canned & Jarred, Oils & Sauces, Spices & Seasonings, Grains & Pasta, Frozen, Other.
   - Order the ingredients by the first step they appear in.
"""

NOISE_TAGS = (
    "script",
    "style",
    "noscript",
    "svg",
    "iframe",
    "canvas",
    "nav",
    "footer",
    "aside",
    "form",
    "button",
)

NOISE_CLASS_RE = re.compile(
    r"(?:^|[\s_-])(ad|ads|advert|sponsored|newsletter|subscribe|popup|modal|cookie|"
    r"sidebar|comment|comments|related|share|social|promo|breadcrumb)(?:$|[\s_-])",
    re.IGNORECASE,
)


class RecipeParserError(Exception):
    """Base error for recipe parsing failures."""


class InvalidURLError(RecipeParserError):
    """Raised when the user supplies an invalid or disallowed URL."""


class FetchError(RecipeParserError):
    """Raised when the target page cannot be downloaded."""


class ConfigurationError(RecipeParserError):
    """Raised when the Gemini API key is missing or misconfigured."""


class RecipeExtractionError(RecipeParserError):
    """Raised when Gemini cannot extract a recipe from the page."""


def normalize_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not url:
        raise InvalidURLError("Please enter a recipe URL.")

    # Only prepend https:// if the input has no explicit scheme (avoid turning javascript: into https://javascript:)
    scheme_match = re.match(r"^([a-zA-Z][a-zA-Z0-9+.-]*):(.*)$", url)
    if scheme_match:
        scheme = scheme_match.group(1).lower()
        rest = scheme_match.group(2)
        if scheme not in ("http", "https"):
            # Allow shorthand like "example.com:8080/recipe" where rest starts with port digits
            if not re.match(r"^\d+(/|$)", rest):
                raise InvalidURLError("Only http:// and https:// recipe links are supported.")
            url = f"https://{url}"
        elif not rest.startswith("//"):
            raise InvalidURLError("That doesn't look like a valid web address.")
    else:
        url = f"https://{url}"

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise InvalidURLError("Only http:// and https:// recipe links are supported.")
    if not parsed.hostname or "." not in parsed.hostname:
        raise InvalidURLError("That doesn't look like a valid web address.")

    # Strip fragment so the same recipe URL isn't saved twice with #recipe vs without
    cleaned = parsed._replace(fragment="")
    return urlunparse(cleaned)


def extract_domain(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host or "unknown"


def _is_disallowed_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_host(url: str) -> None:
    hostname = urlparse(url).hostname
    if not hostname:
        raise InvalidURLError("Invalid URL hostname.")

    lowered = hostname.lower()
    if lowered in ("localhost", "localhost.localdomain") or lowered.endswith(".local"):
        raise InvalidURLError("Local and private network URLs are not allowed.")

    # Direct IP literal check
    try:
        if _is_disallowed_ip(hostname):
            raise InvalidURLError("Private or local IP addresses are not allowed.")
        return
    except ValueError:
        pass

    try:
        addr_infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise FetchError(f"Could not resolve hostname '{hostname}'.") from exc

    if not addr_infos:
        raise FetchError(f"Could not resolve hostname '{hostname}'.")

    for info in addr_infos:
        ip_str = info[4][0]
        if _is_disallowed_ip(ip_str):
            raise InvalidURLError("That URL resolves to a private or local network address.")


async def fetch_html(url: str) -> tuple[str, str]:
    """Fetch HTML safely, validating each redirect target against SSRF."""
    current_url = normalize_url(url)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/136.0.0.0 Safari/537.36"
        ),
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,*/*;q=0.8"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
    }

    async with httpx.AsyncClient(
        http2=True,
        timeout=httpx.Timeout(15.0, connect=8.0),
        follow_redirects=False,
        headers=headers,
    ) as client:
        for _ in range(MAX_REDIRECTS + 1):
            await asyncio.to_thread(validate_public_host, current_url)
            try:
                async with client.stream("GET", current_url) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            raise FetchError("The site returned a broken redirect.")
                        current_url = normalize_url(urljoin(current_url, location))
                        continue

                    if response.status_code >= 400:
                        raise FetchError(
                            f"Could not load that recipe page (HTTP {response.status_code}). "
                            "Some sites block automated requests."
                        )

                    content_type = response.headers.get("content-type", "").lower()
                    if content_type and not any(
                        t in content_type for t in ("text/html", "application/xhtml", "text/plain")
                    ):
                        raise FetchError("That link does not appear to be a webpage.")

                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > MAX_DOWNLOAD_BYTES:
                            break
                        chunks.append(chunk)

                    raw_bytes = b"".join(chunks)
                    encoding = response.encoding or "utf-8"
                    return current_url, raw_bytes.decode(encoding, errors="replace")
            except RecipeParserError:
                raise
            except httpx.TimeoutException as exc:
                raise FetchError("Timed out waiting for the recipe site to respond.") from exc
            except httpx.HTTPError as exc:
                raise FetchError(f"Failed to fetch recipe page: {exc}") from exc

    raise FetchError("Too many redirects while loading that recipe page.")


def _find_recipe_jsonld(node: object) -> list[dict]:
    found: list[dict] = []
    if isinstance(node, list):
        for item in node:
            found.extend(_find_recipe_jsonld(item))
    elif isinstance(node, dict):
        raw_type = node.get("@type")
        types_list = raw_type if isinstance(raw_type, list) else [raw_type]
        if any(isinstance(t, str) and t.lower() == "recipe" for t in types_list):
            found.append(node)
        elif "@graph" in node:
            found.extend(_find_recipe_jsonld(node["@graph"]))
    return found


def extract_recipe_context(html: str, url: str) -> str:
    """Extract structured JSON-LD recipe data (if present) plus cleaned visible page text."""
    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        soup = BeautifulSoup(html, "html.parser")

    page_title = soup.title.get_text(" ", strip=True) if soup.title else ""

    # 1. Grab any JSON-LD Recipe blocks before removing script tags
    recipe_ld_blocks: list[dict] = []
    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = script.string or script.get_text()
        if not raw or not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        recipe_ld_blocks.extend(_find_recipe_jsonld(data))

    # 2. Strip scripts, styles, navs, ads, comments
    for tag_name in NOISE_TAGS:
        for el in soup.find_all(tag_name):
            el.decompose()

    for el in list(soup.find_all(True)):
        if getattr(el, "attrs", None) is None:
            continue
        classes = " ".join(el.get("class", []) or [])
        el_id = str(el.get("id", "") or "")
        if (classes and NOISE_CLASS_RE.search(classes)) or (
            el_id and NOISE_CLASS_RE.search(el_id)
        ):
            el.decompose()

    body = soup.body or soup
    raw_text = body.get_text(separator="\n", strip=True)
    # Collapse excessive blank lines and whitespace
    lines = [re.sub(r"\s+", " ", line).strip() for line in raw_text.splitlines()]
    cleaned_lines = [line for line in lines if line]
    cleaned_text = "\n".join(cleaned_lines)[:MAX_TEXT_CHARS]

    parts = [f"URL: {url}"]
    if page_title:
        parts.append(f"PAGE TITLE: {page_title}")

    if recipe_ld_blocks:
        ld_str = json.dumps(recipe_ld_blocks[0], ensure_ascii=False)[:MAX_JSONLD_CHARS]
        parts.append(f"STRUCTURED RECIPE JSON-LD:\n{ld_str}")

    parts.append(f"CLEANED PAGE TEXT:\n{cleaned_text}")
    return "\n\n".join(parts)


def _clean_step_text(step: str) -> str:
    cleaned = re.sub(r"^\s*(?:step\s*)?\d+[.):\-]\s*", "", step.strip(), flags=re.IGNORECASE)
    return cleaned.strip()


def normalize_sections(sections: list[RecipeSection]) -> list[RecipeSection]:
    """Clean steps, validate step references, and sort ingredients by first step used."""
    cleaned_sections: list[RecipeSection] = []

    for section in sections:
        steps = [_clean_step_text(s) for s in section.steps if s and _clean_step_text(s)]
        step_count = len(steps)

        indexed_ingredients: list[tuple[int, int, RecipeIngredient]] = []
        for idx, ing in enumerate(section.ingredients):
            item_text = ing.item.strip()
            if not item_text:
                continue
            valid_steps = sorted(
                {n for n in ing.step_numbers if isinstance(n, int) and 1 <= n <= step_count}
            )
            category = ing.category if ing.category in GROCERY_CATEGORIES else "Other"
            first_step = valid_steps[0] if valid_steps else step_count + 1
            indexed_ingredients.append(
                (
                    first_step,
                    idx,
                    RecipeIngredient(
                        item=item_text,
                        step_numbers=valid_steps,
                        category=category,
                    ),
                )
            )

        indexed_ingredients.sort(key=lambda entry: (entry[0], entry[1]))
        ingredients = [entry[2] for entry in indexed_ingredients]

        if not ingredients and not steps:
            continue

        raw_name = (section.name or "").strip()
        cleaned_sections.append(
            RecipeSection(
                name=raw_name or None,
                ingredients=ingredients,
                steps=steps,
            )
        )

    if len(cleaned_sections) == 1:
        cleaned_sections[0].name = None
    elif len(cleaned_sections) > 1:
        for i, sec in enumerate(cleaned_sections, start=1):
            if not sec.name:
                sec.name = f"Part {i}"

    return cleaned_sections


def _call_gemini_contents_sync(contents: object) -> ParsedRecipe:
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise ConfigurationError(
            "GEMINI_API_KEY is not set. Add your Google Gemini API key to .env "
            "(or your host's environment variables) and restart the server."
        )

    model_name = (os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
    client = genai.Client(api_key=api_key)

    try:
        response = client.models.generate_content(
            model=model_name,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=ParsedRecipe,
                temperature=0.2,
            ),
        )
    except Exception as exc:
        raise RecipeExtractionError(f"Gemini API request failed: {exc}") from exc

    parsed: ParsedRecipe | None = None
    if getattr(response, "parsed", None) is not None and isinstance(
        response.parsed, ParsedRecipe
    ):
        parsed = response.parsed
    else:
        raw_text = (getattr(response, "text", None) or "").strip()
        if not raw_text:
            raise RecipeExtractionError("Gemini returned an empty response.")
        try:
            parsed = ParsedRecipe.model_validate_json(raw_text)
        except Exception as exc:
            raise RecipeExtractionError(
                f"Could not parse structured recipe from Gemini response: {exc}"
            ) from exc

    if not parsed.is_recipe:
        reason = parsed.error_reason or "No recipe was found in that input."
        raise RecipeExtractionError(reason)

    sections = normalize_sections(parsed.sections)
    title = parsed.title.strip() or "Untitled Recipe"
    overview = (parsed.overview or "").strip() or None

    if not sections:
        raise RecipeExtractionError("Could not find ingredients or steps in that recipe.")

    return ParsedRecipe(
        is_recipe=True,
        title=title,
        overview=overview,
        servings=parsed.servings.strip() if parsed.servings else None,
        total_time=parsed.total_time.strip() if parsed.total_time else None,
        sections=sections,
    )


def _call_gemini_sync(context_text: str) -> ParsedRecipe:
    return _call_gemini_contents_sync(
        f"Extract and simplify the recipe from this webpage:\n\n{context_text}"
    )


def _resolve_optional_source(
    source_url: str | None, fallback_kind: str, fallback_label: str
) -> tuple[str, str]:
    raw = (source_url or "").strip()
    if raw:
        normalized = normalize_url(raw)
        return normalized, extract_domain(normalized)
    return f"manual://{fallback_kind}/{uuid.uuid4().hex}", fallback_label


def resolve_image_mime_type(content_type: str | None, filename: str | None) -> str:
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime == "image/jpg":
        mime = "image/jpeg"
    if mime in ALLOWED_IMAGE_MIME_TYPES:
        return mime

    if filename:
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext in ("heic",):
            return "image/heic"
        if ext in ("heif",):
            return "image/heif"
        guessed, _ = mimetypes.guess_type(filename)
        if guessed:
            guessed = "image/jpeg" if guessed == "image/jpg" else guessed.lower()
            if guessed in ALLOWED_IMAGE_MIME_TYPES:
                return guessed

    raise InvalidURLError(
        "Unsupported image format. Please upload JPEG, PNG, WebP, HEIC, or GIF images."
    )


async def parse_recipe_url(raw_url: str) -> tuple[str, str, ParsedRecipe]:
    """Fetch a recipe URL, clean its HTML, and parse/simplify it with Gemini."""
    final_url, html = await fetch_html(raw_url)
    context_text = extract_recipe_context(html, final_url)
    parsed = await asyncio.to_thread(_call_gemini_sync, context_text)
    domain = extract_domain(final_url)
    return final_url, domain, parsed


async def parse_recipe_text(
    raw_text: str, source_url: str | None = None
) -> tuple[str, str, ParsedRecipe]:
    """Parse and simplify a recipe directly from pasted text."""
    lines = [re.sub(r"\s+", " ", line).strip() for line in raw_text.splitlines()]
    cleaned = "\n".join(line for line in lines if line)[:MAX_TEXT_CHARS]
    if len(cleaned) < 15:
        raise InvalidURLError("Please paste more of the recipe text.")

    resolved_url, domain = _resolve_optional_source(source_url, "text", "Pasted text")
    prompt = f"Extract and simplify the recipe from this pasted text:\n\n{cleaned}"
    parsed = await asyncio.to_thread(_call_gemini_contents_sync, prompt)
    return resolved_url, domain, parsed


async def parse_recipe_images(
    images: list[tuple[bytes, str]], source_url: str | None = None
) -> tuple[str, str, ParsedRecipe]:
    """Parse and simplify a recipe from one or more photos or screenshots."""
    if not images:
        raise InvalidURLError("Please select at least one recipe photo or screenshot.")
    if len(images) > MAX_IMAGES:
        raise InvalidURLError(f"Please upload at most {MAX_IMAGES} images at a time.")

    total_bytes = 0
    validated: list[tuple[bytes, str]] = []
    for data, mime_type in images:
        if not data:
            raise InvalidURLError("One of the uploaded images was empty.")
        if len(data) > MAX_IMAGE_BYTES:
            raise InvalidURLError("Each image must be 10 MB or smaller.")
        total_bytes += len(data)
        if total_bytes > MAX_TOTAL_IMAGE_BYTES:
            raise InvalidURLError("Total image upload size must be 25 MB or smaller.")
        if mime_type not in ALLOWED_IMAGE_MIME_TYPES:
            raise InvalidURLError(
                "Unsupported image format. Please upload JPEG, PNG, WebP, HEIC, or GIF images."
            )
        validated.append((data, mime_type))

    fallback_label = "Photo" if len(validated) == 1 else f"{len(validated)} photos"
    resolved_url, domain = _resolve_optional_source(source_url, "photos", fallback_label)

    contents: list[object] = [
        (
            "Extract and simplify the recipe from the attached image(s). "
            "If multiple screenshots, cookbook pages, or both sides of a recipe card are provided, "
            "read all of them carefully in order and combine them into one complete recipe."
        )
    ]
    for idx, (data, mime_type) in enumerate(validated, start=1):
        contents.append(f"Image {idx} of {len(validated)}:")
        contents.append(types.Part.from_bytes(data=data, mime_type=mime_type))

    parsed = await asyncio.to_thread(_call_gemini_contents_sync, contents)
    return resolved_url, domain, parsed
