from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

GROCERY_CATEGORIES = (
    "Produce",
    "Bakery & Bread",
    "Meat & Seafood",
    "Dairy & Eggs",
    "Canned & Jarred",
    "Oils & Sauces",
    "Spices & Seasonings",
    "Grains & Pasta",
    "Frozen",
    "Other",
)

GroceryCategory = Literal[
    "Produce",
    "Bakery & Bread",
    "Meat & Seafood",
    "Dairy & Eggs",
    "Canned & Jarred",
    "Oils & Sauces",
    "Spices & Seasonings",
    "Grains & Pasta",
    "Frozen",
    "Other",
]


class RecipeIngredient(BaseModel):
    item: str = Field(
        description=(
            "Clean ingredient with exact quantity, unit, and prep notes. "
            "Do NOT include step numbers or section labels like '(for soup)' in this text."
        )
    )
    step_numbers: list[int] = Field(
        default_factory=list,
        description=(
            "1-based step numbers within this section where this ingredient is used, "
            "in ascending order (e.g. [2] or [5, 9])."
        ),
    )
    category: GroceryCategory = Field(
        default="Other",
        description=(
            "Best matching grocery store aisle/category for this ingredient: "
            "Produce, Bakery & Bread, Meat & Seafood, Dairy & Eggs, Canned & Jarred, "
            "Oils & Sauces, Spices & Seasonings, Grains & Pasta, Frozen, or Other."
        ),
    )


class RecipeSection(BaseModel):
    name: str | None = Field(
        default=None,
        description=(
            "Component/section name for multi-part recipes (e.g. 'Croutons', 'Soup', 'Frosting'). "
            "Set to null for a simple single-part recipe."
        ),
    )
    ingredients: list[RecipeIngredient] = Field(
        default_factory=list,
        description="Ingredients for this section, ordered by the first step they appear in.",
    )
    steps: list[str] = Field(
        default_factory=list,
        description=(
            "Simplified, concise, actionable step-by-step instructions for this section "
            "without leading step numbers."
        ),
    )


class ParsedRecipe(BaseModel):
    """Structured output schema returned by Gemini."""

    is_recipe: bool = Field(
        description="True if the page contains an actual cooking/baking recipe, False otherwise."
    )
    error_reason: str | None = Field(
        default=None,
        description="Short explanation if is_recipe is False.",
    )
    title: str = Field(default="", description="Clean, concise recipe title.")
    overview: str | None = Field(
        default=None,
        description=(
            "Brief 1-2 sentence exposition describing the dish and clearly mentioning all distinct "
            "parts/components if it is a multi-part recipe (e.g. 'A creamy tomato and white bean soup "
            "topped with homemade garlic-oregano ciabatta croutons. Made in two parts: Croutons and Soup.')."
        ),
    )
    servings: str | None = Field(
        default=None,
        description="Yield or servings if stated (e.g. '4 servings', '12 cookies').",
    )
    total_time: str | None = Field(
        default=None,
        description="Total time if stated (e.g. '35 min', '1 hr 15 min').",
    )
    sections: list[RecipeSection] = Field(
        default_factory=list,
        description=(
            "Recipe sections. Use 1 section with name=null for a single-part recipe, or 2+ named "
            "sections when the recipe has distinct components with separate ingredients and steps."
        ),
    )


class ParseRecipeRequest(BaseModel):
    url: str = Field(..., min_length=4, max_length=2048)


class ParseRecipeTextRequest(BaseModel):
    text: str = Field(..., min_length=15, max_length=60000)
    source_url: str | None = Field(default=None, max_length=2048)


class RecipeOut(BaseModel):
    id: int
    title: str
    overview: str | None = None
    source_url: str
    source_domain: str
    servings: str | None = None
    total_time: str | None = None
    sections: list[RecipeSection]
    created_at: str
    updated_at: str


class RecipeSummary(BaseModel):
    id: int
    title: str
    source_url: str
    source_domain: str
    servings: str | None = None
    total_time: str | None = None
    section_count: int = 1
    ingredient_count: int
    step_count: int
    created_at: str
    updated_at: str


class GroceryListItem(BaseModel):
    item: str
    category: GroceryCategory = "Other"
    sources: list[str] = Field(default_factory=list)


class GroceryAisleGroup(BaseModel):
    aisle: GroceryCategory
    items: list[GroceryListItem]


class GroceryListOut(BaseModel):
    recipes: list[RecipeSummary]
    aisles: list[GroceryAisleGroup]
    total_items: int
