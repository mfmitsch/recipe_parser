from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from app.models import (
    GROCERY_CATEGORIES,
    GroceryAisleGroup,
    GroceryListItem,
    GroceryListOut,
    RecipeIngredient,
    RecipeOut,
    RecipeSection,
    RecipeSummary,
)

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "recipes.db"
_firestore_client = None


def get_storage_backend() -> str:
    backend = (os.getenv("STORAGE_BACKEND") or "sqlite").strip().lower()
    return "firestore" if backend == "firestore" else "sqlite"


def _use_firestore(db_path: Path | None = None) -> bool:
    # Explicit db_path argument always targets SQLite (e.g. unit tests)
    if db_path is not None:
        return False
    return get_storage_backend() == "firestore"


def _get_firestore_collection_name() -> str:
    return (os.getenv("FIRESTORE_COLLECTION") or "recipes").strip() or "recipes"


def _get_firestore_client():
    global _firestore_client
    if _firestore_client is None:
        from google.cloud import firestore

        database = (os.getenv("FIRESTORE_DATABASE") or "(default)").strip() or "(default)"
        project = (os.getenv("GOOGLE_CLOUD_PROJECT") or os.getenv("GCP_PROJECT") or "").strip()
        kwargs: dict[str, object] = {"database": database}
        if project:
            kwargs["project"] = project
        _firestore_client = firestore.Client(**kwargs)
    return _firestore_client


def _doc_to_recipe(data: dict) -> RecipeOut:
    raw_sections = data.get("sections") or []
    sections = [RecipeSection.model_validate(item) for item in raw_sections]
    return RecipeOut(
        id=int(data["id"]),
        title=str(data["title"]),
        overview=data.get("overview"),
        source_url=str(data["source_url"]),
        source_domain=str(data["source_domain"]),
        servings=data.get("servings"),
        total_time=data.get("total_time"),
        sections=sections,
        created_at=str(data["created_at"]),
        updated_at=str(data["updated_at"]),
    )


def _doc_to_summary(data: dict) -> RecipeSummary:
    recipe = _doc_to_recipe(data)
    return RecipeSummary(
        id=recipe.id,
        title=recipe.title,
        source_url=recipe.source_url,
        source_domain=recipe.source_domain,
        servings=recipe.servings,
        total_time=recipe.total_time,
        section_count=len(recipe.sections),
        ingredient_count=sum(len(s.ingredients) for s in recipe.sections),
        step_count=sum(len(s.steps) for s in recipe.sections),
        created_at=recipe.created_at,
        updated_at=recipe.updated_at,
    )


def _allocate_firestore_id(client) -> int:
    counter_ref = client.collection("meta").document("recipe_counter")
    transaction = client.transaction()

    def _increment(tx):
        snap = counter_ref.get(transaction=tx)
        current = int((snap.to_dict() or {}).get("next_id", 1)) if snap.exists else 1
        tx.set(counter_ref, {"next_id": current + 1})
        return current

    try:
        from google.cloud import firestore

        return int(firestore.transactional(_increment)(transaction))
    except ImportError:
        return int(_increment(transaction))


def _find_firestore_doc_by_url(collection, source_url: str):
    try:
        from google.cloud.firestore_v1.base_query import FieldFilter

        query = collection.where(filter=FieldFilter("source_url", "==", source_url)).limit(1)
    except Exception:
        query = collection.where("source_url", "==", source_url).limit(1)
    for snap in query.stream():
        return snap
    return None


def get_db_path() -> Path:
    env_path = os.getenv("DB_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    if _use_firestore(db_path):
        # Verify Firestore client can initialize; collections are created on first write
        _get_firestore_client()
        return

    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS recipes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                overview TEXT,
                source_url TEXT NOT NULL UNIQUE,
                source_domain TEXT NOT NULL,
                servings TEXT,
                total_time TEXT,
                ingredients_json TEXT NOT NULL,
                steps_json TEXT NOT NULL,
                sections_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        # Migrate existing databases safely
        existing_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(recipes)").fetchall()
        }
        if "overview" not in existing_cols:
            conn.execute("ALTER TABLE recipes ADD COLUMN overview TEXT")
        if "sections_json" not in existing_cols:
            conn.execute("ALTER TABLE recipes ADD COLUMN sections_json TEXT")

        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_recipes_updated_at ON recipes(updated_at DESC)"
        )


def _deserialize_sections(row: sqlite3.Row) -> list[RecipeSection]:
    raw_sections = row["sections_json"]
    if raw_sections:
        data = json.loads(raw_sections)
        return [RecipeSection.model_validate(item) for item in data]

    # Legacy fallback for rows saved before sections_json existed
    legacy_ingredients = json.loads(row["ingredients_json"])
    legacy_steps = json.loads(row["steps_json"])
    return [
        RecipeSection(
            name=None,
            ingredients=[RecipeIngredient(item=i, step_numbers=[]) for i in legacy_ingredients],
            steps=legacy_steps,
        )
    ]


