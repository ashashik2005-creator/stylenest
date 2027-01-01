# StyleNest

**Tagline:** *Where every outfit finds its way home.*

StyleNest is a responsive, installable (PWA) AI-based smart wardrobe and outfit recommendation web application built with Flask, MongoDB, OpenCV, TensorFlow/Keras (MobileNetV2), and Open-Meteo.

---

## Features

- **Editorial UI ("Midnight Obsidian & Electric Cobalt"):** Always-dark high-contrast design system defined once in `static/css/theme.css` (`0` hard-coded hex values inside `static/css/app.css`), `Fraunces` + `Plus Jakarta Sans` typography, Accessibility drawer (High Contrast & Larger Text), reduced-motion support, and mobile bottom tab bar with central upload action.
- **Accounts & Security:** Registration, login, logout (sidebar & Settings), profile & style preferences, hashed passwords (`Werkzeug`), CSRF protection on all mutations, private media isolation, JSON data export, and permanent account deletion.
- **Smart Upload & Wardrobe:** Drag-and-drop, mobile camera capture, bulk upload queue, JPG/PNG validation & EXIF stripping, search, multi-filters (category, colour, season, occasion, status), edit/delete, laundry status toggle, and optional purchase price.
- **Computer Vision & AI:**
  - **Dominant colour extraction** via **OpenCV k-means** with border/background suppression and CIE Lab fashion colour naming.
  - **Garment category classification** via a **real trained MobileNetV2 transfer-learning model** (`models/clothing_classifier.keras`). Honest fallback asks the user to choose manually whenever no model file exists. Every suggestion remains editable.
- **Weather & Outfit Studio:** Live **Open-Meteo** weather (no API key required), rule-based recommendation engine scoring colour harmony, weather, occasion, season, user preferences, recency, and like/dislike feedback; excludes laundry & donated items; `"Why this outfit"` explanations, **lock-one-item-and-rebuild**, and **Surprise me**.
- **Planner, History & Insights:** Monthly calendar planner with 7-day Open-Meteo forecast chips, click-to-schedule, idempotent `"Mark as worn"`, 6-month wear activity chart, streaks, occasion/category/colour breakdowns, unworn-item alerts (`45+` days), and wear history timeline.
- **Extra Features:**
  - Named **Lookbooks & Favourites** manager (`/lookbooks`)
  - **Shareable outfit collage PNG** (`1080×1350`, `/lookbooks/<id>/share.png`)
  - **Trip Packing List** built from Open-Meteo multi-day forecasts (`/packing`)
  - **Closet Health** hub (`/closet-health`): sustainability score (`0–100`), donate suggestions, wardrobe gap analysis, and real **cost per wear**
  - **Installable PWA** (`manifest.json` + `sw.js`)

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python `3.12.5`, Flask (blueprints), Flask-WTF (CSRF) |
| Database | MongoDB Atlas / MongoDB with PyMongo (`certifi` TLS) |
| Frontend | Jinja2, HTML5, CSS3, vanilla JS, Bootstrap 5.3 |
| Image & AI | OpenCV (`opencv-python-headless`), Pillow, TensorFlow `2.20.0` / Keras `3.16.0` |
| Weather | Open-Meteo Geocoding & Forecast API (no API key) |
| Testing | `pytest`, `mongomock` |

---

## Project Structure

```text
StyleNest/
├── app.py                     # Flask factory, blueprints, CSRF, security headers
├── requirements.txt           # Pinned dependencies (Python 3.12.5)
├── .env.example               # Environment template (copy to .env)
├── models/
│   ├── db.py                  # MongoDB connection, indexes (6 collections), export/delete
│   ├── schemas.py             # Categories, occasions, seasons, colour constants
│   ├── clothing_classifier.keras  # Trained MobileNetV2 weights (included for deployment)
│   ├── class_names.json       # Trained class list
│   └── metrics.json           # Real held-out test metrics
├── routes/                    # Blueprints: main, auth, dashboard, wardrobe, outfits, planner, extras
├── services/                  # image, color, classifier, weather, recommendation, insights, extras
├── templates/                 # Jinja2 templates (auth, wardrobe, outfits, planner, insights, extras)
├── static/                    # theme.css, app.css, JS modules, icons, manifest.json, sw.js
├── scripts/
│   ├── train_classifier.py    # Real MobileNetV2 transfer-learning training script
│   └── seed_demo.py           # Opt-in presentation demo-data script
└── tests/                     # 19+ automated pytest tests (auth, wardrobe, AI, weather, planner, extras)
```

---

## Local Setup

1. **Create and activate a virtual environment (Python 3.12.5):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. **Install pinned dependencies:**
   ```powershell
   python -m pip install -r requirements.txt
   ```
3. **Configure environment variables:**
   Copy `.env.example` to `.env` and fill in your values (never commit `.env`):
   ```env
   FLASK_ENV=development
   PORT=5000
   SECRET_KEY=<generate-a-random-64-char-hex-string>
   MONGODB_URI=<your-mongodb-atlas-or-local-uri>
   MONGODB_DB=stylenest
   UPLOAD_FOLDER=uploads
   MAX_CONTENT_LENGTH_MB=8
   ```
4. **Run the development server:**
   ```powershell
   .\.venv\Scripts\python.exe app.py
   ```
   Open **http://127.0.0.1:5000** in your browser.

---

## AI Model Training & Real Accuracy

