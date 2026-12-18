"""SQLite storage."""
import json
import sqlite3
from contextlib import contextmanager

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    summary TEXT,
    url TEXT,
    source_id TEXT,
    source TEXT,
    source_group TEXT,
    publisher TEXT,
    topic TEXT,
    published_at TEXT,
    date TEXT,
    fetched_at TEXT,
    r_score REAL,
    relevance_method TEXT,
    finbert_score REAL, finbert_label TEXT, finbert_positive REAL, finbert_neutral REAL, finbert_negative REAL,
    bert_score REAL, bert_label TEXT, bert_positive REAL, bert_neutral REAL, bert_negative REAL,
    generalbert_score REAL, generalbert_label TEXT, generalbert_positive REAL, generalbert_neutral REAL, generalbert_negative REAL,
    vader_score REAL, vader_label TEXT, vader_positive REAL, vader_neutral REAL, vader_negative REAL,
    textblob_score REAL, textblob_label TEXT, textblob_subjectivity REAL,
    ensemble_score REAL,
    ensemble_label TEXT,
    agreement REAL,
    models_used TEXT,
    is_demo INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_articles_date ON articles(date);
CREATE INDEX IF NOT EXISTS idx_articles_source ON articles(source_id);
CREATE INDEX IF NOT EXISTS idx_articles_label ON articles(ensemble_label);

CREATE TABLE IF NOT EXISTS rejected (
    id TEXT PRIMARY KEY,
    r_score REAL,
    seen_at TEXT
);

CREATE TABLE IF NOT EXISTS visits (
    vid TEXT NOT NULL,      -- one-way hash of a random browser ID (no IP, no personal data)
    day TEXT NOT NULL,      -- YYYY-MM-DD, IST
    hits INTEGER DEFAULT 1,
    PRIMARY KEY (vid, day)
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT,
    finished_at TEXT,
    status TEXT,
    mode TEXT,
    fetched INTEGER,
    new_items INTEGER,
    relevant INTEGER,
    inserted INTEGER,
    message TEXT,
    source_stats TEXT
);
"""

ARTICLE_COLUMNS = [
    "id", "title", "summary", "url", "source_id", "source", "source_group", "publisher", "topic",
    "published_at", "date", "fetched_at", "r_score", "relevance_method",
    "finbert_score", "finbert_label", "finbert_positive", "finbert_neutral", "finbert_negative",
    "bert_score", "bert_label", "bert_positive", "bert_neutral", "bert_negative",
    "generalbert_score", "generalbert_label", "generalbert_positive", "generalbert_neutral", "generalbert_negative",
    "vader_score", "vader_label", "vader_positive", "vader_neutral", "vader_negative",
    "textblob_score", "textblob_label", "textblob_subjectivity",
    "ensemble_score", "ensemble_label", "agreement", "models_used", "is_demo",
]


def connect():
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


@contextmanager
def get_conn():
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_conn() as conn:
        conn.executescript(SCHEMA)


def existing_ids(ids):
    if not ids:
        return set()
    out = set()
    with get_conn() as conn:
        ids = list(ids)
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            marks = ','.join('?' * len(chunk))
            q = f"SELECT id FROM articles WHERE id IN ({marks}) UNION SELECT id FROM rejected WHERE id IN ({marks})"
            out.update(r["id"] for r in conn.execute(q, chunk + chunk))
    return out


def insert_articles(rows):
    if not rows:
        return 0
    cols = ARTICLE_COLUMNS
    sql = f"INSERT OR IGNORE INTO articles ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})"
    with get_conn() as conn:
        cur = conn.executemany(sql, [[r.get(c) for c in cols] for r in rows])
        return cur.rowcount


def start_run(mode, started_at):
    with get_conn() as conn:
        cur = conn.execute("INSERT INTO runs (started_at, status, mode) VALUES (?, 'running', ?)", (started_at, mode))
        return cur.lastrowid


def finish_run(run_id, **kw):
    if "source_stats" in kw and not isinstance(kw["source_stats"], str):
        kw["source_stats"] = json.dumps(kw["source_stats"])
    sets = ", ".join(f"{k}=?" for k in kw)
    with get_conn() as conn:
        conn.execute(f"UPDATE runs SET {sets} WHERE id=?", (*kw.values(), run_id))


def last_runs(n=10):
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (n,))]


def mark_rejected(rows, seen_at):
    with get_conn() as conn:
        conn.executemany("INSERT OR IGNORE INTO rejected (id, r_score, seen_at) VALUES (?, ?, ?)",
                         [(r["id"], r.get("r_score"), seen_at) for r in rows])
