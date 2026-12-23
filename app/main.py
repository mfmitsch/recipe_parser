from __future__ import annotations

import hmac
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import db
from app.models import (
    GroceryListOut,
    ParseRecipeRequest,
    ParseRecipeTextRequest,
    RecipeOut,
    RecipeSummary,
)
from app.parser import (
    ConfigurationError,
    FetchError,
    InvalidURLError,
    MAX_IMAGE_BYTES,
    MAX_IMAGES,
    RecipeExtractionError,
    parse_recipe_images,
    parse_recipe_text,
    parse_recipe_url,
    resolve_image_mime_type,
)

load_dotenv()

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="Simmer — Simple Recipe Parser",
    version="1.0.0",
    lifespan=lifespan,
)


def verify_access(x_app_password: str | None = Header(default=None)) -> None:
    expected = (os.getenv("APP_PASSWORD") or "").strip()
    if not expected:
        return
    provided = (x_app_password or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Passcode required.",
        )


@app.get("/api/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "storage_backend": db.get_storage_backend(),
        "gemini_configured": bool((os.getenv("GEMINI_API_KEY") or "").strip()),
        "password_protected": bool((os.getenv("APP_PASSWORD") or "").strip()),
    }


@app.get("/api/recipes", response_model=list[RecipeSummary], dependencies=[Depends(verify_access)])
def api_list_recipes() -> list[RecipeSummary]:
    return db.list_recipes()


@app.get(
    "/api/recipes/grocery-list",
    response_model=GroceryListOut,
    dependencies=[Depends(verify_access)],
)
def api_grocery_list(
    ids: str = Query(..., description="Comma-separated recipe IDs, e.g. '1,2,3'"),
) -> GroceryListOut:
    recipe_ids: list[int] = []
    for raw in ids.split(","):
        cleaned = raw.strip()
        if not cleaned:
            continue
        if not cleaned.isdigit():
            raise HTTPException(status_code=400, detail="Recipe IDs must be positive integers.")
        recipe_ids.append(int(cleaned))

    if not recipe_ids:
        raise HTTPException(status_code=400, detail="Select at least one recipe.")

    recipes, summaries = db.get_recipes_by_ids(recipe_ids)
    if not recipes:
        raise HTTPException(status_code=404, detail="No matching recipes found.")
    return db.build_grocery_list(recipes, summaries)


@app.get(
    "/api/recipes/{recipe_id}",
    response_model=RecipeOut,
    dependencies=[Depends(verify_access)],
)
def api_get_recipe(recipe_id: int) -> RecipeOut:
    recipe = db.get_recipe(recipe_id)
    if not recipe:
        raise HTTPException(status_code=404, detail="Recipe not found.")
    return recipe


@app.post(
    "/api/recipes/parse",
    response_model=RecipeOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_access)],
)
async def api_parse_recipe(payload: ParseRecipeRequest) -> RecipeOut:
    try:
        final_url, domain, parsed = await parse_recipe_url(payload.url)
    except InvalidURLError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RecipeExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return db.upsert_recipe(
        title=parsed.title,
        overview=parsed.overview,
        source_url=final_url,
        source_domain=domain,
        servings=parsed.servings,
        total_time=parsed.total_time,
        sections=parsed.sections,
    )


@app.post(
    "/api/recipes/parse-text",
    response_model=RecipeOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_access)],
)
async def api_parse_recipe_text(payload: ParseRecipeTextRequest) -> RecipeOut:
    try:
        final_url, domain, parsed = await parse_recipe_text(
            payload.text, source_url=payload.source_url
        )
    except InvalidURLError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RecipeExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return db.upsert_recipe(
        title=parsed.title,
        overview=parsed.overview,
        source_url=final_url,
        source_domain=domain,
        servings=parsed.servings,
        total_time=parsed.total_time,
        sections=parsed.sections,
    )


@app.post(
    "/api/recipes/parse-images",
    response_model=RecipeOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_access)],
)
async def api_parse_recipe_images(
    images: list[UploadFile] = File(...),
    source_url: str | None = Form(default=None),
) -> RecipeOut:
    if not images:
        raise HTTPException(status_code=400, detail="Please upload at least one image.")
    if len(images) > MAX_IMAGES:
        raise HTTPException(
            status_code=400, detail=f"Please upload at most {MAX_IMAGES} images at a time."
        )

    payload_images: list[tuple[bytes, str]] = []
    try:
        for upload in images:
            mime_type = resolve_image_mime_type(upload.content_type, upload.filename)
            data = await upload.read(MAX_IMAGE_BYTES + 1)
            if len(data) > MAX_IMAGE_BYTES:
                raise InvalidURLError("Each image must be 10 MB or smaller.")
            payload_images.append((data, mime_type))

        final_url, domain, parsed = await parse_recipe_images(
            payload_images, source_url=source_url
        )
    except InvalidURLError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RecipeExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return db.upsert_recipe(
        title=parsed.title,
        overview=parsed.overview,
        source_url=final_url,
        source_domain=domain,
        servings=parsed.servings,
        total_time=parsed.total_time,
        sections=parsed.sections,
    )


@app.delete(
    "/api/recipes/{recipe_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_access)],
)
def api_delete_recipe(recipe_id: int) -> Response:
    deleted = db.delete_recipe(recipe_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Recipe not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# Serve PWA root files (service worker must be at root scope `/sw.js`)
@app.get("/sw.js", include_in_schema=False)
def service_worker() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/manifest.webmanifest", include_in_schema=False)
def web_manifest() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "manifest.webmanifest",
        media_type="application/manifest+json",
        headers={"Cache-Control": "no-cache"},
    )


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-cache"},
    )
