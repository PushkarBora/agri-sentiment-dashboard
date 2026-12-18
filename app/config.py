"""Central configuration. Values can be overridden in a `.env` file at the project root."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:  # python-dotenv is optional
    pass

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)


def _bool(name, default):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


# ---- Storage -------------------------------------------------------------
DB_PATH = Path(os.getenv("DB_PATH", DATA_DIR / "agri_sentiment.db"))

# ---- Models ----------------------------------------------------------------
# auto  : use transformer models if torch + transformers are installed, else lite
# full  : always use transformers (zero-shot relevance + FinBERT/DistilRoBERTa/Cardiff + VADER + TextBlob)
# lite  : keyword relevance + VADER + TextBlob only (fast, no GPU, no big downloads)
MODEL_MODE = os.getenv("MODEL_MODE", "auto").lower()
RELEVANCE_MODEL = os.getenv("RELEVANCE_MODEL", "facebook/bart-large-mnli")
RELEVANCE_LABELS = ["agriculture", "non agriculture"]          # same as r_score.py
RELEVANCE_CUTOFF = float(os.getenv("RELEVANCE_CUTOFF", "0.8"))  # same as r_score.py
ZERO_SHOT_BATCH = int(os.getenv("ZERO_SHOT_BATCH", "8"))
TRANSFORMER_BATCH = int(os.getenv("TRANSFORMER_BATCH", "64"))
GPU_DEVICE = int(os.getenv("GPU_DEVICE", "0"))

SENTIMENT_MODELS = {
    "finbert": "ProsusAI/finbert",
    "bert": "mrm8488/distilroberta-finetuned-financial-news-sentiment-analysis",
    "generalbert": "cardiffnlp/twitter-roberta-base-sentiment-latest",
}

# Ensemble weights (re-normalised over whichever models are available).
ENSEMBLE_WEIGHTS = {
    "finbert": float(os.getenv("W_FINBERT", "0.25")),
    "bert": float(os.getenv("W_BERT", "0.25")),
    "generalbert": float(os.getenv("W_GENERALBERT", "0.20")),
    "vader": float(os.getenv("W_VADER", "0.15")),
    "textblob": float(os.getenv("W_TEXTBLOB", "0.15")),
}
LABEL_THRESHOLD = float(os.getenv("LABEL_THRESHOLD", "0.05"))

# ---- Optional news API keys (leave blank to skip) --------------------------
NEWSAPI_KEY = os.getenv("NEWSAPI_KEY", "").strip()      # https://newsapi.org
GNEWS_KEY = os.getenv("GNEWS_KEY", "").strip()          # https://gnews.io
NEWSDATA_KEY = os.getenv("NEWSDATA_KEY", "").strip()    # https://newsdata.io

# ---- Scheduling ----------------------------------------------------------
TIMEZONE = os.getenv("TIMEZONE", "Asia/Kolkata")
UPDATE_TIMES = [t.strip() for t in os.getenv("UPDATE_TIMES", "06:30,18:30").split(",") if t.strip()]
RUN_ON_STARTUP = _bool("RUN_ON_STARTUP", True)
STALE_AFTER_HOURS = float(os.getenv("STALE_AFTER_HOURS", "12"))
MAX_ARTICLE_AGE_DAYS = int(os.getenv("MAX_ARTICLE_AGE_DAYS", "30"))
HTTP_TIMEOUT = int(os.getenv("HTTP_TIMEOUT", "25"))

# ---- Admin -----------------------------------------------------------------
# If set, the "Refresh now" button / POST /api/refresh needs this token.
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "").strip()

# ---- Visitor counter ---------------------------------------------------------
# Added to the displayed totals, e.g. to carry over a count from an older website.
VISITOR_OFFSET = int(os.getenv("VISITOR_OFFSET", "0"))

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))
