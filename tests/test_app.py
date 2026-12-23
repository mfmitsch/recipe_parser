from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db, parser
from app.main import app
from app.models import ParsedRecipe, RecipeIngredient, RecipeSection


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "test_recipes.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    db.init_db(db_file)
    with TestClient(app) as c:
        yield c


def test_normalize_url_adds_https_and_strips_fragment():
    assert parser.normalize_url("example.com/pasta#recipe") == "https://example.com/pasta"
    assert parser.normalize_url("https://www.seriouseats.com/tacos") == "https://www.seriouseats.com/tacos"


def test_normalize_url_rejects_bad_schemes():
    with pytest.raises(parser.InvalidURLError):
        parser.normalize_url("file:///etc/passwd")
    with pytest.raises(parser.InvalidURLError):
        parser.normalize_url("javascript:alert(1)")


def test_validate_public_host_blocks_private_and_localhost():
    for bad in [
        "http://localhost:8000/secret",
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "http://192.168.1.1/",
    ]:
        with pytest.raises(parser.InvalidURLError):
            parser.validate_public_host(bad)


def test_extract_recipe_context_keeps_jsonld_and_strips_ads():
    ld = {
        "@context": "https://schema.org",
        "@type": "Recipe",
        "name": "Garlic Butter Pasta",
        "recipeIngredient": ["8 oz spaghetti", "3 tbsp butter", "4 cloves garlic"],
        "recipeInstructions": ["Boil pasta.", "Melt butter with garlic and toss."],
    }
    html = f"""
    <html>
      <head>
        <title>Garlic Butter Pasta | FoodBlog</title>
        <script type="application/ld+json">{json.dumps(ld)}</script>
        <style>.ad {{ display: block; }}</style>
      </head>
      <body>
        <nav>Home | About | Shop</nav>
        <div class="ad-banner">BUY THIS BLENDER NOW!</div>
        <main>
          <h1>Garlic Butter Pasta</h1>
          <p>Boil pasta, then toss with garlic butter.</p>
        </main>
        <section class="comments-section">User123: Loved it!</section>
        <footer>Copyright FoodBlog</footer>
      </body>
    </html>
    """
    ctx = parser.extract_recipe_context(html, "https://foodblog.example/garlic-pasta")
    assert "STRUCTURED RECIPE JSON-LD:" in ctx
    assert "Garlic Butter Pasta" in ctx
    assert "8 oz spaghetti" in ctx
    assert "BUY THIS BLENDER NOW!" not in ctx
    assert "User123: Loved it!" not in ctx


def test_clean_step_text_strips_leading_numbers():
    assert parser._clean_step_text("1. Preheat oven to 400°F.") == "Preheat oven to 400°F."
    assert parser._clean_step_text("Step 2: Whisk eggs and milk.") == "Whisk eggs and milk."


def test_normalize_sections_orders_ingredients_by_step_and_validates_bounds():
    raw = [
        RecipeSection(
            name="Croutons",
            ingredients=[
                RecipeIngredient(
                    item="Kosher salt", step_numbers=[2, 99], category="Spices & Seasonings"
                ),
                RecipeIngredient(
                    item="8 oz ciabatta", step_numbers=[1, 1], category="Bakery & Bread"
                ),
                RecipeIngredient(item="Extra parsley", step_numbers=[], category="Produce"),
            ],
            steps=["1. Toss ciabatta with oil.", "2. Season with salt and bake."],
        ),
        RecipeSection(
            name="Soup",
            ingredients=[
                RecipeIngredient(item="1/2 cup cream", step_numbers=[2], category="Dairy & Eggs"),
                RecipeIngredient(item="1 onion", step_numbers=[1], category="Produce"),
            ],
            steps=["Sauté onion.", "Stir in cream."],
        ),
    ]
    cleaned = parser.normalize_sections(raw)
    assert [s.name for s in cleaned] == ["Croutons", "Soup"]
    assert [(i.item, i.step_numbers, i.category) for i in cleaned[0].ingredients] == [
        ("8 oz ciabatta", [1], "Bakery & Bread"),
        ("Kosher salt", [2], "Spices & Seasonings"),
        ("Extra parsley", [], "Produce"),
    ]
    assert cleaned[0].steps == ["Toss ciabatta with oil.", "Season with salt and bake."]
    assert [(i.item, i.step_numbers, i.category) for i in cleaned[1].ingredients] == [
        ("1 onion", [1], "Produce"),
        ("1/2 cup cream", [2], "Dairy & Eggs"),
    ]


