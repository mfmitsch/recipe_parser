# Simmer — Simple Recipe Parser

A minimal, mobile-first web app (PWA) that turns recipe URLs, pasted text, or multiple cookbook/note-card photos into clean, phone-friendly recipes using the **Google Gemini API**.

## Features

- **Link, Paste Text, or Multi-Photo Input:** Parse from a recipe URL (with HTTP/2 + one-click fallback when sites block automated fetches), pasted recipe text, or up to 8 screenshots / cookbook pages / two-sided note cards at once.
- **Multi-Part Recipes & Dish Overview:** Automatically gives a brief dish overview and splits multi-component recipes (like *Croutons* + *Soup* or *Cake* + *Frosting*) into separate Ingredients and Steps sections.
- **By Step & By Grocery Aisle Views:** Ingredients are ordered by the step(s) they appear in (with step numbers in parentheses) for cooking, with a one-tap toggle to group everything by grocery aisle (`Produce`, `Bakery & Bread`, `Dairy & Eggs`, `Canned & Jarred`, `Oils & Sauces`, `Spices & Seasonings`, etc.).
- **Cumulative Multi-Recipe Grocery List:** Select multiple saved recipes to build a combined, aisle-grouped shopping list (auto-deduplicating unmeasured staples) with one-tap **Copy for Notes** and native **iOS Share to Notes** export.
- **Persistent Saved Library & Mobile PWA:** Saved in SQLite, installable to your iPhone or Android home screen, with offline caching for saved recipes.
- **Optional Passcode Lock:** Set `APP_PASSWORD` when hosting publicly so only you can view and parse recipes with your API key.

---

## 1. Run Locally

1. Get a free Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).
2. Create your `.env` file:
   ```bash
   cp .env.example .env
   ```
   Open `.env` and set `GEMINI_API_KEY=...`.
3. Install dependencies and start the server:
   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   .venv/bin/uvicorn app.main:app --reload --port 8000
   ```
4. Open [http://localhost:8000](http://localhost:8000) in your browser.

---

## 2. Deploy Online (Access From Your Phone Anywhere)

### Option A: Google Cloud Run + Firestore (Always Free friendly)
1. Push this repo to GitHub.
2. In [Google Cloud Console](https://console.cloud.google.com/), open **Firestore** → click **Create database** → choose **Standard / Native mode** (leave database ID as `(default)`).
3. Open **Cloud Run** → **Deploy container** → **Service** → **Continuously deploy from a repository (GitHub)** and select this repo (it will automatically detect the `Dockerfile`).
4. Set **Authentication** to **Allow unauthenticated invocations** (so your iPhone can open it; protect it with `APP_PASSWORD` below).
5. Under **Containers → Variables & Secrets**, add environment variables:
   - `STORAGE_BACKEND` = `firestore`
   - `GEMINI_API_KEY` = your Gemini API key
   - `APP_PASSWORD` = a passcode to protect your hosted app
6. Click **Create**. Cloud Run gives you an `https://...run.app` URL and auto-deploys on future pushes.

### Option B: Railway
1. Push this folder to a GitHub repo.
2. In [Railway](https://railway.app/), click **New Project -> Deploy from GitHub repo**.
3. Add a **Volume** mounted at `/data`.
4. Add environment variables:
   - `GEMINI_API_KEY` = your Gemini key
   - `DB_PATH` = `/data/recipes.db`
   - `APP_PASSWORD` = *(optional)* a passcode to protect your hosted app
5. Generate a public domain under **Settings -> Networking**.

### Option C: Render
1. Push this folder to GitHub.
2. In [Render](https://render.com/), choose **New -> Blueprint** (it will automatically read `render.yaml`).
3. Enter `GEMINI_API_KEY` (and optionally `APP_PASSWORD`) when prompted.

### Option D: Fly.io
```bash
fly launch --no-deploy
fly volumes create simmer_data --size 1 --region iad
fly secrets set GEMINI_API_KEY="your-key" APP_PASSWORD="your-passcode"
fly deploy
```

---

## 3. Add to Your Phone's Home Screen

- **iPhone (Safari):** Open your deployed URL -> tap the **Share** button -> **Add to Home Screen**.
- **Android (Chrome):** Open your deployed URL -> tap the **⋮** menu -> **Install app** / **Add to Home screen**.

---

## Running Tests

```bash
.venv/bin/pytest
```