def _row_to_recipe(row: sqlite3.Row) -> RecipeOut:
    return RecipeOut(
        id=row["id"],
        title=row["title"],
        overview=row["overview"],
        source_url=row["source_url"],
        source_domain=row["source_domain"],
        servings=row["servings"],
        total_time=row["total_time"],
        sections=_deserialize_sections(row),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_summary(row: sqlite3.Row) -> RecipeSummary:
    sections = _deserialize_sections(row)
    ingredient_count = sum(len(s.ingredients) for s in sections)
    step_count = sum(len(s.steps) for s in sections)
    return RecipeSummary(
        id=row["id"],
        title=row["title"],
        source_url=row["source_url"],
        source_domain=row["source_domain"],
        servings=row["servings"],
        total_time=row["total_time"],
        section_count=len(sections),
        ingredient_count=ingredient_count,
        step_count=step_count,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def upsert_recipe(
    *,
    title: str,
    overview: str | None = None,
    source_url: str,
    source_domain: str,
    servings: str | None,
    total_time: str | None,
    sections: list[RecipeSection],
    db_path: Path | None = None,
) -> RecipeOut:
    now = datetime.now(timezone.utc).isoformat()
    if _use_firestore(db_path):
        client = _get_firestore_client()
        collection = client.collection(_get_firestore_collection_name())
        existing_snap = _find_firestore_doc_by_url(collection, source_url)
        if existing_snap is not None and existing_snap.exists:
            existing_data = existing_snap.to_dict() or {}
            recipe_id = int(existing_data["id"])
            created_at = str(existing_data.get("created_at") or now)
        else:
            recipe_id = _allocate_firestore_id(client)
            created_at = now

        doc_data = {
            "id": recipe_id,
            "title": title,
            "overview": overview,
            "source_url": source_url,
            "source_domain": source_domain,
            "servings": servings,
            "total_time": total_time,
            "sections": [s.model_dump() for s in sections],
            "created_at": created_at,
            "updated_at": now,
        }
        collection.document(str(recipe_id)).set(doc_data)
        return _doc_to_recipe(doc_data)

    flat_ingredients = [ing.item for sec in sections for ing in sec.ingredients]
    flat_steps = [step for sec in sections for step in sec.steps]
    ingredients_json = json.dumps(flat_ingredients, ensure_ascii=False)
    steps_json = json.dumps(flat_steps, ensure_ascii=False)
    sections_json = json.dumps([s.model_dump() for s in sections], ensure_ascii=False)

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO recipes (
                title, overview, source_url, source_domain, servings, total_time,
                ingredients_json, steps_json, sections_json, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_url) DO UPDATE SET
                title = excluded.title,
                overview = excluded.overview,
                source_domain = excluded.source_domain,
                servings = excluded.servings,
                total_time = excluded.total_time,
                ingredients_json = excluded.ingredients_json,
                steps_json = excluded.steps_json,
                sections_json = excluded.sections_json,
                updated_at = excluded.updated_at
            """,
            (
                title,
                overview,
                source_url,
                source_domain,
                servings,
                total_time,
                ingredients_json,
                steps_json,
                sections_json,
                now,
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM recipes WHERE source_url = ?",
            (source_url,),
        ).fetchone()
        assert row is not None
        return _row_to_recipe(row)


def list_recipes(db_path: Path | None = None) -> list[RecipeSummary]:
    if _use_firestore(db_path):
        client = _get_firestore_client()
        collection = client.collection(_get_firestore_collection_name())
        summaries = [
            _doc_to_summary(snap.to_dict())
            for snap in collection.stream()
            if snap.exists and snap.to_dict()
        ]
        summaries.sort(key=lambda s: (s.updated_at, s.id), reverse=True)
        return summaries

    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM recipes ORDER BY updated_at DESC, id DESC"
        ).fetchall()
        return [_row_to_summary(row) for row in rows]


def get_recipe(recipe_id: int, db_path: Path | None = None) -> RecipeOut | None:
    if _use_firestore(db_path):
        client = _get_firestore_client()
        snap = client.collection(_get_firestore_collection_name()).document(str(recipe_id)).get()
        if not snap.exists:
            return None
        data = snap.to_dict()
        return _doc_to_recipe(data) if data else None

    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM recipes WHERE id = ?",
            (recipe_id,),
        ).fetchone()
        return _row_to_recipe(row) if row else None


def get_recipes_by_ids(
    recipe_ids: list[int], db_path: Path | None = None
) -> tuple[list[RecipeOut], list[RecipeSummary]]:
    unique_ids: list[int] = []
    seen: set[int] = set()
    for rid in recipe_ids:
        if rid not in seen:
            seen.add(rid)
            unique_ids.append(rid)

    if not unique_ids:
        return [], []

    if _use_firestore(db_path):
        client = _get_firestore_client()
        collection = client.collection(_get_firestore_collection_name())
        recipes_out: list[RecipeOut] = []
        summaries_out: list[RecipeSummary] = []
        for rid in unique_ids:
            snap = collection.document(str(rid)).get()
            if snap.exists and snap.to_dict():
                data = snap.to_dict()
                recipes_out.append(_doc_to_recipe(data))
                summaries_out.append(_doc_to_summary(data))
        return recipes_out, summaries_out

    placeholders = ",".join("?" for _ in unique_ids)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM recipes WHERE id IN ({placeholders})",
            unique_ids,
        ).fetchall()

    rows_by_id = {row["id"]: row for row in rows}
    ordered_rows = [rows_by_id[rid] for rid in unique_ids if rid in rows_by_id]
    return [_row_to_recipe(r) for r in ordered_rows], [_row_to_summary(r) for r in ordered_rows]


_MEASURED_START_RE = re.compile(r"^\s*(?:\d|[\u00bc-\u00be\u2150-\u215e])")
_SORT_PREFIX_RE = re.compile(
    r"^\s*(?:[\d/.\-\u00bc-\u00be\u2150-\u215e]+\s*)+"
    r"(?:\([^)]*\)\s*)?"
    r"(?:(?:tbsp|tablespoons?|tsp|teaspoons?|cups?|oz|ounces?|lbs?|pounds?|g|grams?|kg|"
    r"ml|l|liters?|cans?|cloves?|pinch(?:es)?|dash(?:es)?|small|medium|large|packed|fresh|"
    r"dried|grated|chopped|minced|sliced|diced|whole|low-sodium|extra-virgin)\.?\s+)*",
    re.IGNORECASE,
)


def _ingredient_sort_key(item: str) -> str:
    stripped = _SORT_PREFIX_RE.sub("", item).strip().lower()
    return stripped or item.strip().lower()


def build_grocery_list(
    recipes: list[RecipeOut], summaries: list[RecipeSummary]
) -> GroceryListOut:
    """Combine ingredients from multiple recipes into an aisle-grouped shopping list.

    Deduplicates identical unmeasured staples (e.g. 'Kosher salt') while preserving
    separate measured quantities and sorting similar items next to each other.
    """
    aisle_buckets: dict[str, list[GroceryListItem]] = {cat: [] for cat in GROCERY_CATEGORIES}
    unmeasured_index: dict[tuple[str, str], GroceryListItem] = {}
    multi_recipe = len(recipes) > 1

    for recipe in recipes:
        multi_part = len(recipe.sections) > 1
        for sec_idx, sec in enumerate(recipe.sections):
            if multi_recipe:
                source_label = recipe.title
            elif multi_part:
                source_label = sec.name or f"Part {sec_idx + 1}"
            else:
                source_label = recipe.title

            for ing in sec.ingredients:
                category = ing.category if ing.category in aisle_buckets else "Other"
                item_text = ing.item.strip()
                if not item_text:
                    continue

                is_measured = bool(_MEASURED_START_RE.match(item_text))
                if not is_measured:
                    dedupe_key = (category, item_text.lower())
                    existing = unmeasured_index.get(dedupe_key)
                    if existing is not None:
                        if source_label not in existing.sources:
                            existing.sources.append(source_label)
                        continue
                    entry = GroceryListItem(
                        item=item_text,
                        category=category,
                        sources=[source_label],
                    )
                    unmeasured_index[dedupe_key] = entry
                    aisle_buckets[category].append(entry)
                else:
                    aisle_buckets[category].append(
                        GroceryListItem(
                            item=item_text,
                            category=category,
                            sources=[source_label],
                        )
                    )

    aisles: list[GroceryAisleGroup] = []
    total_items = 0
    for cat in GROCERY_CATEGORIES:
        items = aisle_buckets[cat]
        if not items:
            continue
        items.sort(key=lambda entry: (_ingredient_sort_key(entry.item), entry.item.lower()))
        aisles.append(GroceryAisleGroup(aisle=cat, items=items))
        total_items += len(items)

    return GroceryListOut(
        recipes=summaries,
        aisles=aisles,
        total_items=total_items,
    )


def delete_recipe(recipe_id: int, db_path: Path | None = None) -> bool:
    if _use_firestore(db_path):
        client = _get_firestore_client()
        doc_ref = client.collection(_get_firestore_collection_name()).document(str(recipe_id))
        snap = doc_ref.get()
        if not snap.exists:
            return False
        doc_ref.delete()
        return True

    with get_connection(db_path) as conn:
        cursor = conn.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))
        return cursor.rowcount > 0
