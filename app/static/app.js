(() => {
  const PASSWORD_KEY = "simmer_app_password";
  const SHOPPING_LIST_KEY = "simmer_shopping_list_ids";
  const MAX_PHOTOS = 8;
  const GROCERY_AISLE_ORDER = [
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
  ];

  const el = {
    offlineBanner: document.getElementById("offline-banner"),
    authGate: document.getElementById("auth-gate"),
    authForm: document.getElementById("auth-form"),
    authInput: document.getElementById("auth-input"),
    authError: document.getElementById("auth-error"),
    app: document.getElementById("app"),
    homeView: document.getElementById("home-view"),
    detailView: document.getElementById("detail-view"),
    groceryView: document.getElementById("grocery-view"),
    tabUrl: document.getElementById("tab-url"),
    tabText: document.getElementById("tab-text"),
    tabPhotos: document.getElementById("tab-photos"),
    parseForm: document.getElementById("parse-form"),
    urlInput: document.getElementById("url-input"),
    parseBtn: document.getElementById("parse-btn"),
    parseTextForm: document.getElementById("parse-text-form"),
    recipeTextInput: document.getElementById("recipe-text-input"),
    textSourceUrl: document.getElementById("text-source-url"),
    parseTextBtn: document.getElementById("parse-text-btn"),
    parsePhotosForm: document.getElementById("parse-photos-form"),
    photoDropzone: document.getElementById("photo-dropzone"),
    photoFileInput: document.getElementById("photo-file-input"),
    addPhotosBtn: document.getElementById("add-photos-btn"),
    photoPreviewWrap: document.getElementById("photo-preview-wrap"),
    photoCountLabel: document.getElementById("photo-count-label"),
    clearPhotosBtn: document.getElementById("clear-photos-btn"),
    photoPreviewGrid: document.getElementById("photo-preview-grid"),
    photosSourceUrl: document.getElementById("photos-source-url"),
    parsePhotosBtn: document.getElementById("parse-photos-btn"),
    parseStatus: document.getElementById("parse-status"),
    parseErrorBox: document.getElementById("parse-error-box"),
    parseError: document.getElementById("parse-error"),
    parseFallbackActions: document.getElementById("parse-fallback-actions"),
    fallbackTextBtn: document.getElementById("fallback-text-btn"),
    fallbackPhotosBtn: document.getElementById("fallback-photos-btn"),
    shoppingBar: document.getElementById("shopping-bar"),
    shoppingBarCount: document.getElementById("shopping-bar-count"),
    openGroceryListBtn: document.getElementById("open-grocery-list-btn"),
    clearShoppingBtn: document.getElementById("clear-shopping-btn"),
    recipeCount: document.getElementById("recipe-count"),
    recipeList: document.getElementById("recipe-list"),
    emptyState: document.getElementById("empty-state"),
    backBtn: document.getElementById("back-btn"),
    detailListBtn: document.getElementById("detail-list-btn"),
    detailSourceLink: document.getElementById("detail-source-link"),
    deleteBtn: document.getElementById("delete-btn"),
    deleteConfirm: document.getElementById("delete-confirm"),
    confirmDeleteBtn: document.getElementById("confirm-delete-btn"),
    cancelDeleteBtn: document.getElementById("cancel-delete-btn"),
    detailTitle: document.getElementById("detail-title"),
    detailMeta: document.getElementById("detail-meta"),
    detailOverview: document.getElementById("detail-overview"),
    sortByStepBtn: document.getElementById("sort-by-step-btn"),
    sortByAisleBtn: document.getElementById("sort-by-aisle-btn"),
    detailPartsNav: document.getElementById("detail-parts-nav"),
    detailSections: document.getElementById("detail-sections"),
    groceryBackBtn: document.getElementById("grocery-back-btn"),
    groceryClearBtn: document.getElementById("grocery-clear-btn"),
    grocerySubtitle: document.getElementById("grocery-subtitle"),
    groceryRecipeChips: document.getElementById("grocery-recipe-chips"),
    copyNotesBtn: document.getElementById("copy-notes-btn"),
    shareNotesBtn: document.getElementById("share-notes-btn"),
    groceryExportStatus: document.getElementById("grocery-export-status"),
    groceryError: document.getElementById("grocery-error"),
    groceryAisles: document.getElementById("grocery-aisles"),
    groceryEmpty: document.getElementById("grocery-empty"),
  };

  let currentRecipeId = null;
  let currentRecipe = null;
  let ingredientViewMode = "step"; // "step" | "aisle"
  let checkedIngredients = new Set();
  let homeRecipes = [];
  let currentGroceryData = null;
  let checkedGroceryKeys = new Set();
  let exportStatusTimer = null;
  let inputMode = "url"; // "url" | "text" | "photos"
  let lastFailedUrl = "";
  let selectedPhotos = []; // Array<{ file: File, previewUrl: string }>

  function loadShoppingListIds() {
    try {
      const raw = localStorage.getItem(SHOPPING_LIST_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      if (!Array.isArray(parsed)) return [];
      return parsed.filter((id) => Number.isInteger(id) && id > 0);
    } catch {
      return [];
    }
  }

  let shoppingListIds = loadShoppingListIds();

  function saveShoppingListIds() {
    try {
      localStorage.setItem(SHOPPING_LIST_KEY, JSON.stringify(shoppingListIds));
    } catch {
      // Ignore storage errors in private mode
    }
  }

  function isInShoppingList(recipeId) {
    return shoppingListIds.includes(recipeId);
  }

  function toggleShoppingListId(recipeId) {
    if (isInShoppingList(recipeId)) {
      shoppingListIds = shoppingListIds.filter((id) => id !== recipeId);
    } else {
      shoppingListIds = [...shoppingListIds, recipeId];
    }
    saveShoppingListIds();
    updateShoppingBar();
    updateDetailListButton();
  }

  function updateShoppingBar() {
    const count = shoppingListIds.length;
    if (!count) {
      el.shoppingBar.hidden = true;
      return;
    }
    el.shoppingBarCount.textContent = `${pluralize(count, "recipe")} in grocery list`;
    el.shoppingBar.hidden = false;
  }

  function updateDetailListButton() {
    if (!currentRecipeId) return;
    const added = isInShoppingList(currentRecipeId);
    el.detailListBtn.textContent = added ? "✓ In list" : "+ List";
    el.detailListBtn.classList.toggle("added", added);
    el.detailListBtn.setAttribute("aria-pressed", String(added));
  }

  function getPassword() {
    try {
      return localStorage.getItem(PASSWORD_KEY) || "";
    } catch {
      return "";
    }
  }

  function setPassword(value) {
    try {
      if (value) {
        localStorage.setItem(PASSWORD_KEY, value);
      } else {
        localStorage.removeItem(PASSWORD_KEY);
      }
    } catch {
      // Ignore storage errors in private mode
    }
  }

  function showAuthGate(message) {
    el.app.hidden = true;
    el.authGate.hidden = false;
    if (message) {
      el.authError.textContent = message;
      el.authError.hidden = false;
    } else {
      el.authError.hidden = true;
    }
    el.authInput.focus();
  }

  function hideAuthGate() {
    el.authGate.hidden = true;
    el.app.hidden = false;
  }

  async function apiFetch(path, options = {}) {
    const headers = new Headers(options.headers || {});
    const password = getPassword();
    if (password) {
      headers.set("X-App-Password", password);
    }
    if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    const response = await fetch(path, { ...options, headers });

    if (response.status === 401) {
      showAuthGate(password ? "Incorrect passcode. Please try again." : "");
      throw new Error("AUTH_REQUIRED");
    }

    if (response.status === 204) {
      return null;
    }

    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = data && data.detail ? data.detail : `Request failed (${response.status})`;
      const err = new Error(detail);
      err.status = response.status;
      throw err;
    }
    return data;
  }

  function updateOfflineBanner() {
    el.offlineBanner.hidden = navigator.onLine;
  }

  function pluralize(count, singular) {
    return `${count} ${singular}${count === 1 ? "" : "s"}`;
  }

  function renderRecipeList(recipes) {
    homeRecipes = recipes;
    // Prune any deleted recipe IDs from saved shopping list selection
    const validIds = new Set(recipes.map((r) => r.id));
    const pruned = shoppingListIds.filter((id) => validIds.has(id));
    if (pruned.length !== shoppingListIds.length) {
      shoppingListIds = pruned;
      saveShoppingListIds();
    }
    updateShoppingBar();

    el.recipeList.innerHTML = "";
    el.recipeCount.textContent = recipes.length ? `${recipes.length}` : "";

    if (!recipes.length) {
      el.emptyState.hidden = false;
      return;
    }

    el.emptyState.hidden = true;
    const fragment = document.createDocumentFragment();

    for (const r of recipes) {
      const li = document.createElement("li");
      li.className = "recipe-card-row";

      const link = document.createElement("a");
      link.className = "recipe-card";
      link.href = `#recipe/${r.id}`;

      const title = document.createElement("h3");
      title.className = "recipe-card-title";
      title.textContent = r.title;

      const meta = document.createElement("div");
      meta.className = "recipe-card-meta";

      const domain = document.createElement("span");
      domain.textContent = r.source_domain;
      meta.appendChild(domain);

      const counts = document.createElement("span");
      counts.className = "meta-dot";
      const partsPrefix = r.section_count > 1 ? `${r.section_count} parts · ` : "";
      counts.textContent = `${partsPrefix}${pluralize(r.ingredient_count, "ingredient")} · ${pluralize(
        r.step_count,
        "step"
      )}`;
      meta.appendChild(counts);

      if (r.total_time) {
        const time = document.createElement("span");
        time.className = "meta-dot";
        time.textContent = r.total_time;
        meta.appendChild(time);
      }

      link.append(title, meta);

      const added = isInShoppingList(r.id);
      const listBtn = document.createElement("button");
      listBtn.type = "button";
      listBtn.className = added ? "card-list-btn added" : "card-list-btn";
      listBtn.textContent = added ? "✓ In list" : "+ List";
      listBtn.setAttribute("aria-pressed", String(added));
      listBtn.setAttribute(
        "aria-label",
        added ? `Remove ${r.title} from grocery list` : `Add ${r.title} to grocery list`
      );
      listBtn.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        toggleShoppingListId(r.id);
        const nowAdded = isInShoppingList(r.id);
        listBtn.textContent = nowAdded ? "✓ In list" : "+ List";
        listBtn.classList.toggle("added", nowAdded);
        listBtn.setAttribute("aria-pressed", String(nowAdded));
        listBtn.setAttribute(
          "aria-label",
          nowAdded ? `Remove ${r.title} from grocery list` : `Add ${r.title} to grocery list`
        );
      });

      li.append(link, listBtn);
      fragment.appendChild(li);
    }

    el.recipeList.appendChild(fragment);
  }

  function formatStepNumbers(stepNumbers) {
    if (!Array.isArray(stepNumbers) || !stepNumbers.length) return "";
    const label = stepNumbers.length === 1 ? "step" : "steps";
    return `(${label} ${stepNumbers.join(", ")})`;
  }

  function updateSortToggleUI() {
    const isStep = ingredientViewMode === "step";
    el.sortByStepBtn.classList.toggle("active", isStep);
    el.sortByStepBtn.setAttribute("aria-pressed", String(isStep));
    el.sortByAisleBtn.classList.toggle("active", !isStep);
    el.sortByAisleBtn.setAttribute("aria-pressed", String(!isStep));
  }

  function buildIngredientRow({ key, itemText, stepNumbers, partName }) {
    const li = document.createElement("li");
    li.className = "ingredient-item";
    li.setAttribute("role", "button");
    li.setAttribute("tabindex", "0");

    const isInitiallyChecked = checkedIngredients.has(key);
    li.classList.toggle("checked", isInitiallyChecked);
    li.setAttribute("aria-pressed", String(isInitiallyChecked));

    const dot = document.createElement("span");
    dot.className = "ingredient-dot";
    dot.setAttribute("aria-hidden", "true");

    const textWrap = document.createElement("span");
    textWrap.className = "ingredient-text";
    textWrap.append(document.createTextNode(itemText));

    if (stepNumbers && stepNumbers.length) {
      const stepBadgeText = formatStepNumbers(stepNumbers);
      if (stepBadgeText) {
        const stepsSpan = document.createElement("span");
        stepsSpan.className = "ingredient-steps";
        stepsSpan.textContent = ` ${stepBadgeText}`;
        textWrap.appendChild(stepsSpan);
      }
    }

    if (partName) {
      const partTag = document.createElement("span");
      partTag.className = "ingredient-part-tag";
      partTag.textContent = partName;
      textWrap.appendChild(document.createTextNode(" "));
      textWrap.appendChild(partTag);
    }

    const toggle = () => {
      const checked = li.classList.toggle("checked");
      li.setAttribute("aria-pressed", String(checked));
      if (checked) {
        checkedIngredients.add(key);
      } else {
        checkedIngredients.delete(key);
      }
    };
    li.addEventListener("click", toggle);
    li.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        toggle();
      }
    });

    li.append(dot, textWrap);
    return li;
  }

  function buildIngredientList(ingredients, sectionIndex) {
    const ul = document.createElement("ul");
    ul.className = "ingredient-list";

    ingredients.forEach((ing, ingIndex) => {
      const itemText = typeof ing === "string" ? ing : ing.item;
      const stepNumbers = typeof ing === "string" ? [] : ing.step_numbers || [];
      ul.appendChild(
        buildIngredientRow({
          key: `${sectionIndex}:${ingIndex}`,
          itemText,
          stepNumbers,
          partName: null,
        })
      );
    });

    return ul;
  }

  function buildStepList(steps) {
    const ol = document.createElement("ol");
    ol.className = "step-list";

    for (const step of steps) {
      const li = document.createElement("li");
      li.className = "step-item";
      li.textContent = step;
      ol.appendChild(li);
    }

    return ol;
  }

  function renderSectionsByStep(sections, isMultiPart) {
    const frag = document.createDocumentFragment();

    sections.forEach((sec, index) => {
      const sectionEl = document.createElement("section");
      sectionEl.id = `recipe-part-${index}`;
      sectionEl.className = isMultiPart ? "recipe-section recipe-section-multi" : "recipe-section";

      if (isMultiPart || sec.name) {
        const header = document.createElement("div");
        header.className = "part-header";

        if (isMultiPart) {
          const badge = document.createElement("span");
          badge.className = "part-badge";
          badge.textContent = `Part ${index + 1} of ${sections.length}`;
          header.appendChild(badge);
        }

        const heading = document.createElement("h2");
        heading.className = "part-title";
        heading.textContent = sec.name || `Part ${index + 1}`;
        header.appendChild(heading);

        sectionEl.appendChild(header);
      }

      if (sec.ingredients && sec.ingredients.length) {
        const ingBlock = document.createElement("div");
        ingBlock.className = "recipe-block";

        const ingHeading = document.createElement("h3");
        ingHeading.className = "block-heading";
        ingHeading.textContent = "Ingredients";

        ingBlock.append(ingHeading, buildIngredientList(sec.ingredients, index));
        sectionEl.appendChild(ingBlock);
      }

      if (sec.steps && sec.steps.length) {
        const stepBlock = document.createElement("div");
        stepBlock.className = "recipe-block";

        const stepHeading = document.createElement("h3");
        stepHeading.className = "block-heading";
        stepHeading.textContent = "Steps";

        stepBlock.append(stepHeading, buildStepList(sec.steps));
        sectionEl.appendChild(stepBlock);
      }

      frag.appendChild(sectionEl);
    });

    return frag;
  }

  function renderSectionsByAisle(sections, isMultiPart) {
    const frag = document.createDocumentFragment();

    // Group all ingredients across all parts by grocery aisle
    const grouped = new Map();
    sections.forEach((sec, sectionIndex) => {
      const partLabel = isMultiPart ? sec.name || `Part ${sectionIndex + 1}` : null;
      (sec.ingredients || []).forEach((ing, ingIndex) => {
        const itemText = typeof ing === "string" ? ing : ing.item;
        const rawCategory = typeof ing === "string" ? "Other" : ing.category || "Other";
        const category = GROCERY_AISLE_ORDER.includes(rawCategory) ? rawCategory : "Other";
        if (!grouped.has(category)) {
          grouped.set(category, []);
        }
        grouped.get(category).push({
          key: `${sectionIndex}:${ingIndex}`,
          itemText,
          stepNumbers: [],
          partName: partLabel,
        });
      });
    });

    const shoppingBlock = document.createElement("section");
    shoppingBlock.className = "recipe-block";

    const heading = document.createElement("h2");
    heading.className = "block-heading";
    heading.textContent = isMultiPart ? "Ingredients by Grocery Aisle (All Parts)" : "Ingredients by Grocery Aisle";
    shoppingBlock.appendChild(heading);

    const groupsContainer = document.createElement("div");
    groupsContainer.className = "aisle-groups";

    for (const aisle of GROCERY_AISLE_ORDER) {
      const items = grouped.get(aisle);
      if (!items || !items.length) continue;

      const groupEl = document.createElement("div");
      groupEl.className = "aisle-group";

      const aisleHeader = document.createElement("div");
      aisleHeader.className = "aisle-header";
      aisleHeader.textContent = aisle;

      const ul = document.createElement("ul");
      ul.className = "ingredient-list aisle-ingredient-list";
      for (const entry of items) {
        ul.appendChild(buildIngredientRow(entry));
      }

      groupEl.append(aisleHeader, ul);
      groupsContainer.appendChild(groupEl);
    }

    shoppingBlock.appendChild(groupsContainer);
    frag.appendChild(shoppingBlock);

    // Keep Steps accessible underneath (separated by part for multi-part recipes)
    sections.forEach((sec, index) => {
      if (!sec.steps || !sec.steps.length) return;
      const stepSection = document.createElement("section");
      stepSection.id = `recipe-part-${index}`;
      stepSection.className = isMultiPart ? "recipe-section recipe-section-multi" : "recipe-section";

      const stepHeading = document.createElement("h3");
      stepHeading.className = "block-heading";
      stepHeading.textContent = isMultiPart
        ? `Steps · ${sec.name || `Part ${index + 1}`}`
        : "Steps";

      stepSection.append(stepHeading, buildStepList(sec.steps));
      frag.appendChild(stepSection);
    });

    return frag;
  }

  function renderRecipeSections() {
    if (!currentRecipe) return;
    const sections = Array.isArray(currentRecipe.sections) ? currentRecipe.sections : [];
    const isMultiPart = sections.length > 1;

    el.detailPartsNav.hidden = !(isMultiPart && ingredientViewMode === "step");
    el.detailSections.innerHTML = "";
    const content =
      ingredientViewMode === "aisle"
        ? renderSectionsByAisle(sections, isMultiPart)
        : renderSectionsByStep(sections, isMultiPart);
    el.detailSections.appendChild(content);
  }

  function renderRecipeDetail(recipe) {
    const isNewRecipe = currentRecipeId !== recipe.id;
    currentRecipeId = recipe.id;
    currentRecipe = recipe;
    if (isNewRecipe) {
      ingredientViewMode = "step";
      checkedIngredients = new Set();
    }
    updateSortToggleUI();
    updateDetailListButton();

    el.deleteConfirm.hidden = true;
    el.detailTitle.textContent = recipe.title;
    const hasHttpSource = /^https?:\/\//i.test(recipe.source_url || "");
    el.detailSourceLink.hidden = !hasHttpSource;
    if (hasHttpSource) {
      el.detailSourceLink.href = recipe.source_url;
    }

    // Optional concise metadata pills
    el.detailMeta.innerHTML = "";
    const metaItems = [recipe.total_time, recipe.servings, recipe.source_domain].filter(Boolean);
    if (metaItems.length) {
      for (const text of metaItems) {
        const pill = document.createElement("span");
        pill.className = "meta-pill";
        pill.textContent = text;
        el.detailMeta.appendChild(pill);
      }
      el.detailMeta.hidden = false;
    } else {
      el.detailMeta.hidden = true;
    }

    // Dish exposition / overview
    if (recipe.overview) {
      el.detailOverview.textContent = recipe.overview;
      el.detailOverview.hidden = false;
    } else {
      el.detailOverview.textContent = "";
      el.detailOverview.hidden = true;
    }

    const sections = Array.isArray(recipe.sections) ? recipe.sections : [];
    const isMultiPart = sections.length > 1;

    // Quick-jump part pills for multi-part recipes
    el.detailPartsNav.innerHTML = "";
    if (isMultiPart) {
      const label = document.createElement("span");
      label.className = "parts-nav-label";
      label.textContent = `${sections.length} parts:`;
      el.detailPartsNav.appendChild(label);

      sections.forEach((sec, index) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "part-jump-pill";
        btn.textContent = sec.name || `Part ${index + 1}`;
        btn.addEventListener("click", () => {
          const target = document.getElementById(`recipe-part-${index}`);
          if (target) {
            target.scrollIntoView({ behavior: "smooth", block: "start" });
          }
        });
        el.detailPartsNav.appendChild(btn);
      });
    }

    renderRecipeSections();
  }

  function showGroceryExportStatus(message) {
    el.groceryExportStatus.textContent = message;
    el.groceryExportStatus.hidden = false;
    if (exportStatusTimer) clearTimeout(exportStatusTimer);
    exportStatusTimer = setTimeout(() => {
      el.groceryExportStatus.hidden = true;
    }, 3000);
  }

  function updateGrocerySubtitle() {
    if (!currentGroceryData || !currentGroceryData.recipes.length) {
      el.grocerySubtitle.textContent = "";
      return;
    }
    const total = currentGroceryData.total_items;
    const checkedCount = checkedGroceryKeys.size;
    const remaining = Math.max(0, total - checkedCount);
    const recipeText = pluralize(currentGroceryData.recipes.length, "recipe");
    const itemsText =
      checkedCount > 0
        ? `${remaining} of ${total} items left to buy`
        : pluralize(total, "item");
    el.grocerySubtitle.textContent = `${recipeText} · ${itemsText}`;
  }

  function buildNotesExportText() {
    if (!currentGroceryData) return { text: "", count: 0 };

    const lines = ["Grocery List"];
    const recipeNames = currentGroceryData.recipes.map((r) => r.title);
    if (recipeNames.length) {
      lines.push(`(${recipeNames.join(", ")})`);
    }

    let exportedCount = 0;
    for (const group of currentGroceryData.aisles) {
      const remainingItems = [];
      group.items.forEach((entry, idx) => {
        const key = `${group.aisle}:${idx}:${entry.item}`;
        if (!checkedGroceryKeys.has(key)) {
          remainingItems.push(entry.item);
        }
      });

      if (!remainingItems.length) continue;

      lines.push("", group.aisle.toUpperCase());
      for (const item of remainingItems) {
        lines.push(`- ${item}`);
        exportedCount += 1;
      }
    }

    return { text: lines.join("\n"), count: exportedCount };
  }

  async function copyTextToClipboard(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch {
        // Fall through to legacy textarea copy
      }
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch {
      ok = false;
    }
    document.body.removeChild(ta);
    return ok;
  }

  function renderGroceryView(data) {
    currentGroceryData = data;
    el.groceryError.hidden = true;
    el.groceryExportStatus.hidden = true;

    const hasRecipes = data && data.recipes && data.recipes.length > 0;
    el.groceryEmpty.hidden = hasRecipes;
    el.copyNotesBtn.disabled = !hasRecipes;
    el.shareNotesBtn.hidden = !(hasRecipes && typeof navigator.share === "function");

    el.groceryRecipeChips.innerHTML = "";
    el.groceryAisles.innerHTML = "";

    if (!hasRecipes) {
      el.grocerySubtitle.textContent = "";
      return;
    }

    updateGrocerySubtitle();

    // Removable chips for each selected recipe
    for (const r of data.recipes) {
      const chip = document.createElement("span");
      chip.className = "recipe-chip";

      const nameLink = document.createElement("a");
      nameLink.className = "recipe-chip-link";
      nameLink.href = `#recipe/${r.id}`;
      nameLink.textContent = r.title;

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "recipe-chip-remove";
      removeBtn.setAttribute("aria-label", `Remove ${r.title} from grocery list`);
      removeBtn.textContent = "×";
      removeBtn.addEventListener("click", () => {
        shoppingListIds = shoppingListIds.filter((id) => id !== r.id);
        saveShoppingListIds();
        checkedGroceryKeys = new Set();
        loadGroceryList();
      });

      chip.append(nameLink, removeBtn);
      el.groceryRecipeChips.appendChild(chip);
    }

    const showSources = data.recipes.length > 1 || data.recipes.some((r) => r.section_count > 1);
    const frag = document.createDocumentFragment();

    for (const group of data.aisles) {
      const groupEl = document.createElement("div");
      groupEl.className = "aisle-group";

      const aisleHeader = document.createElement("div");
      aisleHeader.className = "aisle-header";
      aisleHeader.textContent = group.aisle;

      const ul = document.createElement("ul");
      ul.className = "ingredient-list aisle-ingredient-list";

      group.items.forEach((entry, idx) => {
        const key = `${group.aisle}:${idx}:${entry.item}`;
        const li = document.createElement("li");
        li.className = "ingredient-item";
        li.setAttribute("role", "button");
        li.setAttribute("tabindex", "0");

        const isChecked = checkedGroceryKeys.has(key);
        li.classList.toggle("checked", isChecked);
        li.setAttribute("aria-pressed", String(isChecked));

        const dot = document.createElement("span");
        dot.className = "ingredient-dot";
        dot.setAttribute("aria-hidden", "true");

        const textWrap = document.createElement("span");
        textWrap.className = "ingredient-text";
        textWrap.append(document.createTextNode(entry.item));

        if (showSources && entry.sources && entry.sources.length) {
          for (const src of entry.sources) {
            const tag = document.createElement("span");
            tag.className = "ingredient-part-tag";
            tag.textContent = src;
            textWrap.appendChild(document.createTextNode(" "));
            textWrap.appendChild(tag);
          }
        }

        const toggle = () => {
          const checked = li.classList.toggle("checked");
          li.setAttribute("aria-pressed", String(checked));
          if (checked) {
            checkedGroceryKeys.add(key);
          } else {
            checkedGroceryKeys.delete(key);
          }
          updateGrocerySubtitle();
        };

        li.addEventListener("click", toggle);
        li.addEventListener("keydown", (event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            toggle();
          }
        });

        li.append(dot, textWrap);
        ul.appendChild(li);
      });

      groupEl.append(aisleHeader, ul);
      frag.appendChild(groupEl);
    }

    el.groceryAisles.appendChild(frag);
  }

  async function loadGroceryList() {
    currentRecipeId = null;
    el.homeView.hidden = true;
    el.detailView.hidden = true;
    el.groceryView.hidden = false;
    window.scrollTo({ top: 0, behavior: "instant" });

    if (!shoppingListIds.length) {
      renderGroceryView({ recipes: [], aisles: [], total_items: 0 });
      return;
    }

    try {
      const data = await apiFetch(
        `/api/recipes/grocery-list?ids=${encodeURIComponent(shoppingListIds.join(","))}`
      );
      hideAuthGate();
      // Sync selected IDs to those that still exist on the server
      const returnedIds = data.recipes.map((r) => r.id);
      if (returnedIds.length !== shoppingListIds.length) {
        shoppingListIds = returnedIds;
        saveShoppingListIds();
      }
      renderGroceryView(data);
    } catch (err) {
      if (err.message !== "AUTH_REQUIRED") {
        el.groceryError.textContent = err.message;
        el.groceryError.hidden = false;
      }
    }
  }

  async function loadHome() {
    currentRecipeId = null;
    el.detailView.hidden = true;
    el.groceryView.hidden = true;
    el.homeView.hidden = false;
    try {
      const recipes = await apiFetch("/api/recipes");
      hideAuthGate();
      renderRecipeList(recipes);
    } catch (err) {
      if (err.message !== "AUTH_REQUIRED") {
        showParseError(err.message);
      }
    }
  }

  async function loadRecipe(recipeId) {
    el.homeView.hidden = true;
    el.groceryView.hidden = true;
    el.detailView.hidden = false;
    el.deleteConfirm.hidden = true;
    window.scrollTo({ top: 0, behavior: "instant" });

    try {
      const recipe = await apiFetch(`/api/recipes/${recipeId}`);
      hideAuthGate();
      renderRecipeDetail(recipe);
    } catch (err) {
      if (err.message !== "AUTH_REQUIRED") {
        window.location.hash = "";
        showParseError(err.message);
      }
    }
  }

  function route() {
    if (window.location.hash === "#grocery-list") {
      loadGroceryList();
      return;
    }
    const match = window.location.hash.match(/^#recipe\/(\d+)$/);
    if (match) {
      loadRecipe(Number(match[1]));
    } else {
      loadHome();
    }
  }

  function setInputMode(mode) {
    inputMode = mode;
    const tabs = [
      [el.tabUrl, "url", el.parseForm],
      [el.tabText, "text", el.parseTextForm],
      [el.tabPhotos, "photos", el.parsePhotosForm],
    ];
    for (const [tabBtn, tabMode, formEl] of tabs) {
      const active = mode === tabMode;
      tabBtn.classList.toggle("active", active);
      tabBtn.setAttribute("aria-selected", String(active));
      formEl.hidden = !active;
    }
    hideParseError();
  }

  function hideParseError() {
    el.parseErrorBox.hidden = true;
    el.parseFallbackActions.hidden = true;
  }

  function showParseError(message, { showFallback = false } = {}) {
    el.parseError.textContent = message;
    el.parseFallbackActions.hidden = !showFallback;
    el.parseErrorBox.hidden = false;
  }

  function setParsingState(isParsing, statusText = "Fetching recipe and simplifying steps…") {
    el.parseBtn.disabled = isParsing;
    el.urlInput.disabled = isParsing;
    el.parseBtn.classList.toggle("loading", isParsing && inputMode === "url");
    el.parseBtn.querySelector(".btn-label").textContent =
      isParsing && inputMode === "url" ? "Parsing" : "Parse";

    el.parseTextBtn.disabled = isParsing;
    el.recipeTextInput.disabled = isParsing;
    el.textSourceUrl.disabled = isParsing;
    el.parseTextBtn.classList.toggle("loading", isParsing && inputMode === "text");
    el.parseTextBtn.querySelector(".btn-label").textContent =
      isParsing && inputMode === "text" ? "Parsing" : "Parse Text";

    el.parsePhotosBtn.disabled = isParsing || selectedPhotos.length === 0;
    el.addPhotosBtn.disabled = isParsing;
    el.photosSourceUrl.disabled = isParsing;
    el.parsePhotosBtn.classList.toggle("loading", isParsing && inputMode === "photos");
    el.parsePhotosBtn.querySelector(".btn-label").textContent =
      isParsing && inputMode === "photos" ? "Reading" : "Parse Photos";

    el.tabUrl.disabled = isParsing;
    el.tabText.disabled = isParsing;
    el.tabPhotos.disabled = isParsing;

    if (isParsing) {
      hideParseError();
      el.parseStatus.textContent = statusText;
      el.parseStatus.hidden = false;
    } else {
      el.parseStatus.hidden = true;
    }
  }

  function clearSelectedPhotos() {
    for (const item of selectedPhotos) {
      URL.revokeObjectURL(item.previewUrl);
    }
    selectedPhotos = [];
    el.photoFileInput.value = "";
    renderPhotoPreviews();
  }

  function addPhotoFiles(fileList) {
    const incoming = Array.from(fileList || []).filter((f) =>
      f && (f.type.startsWith("image/") || /\.(heic|heif|jpg|jpeg|png|webp|gif)$/i.test(f.name || ""))
    );
    if (!incoming.length) return;

    const remainingSlots = MAX_PHOTOS - selectedPhotos.length;
    if (remainingSlots <= 0) {
      showParseError(`You can attach up to ${MAX_PHOTOS} images at a time.`);
      return;
    }

    const toAdd = incoming.slice(0, remainingSlots);
    for (const file of toAdd) {
      selectedPhotos.push({
        file,
        previewUrl: URL.createObjectURL(file),
      });
    }

    if (incoming.length > remainingSlots) {
      showParseError(`Only the first ${MAX_PHOTOS} images were kept.`);
    } else {
      hideParseError();
    }

    el.photoFileInput.value = "";
    renderPhotoPreviews();
  }

  function renderPhotoPreviews() {
    el.photoPreviewGrid.innerHTML = "";
    const count = selectedPhotos.length;
    el.photoPreviewWrap.hidden = count === 0;
    el.parsePhotosBtn.disabled = count === 0;
    el.addPhotosBtn.textContent = count > 0 ? "Add More Photos" : "Choose / Take Photos";

    if (!count) return;

    el.photoCountLabel.textContent = `${pluralize(count, "photo")} selected (max ${MAX_PHOTOS})`;
    const frag = document.createDocumentFragment();

    selectedPhotos.forEach((entry, idx) => {
      const li = document.createElement("li");
      li.className = "photo-thumb";

      const img = document.createElement("img");
      img.src = entry.previewUrl;
      img.alt = `Recipe image ${idx + 1}`;
      img.loading = "lazy";

      const badge = document.createElement("span");
      badge.className = "photo-thumb-order";
      badge.textContent = String(idx + 1);

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "photo-thumb-remove";
      removeBtn.setAttribute("aria-label", `Remove photo ${idx + 1}`);
      removeBtn.textContent = "×";
      removeBtn.addEventListener("click", () => {
        URL.revokeObjectURL(entry.previewUrl);
        selectedPhotos.splice(idx, 1);
        renderPhotoPreviews();
      });

      li.append(img, badge, removeBtn);
      frag.appendChild(li);
    });

    el.photoPreviewGrid.appendChild(frag);
  }

  el.tabUrl.addEventListener("click", () => setInputMode("url"));
  el.tabText.addEventListener("click", () => setInputMode("text"));
  el.tabPhotos.addEventListener("click", () => setInputMode("photos"));

  el.fallbackTextBtn.addEventListener("click", () => {
    setInputMode("text");
    if (lastFailedUrl) {
      el.textSourceUrl.value = lastFailedUrl;
    }
    el.recipeTextInput.focus();
  });

  el.fallbackPhotosBtn.addEventListener("click", () => {
    setInputMode("photos");
    if (lastFailedUrl) {
      el.photosSourceUrl.value = lastFailedUrl;
    }
  });

  el.parseForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const url = el.urlInput.value.trim();
    if (!url) {
      showParseError("Paste a recipe URL first.");
      el.urlInput.focus();
      return;
    }

    lastFailedUrl = url;
    setParsingState(true, "Fetching recipe and simplifying steps…");
    try {
      const recipe = await apiFetch("/api/recipes/parse", {
        method: "POST",
        body: JSON.stringify({ url }),
      });
      el.urlInput.value = "";
      lastFailedUrl = "";
      renderRecipeDetail(recipe);
      window.location.hash = `#recipe/${recipe.id}`;
    } catch (err) {
      if (err.message !== "AUTH_REQUIRED") {
        const isFetchBlocked = err.status === 502 || /HTTP 403|block/i.test(err.message);
        showParseError(err.message, { showFallback: isFetchBlocked });
      }
    } finally {
      setParsingState(false);
    }
  });

  el.parseTextForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = el.recipeTextInput.value.trim();
    const sourceUrl = el.textSourceUrl.value.trim();
    if (text.length < 15) {
      showParseError("Paste the recipe ingredients and steps first.");
      el.recipeTextInput.focus();
      return;
    }

    setParsingState(true, "Organizing recipe and simplifying steps…");
    try {
      const recipe = await apiFetch("/api/recipes/parse-text", {
        method: "POST",
        body: JSON.stringify({
          text,
          source_url: sourceUrl || null,
        }),
      });
      el.recipeTextInput.value = "";
      el.textSourceUrl.value = "";
      renderRecipeDetail(recipe);
      window.location.hash = `#recipe/${recipe.id}`;
    } catch (err) {
      if (err.message !== "AUTH_REQUIRED") {
        showParseError(err.message);
      }
    } finally {
      setParsingState(false);
    }
  });

  el.addPhotosBtn.addEventListener("click", () => {
    el.photoFileInput.click();
  });

  el.photoFileInput.addEventListener("change", () => {
    addPhotoFiles(el.photoFileInput.files);
  });

  el.clearPhotosBtn.addEventListener("click", clearSelectedPhotos);

  el.photoDropzone.addEventListener("dragover", (event) => {
    event.preventDefault();
    el.photoDropzone.classList.add("drag-over");
  });

  el.photoDropzone.addEventListener("dragleave", () => {
    el.photoDropzone.classList.remove("drag-over");
  });

  el.photoDropzone.addEventListener("drop", (event) => {
    event.preventDefault();
    el.photoDropzone.classList.remove("drag-over");
    if (event.dataTransfer && event.dataTransfer.files) {
      addPhotoFiles(event.dataTransfer.files);
    }
  });

  // Allow pasting screenshots (Cmd+V / Ctrl+V) when on the Photos tab
  window.addEventListener("paste", (event) => {
    if (el.homeView.hidden || inputMode !== "photos") return;
    const items = event.clipboardData && event.clipboardData.items;
    if (!items) return;
    const files = [];
    for (const item of items) {
      if (item.kind === "file" && item.type.startsWith("image/")) {
        const f = item.getAsFile();
        if (f) files.push(f);
      }
    }
    if (files.length) {
      event.preventDefault();
      addPhotoFiles(files);
    }
  });

  el.parsePhotosForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!selectedPhotos.length) {
      showParseError("Add at least one recipe photo or screenshot first.");
      return;
    }

    const formData = new FormData();
    selectedPhotos.forEach((entry, idx) => {
      const name = entry.file.name || `recipe-photo-${idx + 1}.png`;
      formData.append("images", entry.file, name);
    });
    const sourceUrl = el.photosSourceUrl.value.trim();
    if (sourceUrl) {
      formData.append("source_url", sourceUrl);
    }

    setParsingState(
      true,
      `Reading ${pluralize(selectedPhotos.length, "image")} and organizing recipe…`
    );
    try {
      const recipe = await apiFetch("/api/recipes/parse-images", {
        method: "POST",
        body: formData,
      });
      clearSelectedPhotos();
      el.photosSourceUrl.value = "";
      renderRecipeDetail(recipe);
      window.location.hash = `#recipe/${recipe.id}`;
    } catch (err) {
      if (err.message !== "AUTH_REQUIRED") {
        showParseError(err.message);
      }
    } finally {
      setParsingState(false);
    }
  });

  el.backBtn.addEventListener("click", () => {
    window.location.hash = "";
  });

  el.detailListBtn.addEventListener("click", () => {
    if (!currentRecipeId) return;
    toggleShoppingListId(currentRecipeId);
  });

  el.openGroceryListBtn.addEventListener("click", () => {
    checkedGroceryKeys = new Set();
    window.location.hash = "#grocery-list";
  });

  el.clearShoppingBtn.addEventListener("click", () => {
    shoppingListIds = [];
    checkedGroceryKeys = new Set();
    saveShoppingListIds();
    renderRecipeList(homeRecipes);
  });

  el.groceryBackBtn.addEventListener("click", () => {
    window.location.hash = "";
  });

  el.groceryClearBtn.addEventListener("click", () => {
    shoppingListIds = [];
    checkedGroceryKeys = new Set();
    saveShoppingListIds();
    renderGroceryView({ recipes: [], aisles: [], total_items: 0 });
  });

  el.copyNotesBtn.addEventListener("click", async () => {
    const { text, count } = buildNotesExportText();
    if (!count) {
      showGroceryExportStatus("All items are checked off — uncheck items to export them.");
      return;
    }
    const ok = await copyTextToClipboard(text);
    showGroceryExportStatus(
      ok
        ? `Copied ${pluralize(count, "item")} — paste into Apple Notes!`
        : "Could not copy automatically. Try selecting the list manually."
    );
  });

  el.shareNotesBtn.addEventListener("click", async () => {
    if (typeof navigator.share !== "function") return;
    const { text, count } = buildNotesExportText();
    if (!count) {
      showGroceryExportStatus("All items are checked off — uncheck items to export them.");
      return;
    }
    try {
      await navigator.share({ title: "Grocery List", text });
    } catch (err) {
      if (err && err.name !== "AbortError") {
        showGroceryExportStatus("Share canceled or unavailable.");
      }
    }
  });

  function setIngredientViewMode(mode) {
    if (ingredientViewMode === mode) return;
    ingredientViewMode = mode;
    updateSortToggleUI();
    renderRecipeSections();
  }

  el.sortByStepBtn.addEventListener("click", () => setIngredientViewMode("step"));
  el.sortByAisleBtn.addEventListener("click", () => setIngredientViewMode("aisle"));

  el.deleteBtn.addEventListener("click", () => {
    el.deleteConfirm.hidden = !el.deleteConfirm.hidden;
  });

  el.cancelDeleteBtn.addEventListener("click", () => {
    el.deleteConfirm.hidden = true;
  });

  el.confirmDeleteBtn.addEventListener("click", async () => {
    if (!currentRecipeId) return;
    el.confirmDeleteBtn.disabled = true;
    try {
      await apiFetch(`/api/recipes/${currentRecipeId}`, { method: "DELETE" });
      shoppingListIds = shoppingListIds.filter((id) => id !== currentRecipeId);
      saveShoppingListIds();
      window.location.hash = "";
    } catch (err) {
      if (err.message !== "AUTH_REQUIRED") {
        alert(err.message);
      }
    } finally {
      el.confirmDeleteBtn.disabled = false;
    }
  });

  el.authForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    setPassword(el.authInput.value.trim());
    el.authInput.value = "";
    el.authError.hidden = true;
    route();
  });

  window.addEventListener("hashchange", route);
  window.addEventListener("online", updateOfflineBanner);
  window.addEventListener("offline", updateOfflineBanner);

  // Support opening with /?url=https://... (handy for bookmarks or mobile shortcuts)
  const params = new URLSearchParams(window.location.search);
  const sharedUrl = params.get("url");
  if (sharedUrl) {
    el.urlInput.value = sharedUrl;
    window.history.replaceState({}, "", window.location.pathname + window.location.hash);
  }

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  updateOfflineBanner();
  route();
})();
