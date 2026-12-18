# 🌾 Agri News Sentiment Monitor — ICAR-IASRI

An automatically-updating web dashboard for sentiment analysis of Indian agriculture and agri-market news.

**Pipeline:** Data collection (PIB, newspapers, market news, optional news APIs) → Articles → Sort (Agriculture, zero-shot BART-MNLI, r-score > 0.8) → Sentiment (FinBERT, DistilRoBERTa-financial, Cardiff RoBERTa, VADER, TextBlob) → Ensemble (one score) → Visualise.

Developed at ICAR-Indian Agricultural Statistics Research Institute, New Delhi
Dr. Ranjit Kumar Paul · Dr. Md Yeasin · Pushkar Bora

---

## 1. Run it in VS Code (Windows / Linux / macOS)

Needs **Python 3.10 or newer**.

```bash
# open the folder in VS Code, then in the terminal (Ctrl + `):
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux / macOS:
source .venv/bin/activate

pip install -r requirements.txt          # lite mode (quick start)
copy .env.example .env                   # Windows   (Linux/macOS: cp .env.example .env)
python run.py
```

Open **http://127.0.0.1:8000** in your browser.
On first start the dashboard immediately collects today's news in the background (about 30–60 s in lite mode). The "Updating news now…" pill in the top-right turns into "Updated …" when it's done.

You can also press **F5** in VS Code and choose **Run dashboard** (`.vscode/launch.json` is included).

Want to look at the layout before any live news arrives? Run `python -m scripts.seed_demo` — demo rows are clearly marked and are deleted automatically after the first live update.

## 2. Full research mode (transformer models)

```bash
pip install -r requirements-full.txt
# with an NVIDIA GPU, first:  pip install torch --index-url https://download.pytorch.org/whl/cu121
```

With `MODEL_MODE=auto` (default) the app switches to full mode automatically when PyTorch + transformers are installed. The first run downloads the models from Hugging Face (≈ 3 GB in total), after which each daily update takes a few minutes on CPU and well under a minute on a GPU.

| Mode | Relevance (Sort) | Sentiment models |
|------|------------------|------------------|
| full | `facebook/bart-large-mnli` zero-shot, labels *agriculture / non agriculture*, keep if r-score > 0.8 | FinBERT, DistilRoBERTa-financial, Cardiff RoBERTa, VADER, TextBlob |
| lite | agriculture keyword lexicon | VADER, TextBlob |

## 3. Automatic daily updates

The server updates itself every day at the times in `.env` (`UPDATE_TIMES=06:30,18:30`, IST) and also when it starts if the data are older than 12 hours. Keep `python run.py` running (on a lab server or a PC that stays on).

Alternative without keeping the server running: schedule `python -m app.pipeline` with **Windows Task Scheduler** or **cron**, e.g.
`30 6 * * *  cd /path/agri-sentiment-dashboard && .venv/bin/python -m app.pipeline`

Manual update: the **Update now** button on the dashboard, or `POST /api/refresh`. Set `ADMIN_TOKEN` in `.env` before putting the site on a public server, so only you can trigger updates.

## 4. News sources

Edit `app/sources.py` to add or remove feeds — each source fails independently, and its live status is shown in the **Sources & references** section.

* **Government:** PIB press releases (all ministries, filtered to agriculture), PIB agriculture releases, ICAR / APEDA / agriwelfare portals
* **Newspapers:** The Economic Times – Agriculture, The Hindu BusinessLine – Agri-Business, The Hindu – Agriculture, Down To Earth, Business Standard, Financial Express, Krishi Jagran
* **Market:** mandi prices / MSP / commodity / agri-export news
* **Aggregator:** Google News (Indian agriculture)
* **Optional APIs** (free keys in `.env`): NewsAPI.org, GNews.io, NewsData.io

Several newspapers are reached through Google News RSS limited to the paper's own site, because the papers' own RSS addresses change often.

## 5. Import your existing research data

The monthly CSVs produced by your `scored.py` (`scored/TET/<year>/<MM>.csv`) can be loaded so the historical series appear in the charts:

```bash
python -m scripts.import_scored_csv --root "D:/research/scored/TET" --source-id tet --source-name "The Economic Times"
```

## 6. A note on the scores (change from `scored.py`)

Each transformer score is computed as **P(positive) − P(negative)**:

* `scored.py` used `2 × P(top label) − 1` for FinBERT. That ignores which label won, so a headline FinBERT is 90 % sure is *negative* got a score of +0.8.
* For DistilRoBERTa and Cardiff it used `2 × P(positive) − 1`, which treats a neutral headline as strongly negative (−1 when P(positive) ≈ 0).

The importer recomputes these from the stored probability columns. Ensemble = weighted mean of the available model scores (weights in `.env`); label positive ≥ 0.05, negative ≤ −0.05. **Agri Sentiment Index = (ensemble + 1) × 50**.

## 7. Project layout

```
run.py                     start the web server
app/config.py              settings (.env)
app/sources.py             news feeds
app/fetchers.py            RSS + API collection, de-duplication
app/nlp.py                 relevance (r-score), 5 sentiment models, ensemble, topics
app/pipeline.py            daily pipeline (python -m app.pipeline)
app/scheduler.py           automatic daily updates
app/main.py                JSON API + website
static/                    dashboard (HTML, CSS, JS, ICAR-IASRI logo, ECharts, Lucide icons)
scripts/import_scored_csv.py   load historical scored CSVs
scripts/seed_demo.py       demo data for a preview
data/agri_sentiment.db     SQLite database (created automatically)
```

API: `/api/meta`, `/api/summary`, `/api/trend`, `/api/breakdown`, `/api/models`, `/api/keywords`, `/api/articles`, `/api/export.csv`, `/api/runs`, `POST /api/refresh` — all accept `start`, `end`, `sources`, `topic`, `q` filters. Interactive API docs: http://127.0.0.1:8000/docs

## 8. Deploying for others

Run behind Nginx/Apache on an institute server with `HOST=0.0.0.0`, set `ADMIN_TOKEN`, and keep the process alive with a service (systemd on Linux, NSSM on Windows). Use a single worker so the scheduler runs only once.