- **Dataset:** [Clothing Dataset (Full)](https://github.com/alexeygrigorev/clothing-dataset) by Alexey Grigorev
- **Licence:** **CC0 1.0 Universal (Public Domain)** — free for academic and commercial use.
- **Download:**
  ```powershell
  git clone https://github.com/alexeygrigorev/clothing-dataset.git datasets/clothing-dataset
  ```
- **Train (CPU or GPU):**
  ```powershell
  .\.venv\Scripts\python.exe scripts\train_classifier.py --data-dir datasets/clothing-dataset --epochs 12 --fine-tune-epochs 6
  ```
- **Real Held-Out Test Results (`n = 765`, `train: 3,566 / val: 765 / test: 765`, `5,096` images):**
  - **Overall Test Accuracy:** **`79.74%`** (`loss = 0.5471`)
  - **Per-class results:**

| Category | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| `footwear` | 95.59% | 100.00% | 97.74% | 65 |
| `trousers` | 95.14% | 91.33% | 93.20% | 150 |
| `accessory` *(hats only)* | 100.00% | 73.08% | 84.44% | 26 |
| `t-shirt` | 89.62% | 75.40% | 81.90% | 309 |
| `dress` | 59.63% | 84.42% | 69.89% | 77 |
| `jacket` | 72.22% | 66.67% | 69.33% | 78 |
| `shirt` | 41.94% | 65.00% | 50.98% | 60 |
| `jeans` | — | — | — | 0 *(missing)* |

- **Honest limitations:**
  - `jeans` has **0 images** in this dataset (denim jeans are grouped inside `Pants`), so jeans photos are currently classified as `trousers`.
  - `accessory` contains **only hats** (`171` images), so non-hat accessories may need manual selection.
  - `shirt` overlaps visually with longsleeve tees/polos (`41.94%` precision). Users can always edit any suggestion.
  - *Windows note:* `tensorflow==2.20.0` paired with `numpy==2.3.5` is pinned in `requirements.txt` because `tensorflow==2.22.1` hit an Application Control DLL block on Windows.
  - The trained classifier is included in the public repository so Vercel can package and run the same inference model.

---

## Presentation Demo Data (Optional)

The app **never** inserts fake data automatically. For live presentations, run the clearly labelled opt-in script:

```powershell
# Seed demo account (12 sample items, 3 lookbooks, 8 wear logs, 3 planned days)
.\.venv\Scripts\python.exe scripts\seed_demo.py --email demo@stylenest.local --password DemoUser!23

# Cleanly remove the demo account and its demo image files afterwards
.\.venv\Scripts\python.exe scripts\seed_demo.py --email demo@stylenest.local --reset
```

---

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v
```

All tests run against an isolated in-memory `mongomock` database and temporary upload directory. MongoDB initialization is deferred until the first request, so importing the application during test collection does not connect to or modify your configured database.

---

## Security Checklist

- Passwords hashed with `werkzeug.security.generate_password_hash`
- Global CSRF protection (`Flask-WTF`) on all state-changing forms and AJAX endpoints
- Strict per-user MongoDB scoping on every wardrobe, outfit, lookbook, planner, history, feedback, and media query
- Image uploads validated by extension **and** Pillow format check, EXIF stripped, saved under UUID filenames outside `static/`
- Safe path resolution prevents directory traversal on `/media/<id>` and account deletion
- Security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`
- Production cookies: `HttpOnly`, `SameSite=Lax`, and `Secure` when `FLASK_ENV=production`
- Open-redirect protection on login `next` parameter
- Secrets (`.env`), raw datasets (`datasets/`), user uploads (`uploads/`), and all other model binaries are gitignored; the one production classifier is included for serverless inference

---

## Free Vercel Deployment (Web + Installable Mobile PWA)

StyleNest is one responsive Flask PWA for desktop browsers and installable mobile browsers; it does not require separate native apps.

1. Import the GitHub repository into a Vercel project. The project is configured for Python 3.12 in `.python-version`; `vercel.json` allows up to 300 seconds for cold model startup and analysis.
2. Create a **private** Vercel Blob store and connect it to the project. The app persists user photos there and still serves them only through authenticated, per-user routes. Vercel supplies the store credentials to the project; do not make user photos public.
3. Add these Vercel environment variables for Production and Preview:
   - `SECRET_KEY`: a long, random secret unique to the deployment.
   - `MONGODB_URI`: the MongoDB Atlas connection string; allow network access from Vercel as appropriate.
   - `MONGODB_DB=stylenest`
   - `FLASK_ENV=production`
4. Confirm the Vercel project is eligible for Large Functions. TensorFlow exceeds the standard Python function bundle limit; Vercel Large Functions support bundles up to 5 GB for eligible projects. The trained classifier artifact is included in the repository. If the build reports a 500 MB limit, add `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` to the project's Production and Preview environment variables, ensure Fluid Compute with Active CPU is enabled, and redeploy.
5. Deploy, then test registration/login, photo upload, private media access, account deletion, and PWA installation on both desktop and a mobile browser.

The browser compresses large photos before sending them to Vercel's request-limited function, while keeping the same JPG/PNG workflow. Hobby is free but has monthly usage and storage quotas; exceeding a quota can pause the affected service until its allowance resets. Review current Vercel Hobby and Blob limits before inviting users. Never commit `.env` or paste its values into GitHub.

For non-Vercel hosts, set `FLASK_ENV=production`, `SECRET_KEY`, `MONGODB_URI`, `MONGODB_DB`, and a persistent `UPLOAD_FOLDER`, then run:

```bash
gunicorn -w 2 -b 0.0.0.0:${PORT:-5000} app:app
```