def test_parse_save_list_get_and_delete_recipe(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    async def fake_parse_recipe_url(raw_url: str):
        return (
            "https://cooking.example/soup-and-croutons",
            "cooking.example",
            ParsedRecipe(
                is_recipe=True,
                title="Creamy Tomato Soup with Croutons",
                overview="A creamy tomato soup served with crispy homemade croutons. Made in two parts: Croutons and Soup.",
                servings="4 servings",
                total_time="45 min",
                sections=[
                    RecipeSection(
                        name="Croutons",
                        ingredients=[
                            RecipeIngredient(
                                item="8 oz ciabatta, cubed",
                                step_numbers=[1],
                                category="Bakery & Bread",
                            ),
                            RecipeIngredient(
                                item="2 tbsp olive oil",
                                step_numbers=[1],
                                category="Oils & Sauces",
                            ),
                        ],
                        steps=["Toss ciabatta with olive oil and bake until crisp."],
                    ),
                    RecipeSection(
                        name="Soup",
                        ingredients=[
                            RecipeIngredient(
                                item="1 can tomatoes",
                                step_numbers=[1],
                                category="Canned & Jarred",
                            ),
                            RecipeIngredient(
                                item="1/2 cup cream",
                                step_numbers=[2],
                                category="Dairy & Eggs",
                            ),
                        ],
                        steps=[
                            "Simmer tomatoes until thickened.",
                            "Stir in cream and serve topped with croutons.",
                        ],
                    ),
                ],
            ),
        )

    monkeypatch.setattr("app.main.parse_recipe_url", fake_parse_recipe_url)

    # Empty initially
    resp = client.get("/api/recipes")
    assert resp.status_code == 200
    assert resp.json() == []

    # Parse & save
    resp = client.post(
        "/api/recipes/parse", json={"url": "https://cooking.example/soup-and-croutons"}
    )
    assert resp.status_code == 201
    created = resp.json()
    assert created["title"] == "Creamy Tomato Soup with Croutons"
    assert "two parts: Croutons and Soup" in created["overview"]
    assert created["source_domain"] == "cooking.example"
    assert len(created["sections"]) == 2
    assert created["sections"][0]["name"] == "Croutons"
    assert created["sections"][0]["ingredients"][0]["step_numbers"] == [1]
    assert created["sections"][0]["ingredients"][0]["category"] == "Bakery & Bread"
    assert created["sections"][1]["name"] == "Soup"
    recipe_id = created["id"]

    # Upsert same URL updates existing row instead of duplicating
    resp_again = client.post(
        "/api/recipes/parse", json={"url": "https://cooking.example/soup-and-croutons"}
    )
    assert resp_again.status_code == 201
    assert resp_again.json()["id"] == recipe_id

    # List returns 1 summary with aggregated counts
    list_resp = client.get("/api/recipes")
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert len(items) == 1
    assert items[0]["section_count"] == 2
    assert items[0]["ingredient_count"] == 4
    assert items[0]["step_count"] == 3

    # Get by ID
    get_resp = client.get(f"/api/recipes/{recipe_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["title"] == "Creamy Tomato Soup with Croutons"

    # Delete
    del_resp = client.delete(f"/api/recipes/{recipe_id}")
    assert del_resp.status_code == 204
    assert client.get(f"/api/recipes/{recipe_id}").status_code == 404


def test_legacy_db_migration_preserves_existing_rows(tmp_path: Path):
    import sqlite3

    db_file = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        """
        CREATE TABLE recipes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            source_url TEXT NOT NULL UNIQUE,
            source_domain TEXT NOT NULL,
            servings TEXT,
            total_time TEXT,
            ingredients_json TEXT NOT NULL,
            steps_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        INSERT INTO recipes (
            title, source_url, source_domain, servings, total_time,
            ingredients_json, steps_json, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Old Toast",
            "https://example.com/toast",
            "example.com",
            "1 serving",
            "5 min",
            json.dumps(["2 slices bread", "1 tbsp butter"]),
            json.dumps(["Toast bread.", "Spread butter."]),
            "2026-01-01T00:00:00+00:00",
            "2026-01-01T00:00:00+00:00",
        ),
    )
    conn.commit()
    conn.close()

    db.init_db(db_file)
    recipe = db.get_recipe(1, db_path=db_file)
    assert recipe is not None
    assert recipe.overview is None
    assert len(recipe.sections) == 1
    assert recipe.sections[0].name is None
    assert [i.item for i in recipe.sections[0].ingredients] == ["2 slices bread", "1 tbsp butter"]
    assert recipe.sections[0].steps == ["Toast bread.", "Spread butter."]


def test_optional_app_password_protection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "auth_recipes.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    monkeypatch.setenv("APP_PASSWORD", "kitchen-secret")
    db.init_db(db_file)

    with TestClient(app) as c:
        assert c.get("/api/health").json()["password_protected"] is True
        assert c.get("/api/recipes").status_code == 401
        assert c.get("/api/recipes", headers={"X-App-Password": "wrong"}).status_code == 401
        assert c.get("/api/recipes", headers={"X-App-Password": "kitchen-secret"}).status_code == 200


def test_pwa_routes_served(client: TestClient):
    assert client.get("/").status_code == 200
    assert client.get("/manifest.webmanifest").status_code == 200
    assert client.get("/sw.js").status_code == 200
    assert client.get("/static/icon-192.png").status_code == 200
    assert client.get("/static/icon-512.png").status_code == 200


def test_extract_recipe_context_from_saved_delish_fixture():
    fixture_path = Path(__file__).parent / "fixtures" / "delish_tomato_soup.html"
    if not fixture_path.exists():
        pytest.skip("Local Delish HTML fixture not present")
    html = fixture_path.read_text(encoding="utf-8")
    url = "https://www.delish.com/cooking/recipe-ideas/a45794767/creamy-white-bean-tomato-soup-recipe/"

    ctx = parser.extract_recipe_context(html, url)

    assert "STRUCTURED RECIPE JSON-LD:" in ctx
    assert "Creamy White Bean Tomato Soup" in ctx
    assert "ciabatta" in ctx.lower()
    assert "cannellini" in ctx.lower()
    assert "croutons" in ctx.lower()


def test_cumulative_grocery_list_combines_recipes_and_dedupes_unmeasured_staples(
    client: TestClient,
):
    r1 = db.upsert_recipe(
        title="Tomato Soup",
        overview="Soup with croutons.",
        source_url="https://example.com/soup",
        source_domain="example.com",
        servings="4",
        total_time="45 min",
        sections=[
            RecipeSection(
                name="Croutons",
                ingredients=[
                    RecipeIngredient(
                        item="8 oz ciabatta", step_numbers=[1], category="Bakery & Bread"
                    ),
                    RecipeIngredient(
                        item="2 tbsp olive oil", step_numbers=[1], category="Oils & Sauces"
                    ),
                    RecipeIngredient(
                        item="Kosher salt", step_numbers=[1], category="Spices & Seasonings"
                    ),
                ],
                steps=["Bake croutons."],
            ),
            RecipeSection(
                name="Soup",
                ingredients=[
                    RecipeIngredient(item="1 yellow onion", step_numbers=[1], category="Produce"),
                    RecipeIngredient(
                        item="Kosher salt", step_numbers=[1], category="Spices & Seasonings"
                    ),
                ],
                steps=["Simmer soup."],
            ),
        ],
    )
    r2 = db.upsert_recipe(
        title="Garlic Pasta",
        overview="Quick garlic pasta.",
        source_url="https://example.com/pasta",
        source_domain="example.com",
        servings="2",
        total_time="20 min",
        sections=[
            RecipeSection(
                name=None,
                ingredients=[
                    RecipeIngredient(item="1 yellow onion", step_numbers=[1], category="Produce"),
                    RecipeIngredient(
                        item="1 tbsp olive oil", step_numbers=[1], category="Oils & Sauces"
                    ),
                    RecipeIngredient(
                        item="Kosher salt", step_numbers=[1], category="Spices & Seasonings"
                    ),
                    RecipeIngredient(
                        item="12 oz spaghetti", step_numbers=[1], category="Grains & Pasta"
                    ),
                ],
                steps=["Boil pasta and toss."],
            )
        ],
    )

    resp = client.get(f"/api/recipes/grocery-list?ids={r1.id},{r2.id}")
    assert resp.status_code == 200
    data = resp.json()

    assert [r["title"] for r in data["recipes"]] == ["Tomato Soup", "Garlic Pasta"]
    assert [g["aisle"] for g in data["aisles"]] == [
        "Produce",
        "Bakery & Bread",
        "Oils & Sauces",
        "Spices & Seasonings",
        "Grains & Pasta",
    ]

    by_aisle = {g["aisle"]: g["items"] for g in data["aisles"]}
    # Measured items stay separate (need 2 onions total, 2 tbsp + 1 tbsp olive oil)
    assert len(by_aisle["Produce"]) == 2
    assert len(by_aisle["Oils & Sauces"]) == 2
    # Unmeasured staple 'Kosher salt' deduplicated across all sections & recipes
    assert len(by_aisle["Spices & Seasonings"]) == 1
    assert by_aisle["Spices & Seasonings"][0]["item"] == "Kosher salt"
    assert by_aisle["Spices & Seasonings"][0]["sources"] == ["Tomato Soup", "Garlic Pasta"]

    # Bad IDs rejected cleanly
    assert client.get("/api/recipes/grocery-list?ids=abc").status_code == 400
    assert client.get("/api/recipes/grocery-list?ids=9999").status_code == 404


def test_parse_recipe_text_with_and_without_source_url(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    call_count = 0

    def fake_call_gemini_contents(contents):
        nonlocal call_count
        call_count += 1
        return ParsedRecipe(
            is_recipe=True,
            title=f"Pasted Recipe {call_count}",
            overview="Simple pasted recipe.",
            sections=[
                RecipeSection(
                    name=None,
                    ingredients=[
                        RecipeIngredient(item="2 eggs", step_numbers=[1], category="Dairy & Eggs")
                    ],
                    steps=["Scramble eggs."],
                )
            ],
        )

    monkeypatch.setattr("app.parser._call_gemini_contents_sync", fake_call_gemini_contents)

    # First pasted recipe without source_url
    r1 = client.post(
        "/api/recipes/parse-text",
        json={"text": "Ingredients: 2 eggs. Steps: Scramble eggs in butter."},
    )
    assert r1.status_code == 201
    d1 = r1.json()
    assert d1["source_domain"] == "Pasted text"
    assert d1["source_url"].startswith("manual://text/")

    # Second pasted recipe without source_url must NOT overwrite the first
    r2 = client.post(
        "/api/recipes/parse-text",
        json={"text": "Ingredients: 2 eggs, cheese. Steps: Make omelette."},
    )
    assert r2.status_code == 201
    assert r2.json()["id"] != d1["id"]

    # Pasted recipe with source_url (e.g. from 403 fallback) keeps real URL + domain
    r3 = client.post(
        "/api/recipes/parse-text",
        json={
            "text": "Ingredients: 2 eggs. Steps: Poach gently.",
            "source_url": "https://www.allrecipes.com/recipe/123/poached-eggs/",
        },
    )
    assert r3.status_code == 201
    assert r3.json()["source_domain"] == "allrecipes.com"
    assert r3.json()["source_url"] == "https://www.allrecipes.com/recipe/123/poached-eggs/"


def test_parse_multiple_recipe_images_and_validation(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    captured_contents = []

    def fake_call_gemini_contents(contents):
        captured_contents.append(contents)
        return ParsedRecipe(
            is_recipe=True,
            title="Grandma's Note Card Brownies",
            overview="Fudgy brownies from a two-sided recipe card.",
            sections=[
                RecipeSection(
                    name=None,
                    ingredients=[
                        RecipeIngredient(
                            item="1 cup cocoa powder", step_numbers=[1], category="Other"
                        )
                    ],
                    steps=["Mix ingredients and bake at 350°F for 25 minutes."],
                )
            ],
        )

    monkeypatch.setattr("app.parser._call_gemini_contents_sync", fake_call_gemini_contents)

    # Upload 2 images (e.g. front + back of a note card, including HEIC with generic content-type)
    resp = client.post(
        "/api/recipes/parse-images",
        files=[
            ("images", ("card_front.jpg", b"\xff\xd8\xff\xe0fake-jpeg-front", "image/jpeg")),
            ("images", ("card_back.heic", b"fake-heic-back", "application/octet-stream")),
        ],
    )
    assert resp.status_code == 201
    created = resp.json()
    assert created["title"] == "Grandma's Note Card Brownies"
    assert created["source_domain"] == "2 photos"
    assert created["source_url"].startswith("manual://photos/")
    assert len(captured_contents) == 1
    # Prompt + ("Image 1 of 2:", Part) + ("Image 2 of 2:", Part) = 5 items
    assert len(captured_contents[0]) == 5

    # Unsupported file type returns 400
    bad_resp = client.post(
        "/api/recipes/parse-images",
        files=[("images", ("notes.pdf", b"%PDF-1.4", "application/pdf"))],
    )
    assert bad_resp.status_code == 400


def test_firestore_storage_backend_crud_and_grocery_list(monkeypatch: pytest.MonkeyPatch):
    class FakeSnap:
        def __init__(self, doc_id: str, data: dict | None):
            self.id = doc_id
            self._data = data

        @property
        def exists(self) -> bool:
            return self._data is not None

        def to_dict(self) -> dict | None:
            return dict(self._data) if self._data is not None else None

    class FakeTransaction:
        def set(self, ref, data: dict):
            ref.set(data)

    class FakeDocRef:
        def __init__(self, store: dict[str, dict], doc_id: str):
            self._store = store
            self.id = doc_id

        def get(self, transaction=None) -> FakeSnap:
            return FakeSnap(self.id, self._store.get(self.id))

        def set(self, data: dict) -> None:
            self._store[self.id] = dict(data)

        def delete(self) -> None:
            self._store.pop(self.id, None)

    class FakeQuery:
        def __init__(self, store: dict[str, dict], field: str, value: object):
            self._store = store
            self._field = field
            self._value = value
            self._limit: int | None = None

        def limit(self, n: int):
            self._limit = n
            return self

        def stream(self):
            matches = [
                FakeSnap(doc_id, data)
                for doc_id, data in self._store.items()
                if data.get(self._field) == self._value
            ]
            if self._limit is not None:
                matches = matches[: self._limit]
            return iter(matches)

    class FakeCollection:
        def __init__(self, store: dict[str, dict]):
            self._store = store

        def document(self, doc_id: str) -> FakeDocRef:
            return FakeDocRef(self._store, doc_id)

        def where(self, field: str | None = None, op: str | None = None, value: object = None, *, filter=None):
            if filter is not None:
                return FakeQuery(self._store, filter.field_path, filter.value)
            assert field is not None
            return FakeQuery(self._store, field, value)

        def stream(self):
            return iter(FakeSnap(doc_id, data) for doc_id, data in self._store.items())

    class FakeFirestoreClient:
        def __init__(self):
            self._collections: dict[str, dict[str, dict]] = {}

        def collection(self, name: str) -> FakeCollection:
            return FakeCollection(self._collections.setdefault(name, {}))

        def transaction(self) -> FakeTransaction:
            return FakeTransaction()

    fake_client = FakeFirestoreClient()
    monkeypatch.setenv("STORAGE_BACKEND", "firestore")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    monkeypatch.setattr("app.db._get_firestore_client", lambda: fake_client)

    with TestClient(app) as c:
        assert c.get("/api/health").json()["storage_backend"] == "firestore"

        r1 = db.upsert_recipe(
            title="Cloud Soup",
            overview="Cozy soup.",
            source_url="https://example.com/cloud-soup",
            source_domain="example.com",
            servings="4",
            total_time="30 min",
            sections=[
                RecipeSection(
                    name=None,
                    ingredients=[
                        RecipeIngredient(item="1 onion", step_numbers=[1], category="Produce"),
                        RecipeIngredient(
                            item="Kosher salt", step_numbers=[1], category="Spices & Seasonings"
                        ),
                    ],
                    steps=["Cook onion with salt."],
                )
            ],
        )
        assert r1.id == 1

        # Upserting same URL updates ID 1 in place
        r1_updated = db.upsert_recipe(
            title="Cloud Soup v2",
            overview="Cozy soup updated.",
            source_url="https://example.com/cloud-soup",
            source_domain="example.com",
            servings="4",
            total_time="35 min",
            sections=r1.sections,
        )
        assert r1_updated.id == 1
        assert r1_updated.title == "Cloud Soup v2"

        r2 = db.upsert_recipe(
            title="Cloud Toast",
            overview="Crispy toast.",
            source_url="manual://text/abc123",
            source_domain="Pasted text",
            servings="1",
            total_time="5 min",
            sections=[
                RecipeSection(
                    name=None,
                    ingredients=[
                        RecipeIngredient(
                            item="2 slices bread", step_numbers=[1], category="Bakery & Bread"
                        )
                    ],
                    steps=["Toast bread."],
                )
            ],
        )
        assert r2.id == 2

        listed = c.get("/api/recipes").json()
        assert len(listed) == 2
        assert c.get("/api/recipes/1").json()["title"] == "Cloud Soup v2"

        gl = c.get("/api/recipes/grocery-list?ids=1,2").json()
        assert gl["total_items"] == 3
        assert len(gl["recipes"]) == 2

        assert c.delete("/api/recipes/2").status_code == 204
        assert c.get("/api/recipes/2").status_code == 404
