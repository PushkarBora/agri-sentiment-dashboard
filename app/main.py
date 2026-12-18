"""FastAPI app: JSON API + the dashboard (static files) + the daily scheduler."""
import csv
import hashlib
import io
import json
import re
import threading
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta

from fastapi import Body, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import config, db, nlp
from .pipeline import run_pipeline, state
from .scheduler import next_run_time, start_scheduler, stop_scheduler
from .sources import API_SOURCES, SOURCES

MODEL_INFO = [
    {"key": "finbert", "name": "FinBERT", "hf": "ProsusAI/finbert", "kind": "Transformer · financial"},
    {"key": "bert", "name": "DistilRoBERTa-Fin", "hf": config.SENTIMENT_MODELS["bert"], "kind": "Transformer · financial news"},
    {"key": "generalbert", "name": "Cardiff RoBERTa", "hf": config.SENTIMENT_MODELS["generalbert"], "kind": "Transformer · general"},
    {"key": "vader", "name": "VADER", "hf": None, "kind": "Lexicon · rule-based"},
    {"key": "textblob", "name": "TextBlob", "hf": None, "kind": "Lexicon · pattern"},
]


@asynccontextmanager
async def lifespan(app):
    db.init_db()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(title="Agri News Sentiment Dashboard – ICAR-IASRI", lifespan=lifespan)

# --------------------------------------------------------------------------- helpers

def _where(start=None, end=None, sources=None, sentiment=None, topic=None, q=None):
    clauses, params = ["ensemble_score IS NOT NULL"], []
    if start:
        clauses.append("date >= ?"); params.append(start)
    if end:
        clauses.append("date <= ?"); params.append(end)
    if sources:
        ids = [s for s in sources.split(",") if s]
        if ids:
            clauses.append(f"source_id IN ({','.join('?' * len(ids))})"); params += ids
    if sentiment and sentiment != "all":
        clauses.append("ensemble_label = ?"); params.append(sentiment)
    if topic and topic != "all":
        clauses.append("topic = ?"); params.append(topic)
    if q:
        clauses.append("(title LIKE ? OR summary LIKE ? OR publisher LIKE ?)"); params += [f"%{q}%"] * 3
    return " WHERE " + " AND ".join(clauses), params


def _rows(sql, params=()):
    with db.get_conn() as conn:
        return [dict(r) for r in conn.execute(sql, params)]


def _index(score):
    return None if score is None else round((score + 1) * 50, 1)


def Filters(start: str | None = None, end: str | None = None, sources: str | None = None,
            sentiment: str | None = None, topic: str | None = None, q: str | None = None):
    return dict(start=start, end=end, sources=sources, sentiment=sentiment, topic=topic, q=q)

# --------------------------------------------------------------------------- endpoints

@app.get("/api/meta")
def meta():
    runs = db.last_runs(20)
    last_ok = next((r for r in runs if r["status"] == "success"), None)
    stats = json.loads(last_ok["source_stats"]) if last_ok and last_ok.get("source_stats") else {}
    agg = _rows("SELECT COUNT(*) n, MIN(date) dmin, MAX(date) dmax, SUM(is_demo) demo FROM articles")[0]
    counts = {r["source_id"]: r["n"] for r in _rows("SELECT source_id, COUNT(*) n FROM articles GROUP BY source_id")}
    srcs = [{**{k: s[k] for k in ("id", "name", "group", "home")}, "enabled": s.get("enabled", True),
             "total": counts.get(s["id"], 0), "last": stats.get(s["id"])} for s in SOURCES]
    keys = {"newsapi": config.NEWSAPI_KEY, "gnewsio": config.GNEWS_KEY, "newsdata": config.NEWSDATA_KEY}
    srcs += [{**s, "enabled": bool(keys[s["id"]]), "total": counts.get(s["id"], 0), "last": stats.get(s["id"])}
             for s in API_SOURCES]
    extra = sorted(set(counts) - {s["id"] for s in srcs})  # e.g. imported CSV sources
    for sid in extra:
        name = _rows("SELECT source, source_group FROM articles WHERE source_id=? LIMIT 1", (sid,))[0]
        srcs.append({"id": sid, "name": name["source"], "group": name["source_group"] or "Archive",
                     "home": None, "enabled": True, "total": counts[sid], "last": None})
    return {
        "mode": nlp.active_mode(),
        "running": state["running"],
        "total_articles": agg["n"], "date_min": agg["dmin"], "date_max": agg["dmax"],
        "has_demo": bool(agg["demo"]),
        "last_update": last_ok["finished_at"] if last_ok else None,
        "last_run": runs[0] if runs else None,
        "next_update": next_run_time(),
        "update_times": config.UPDATE_TIMES, "timezone": config.TIMEZONE,
        "relevance": {"model": config.RELEVANCE_MODEL, "cutoff": config.RELEVANCE_CUTOFF},
        "weights": config.ENSEMBLE_WEIGHTS,
        "models": MODEL_INFO,
        "sources": srcs,
        "topics": list(nlp.TOPICS) + ["General Agriculture"],
        "refresh_requires_token": bool(config.ADMIN_TOKEN),
    }


@app.get("/api/summary")
def summary(start: str | None = None, end: str | None = None, sources: str | None = None,
            topic: str | None = None, q: str | None = None):
    f = Filters(start, end, sources, None, topic, q)
    where, p = _where(**f)
    s = _rows(f"""SELECT COUNT(*) n, AVG(ensemble_score) avg, AVG(agreement) agree,
        SUM(ensemble_label='positive') pos, SUM(ensemble_label='neutral') neu, SUM(ensemble_label='negative') neg,
        COUNT(DISTINCT source_id) nsrc, COUNT(DISTINCT publisher) npub, MAX(date) dmax FROM articles{where}""", p)[0]
    prev = None
    if start and end:
        d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
        span = (d1 - d0).days + 1
        pw, pp = _where(**{**f, "start": (d0 - timedelta(days=span)).isoformat(),
                           "end": (d0 - timedelta(days=1)).isoformat()})
        prev = _rows(f"SELECT AVG(ensemble_score) avg, COUNT(*) n FROM articles{pw}", pp)[0]
    latest = None
    if s["dmax"]:
        lw, lp = _where(**{**f, "start": s["dmax"], "end": s["dmax"]})
        latest = _rows(f"SELECT AVG(ensemble_score) avg, COUNT(*) n FROM articles{lw}", lp)[0]
        latest["date"] = s["dmax"]
        latest["index"] = _index(latest["avg"])
    top_pos = _rows(f"SELECT title, publisher, url, ensemble_score, date FROM articles{where} ORDER BY ensemble_score DESC LIMIT 3", p)
    top_neg = _rows(f"SELECT title, publisher, url, ensemble_score, date FROM articles{where} ORDER BY ensemble_score ASC LIMIT 3", p)
    return {
        **s, "index": _index(s["avg"]),
        "prev_avg": prev["avg"] if prev else None, "prev_index": _index(prev["avg"]) if prev else None,
        "prev_n": prev["n"] if prev else None,
        "latest": latest, "top_positive": top_pos, "top_negative": top_neg,
    }


@app.get("/api/trend")
def trend(start: str | None = None, end: str | None = None, sources: str | None = None,
          topic: str | None = None, q: str | None = None,
          granularity: str = Query("day", pattern="^(day|week|month)$")):
    where, p = _where(**Filters(start, end, sources, None, topic, q))
    key = {"day": "date", "week": "date(date, 'weekday 1', '-7 days')", "month": "substr(date,1,7)"}[granularity]
    model_cols = ", ".join(f"AVG({m['key']}_score) {m['key']}" for m in MODEL_INFO)
    rows = _rows(f"""SELECT {key} period, COUNT(*) n, AVG(ensemble_score) avg,
        SUM(ensemble_label='positive') pos, SUM(ensemble_label='neutral') neu, SUM(ensemble_label='negative') neg,
        {model_cols} FROM articles{where} GROUP BY period ORDER BY period""", p)
    for r in rows:
        r["index"] = _index(r["avg"])
    return rows


@app.get("/api/breakdown")
def breakdown(start: str | None = None, end: str | None = None, sources: str | None = None,
              topic: str | None = None, q: str | None = None):
    where, p = _where(**Filters(start, end, sources, None, topic, q))

    def grp(col, limit=None):
        lim = f" LIMIT {int(limit)}" if limit else ""
        return _rows(f"""SELECT {col} name, COUNT(*) n, AVG(ensemble_score) avg,
            SUM(ensemble_label='positive') pos, SUM(ensemble_label='neutral') neu, SUM(ensemble_label='negative') neg
            FROM articles{where} GROUP BY {col} ORDER BY n DESC{lim}""", p)
    return {"source": grp("source"), "publisher": grp("publisher", 12), "topic": grp("topic"),
            "group": grp("source_group")}


@app.get("/api/models")
def models(start: str | None = None, end: str | None = None, sources: str | None = None,
           topic: str | None = None, q: str | None = None):
    where, p = _where(**Filters(start, end, sources, None, topic, q))
    keys = [m["key"] for m in MODEL_INFO] + ["ensemble"]
    rows = _rows(f"SELECT {', '.join(k + '_score' for k in keys)} FROM articles{where}", p)
    out = []
    for m in MODEL_INFO + [{"key": "ensemble", "name": "Ensemble", "kind": "Weighted mean"}]:
        vals = [r[f"{m['key']}_score"] for r in rows if r[f"{m['key']}_score"] is not None]
        lab = Counter(nlp._label(v) for v in vals)
        out.append({**m, "n": len(vals), "avg": sum(vals) / len(vals) if vals else None,
                    "pos": lab["positive"], "neu": lab["neutral"], "neg": lab["negative"],
                    "weight": config.ENSEMBLE_WEIGHTS.get(m["key"])})
    # Pearson correlation between model scores
    avail = [o["key"] for o in out if o["n"] > 2]
    corr = []
    for a in avail:
        for b in avail:
            pairs = [(r[f"{a}_score"], r[f"{b}_score"]) for r in rows
                     if r[f"{a}_score"] is not None and r[f"{b}_score"] is not None]
            corr.append([a, b, _pearson(pairs)])
    return {"models": out, "corr": corr, "keys": avail}


def _pearson(pairs):
    n = len(pairs)
    if n < 3:
        return None
    xs, ys = zip(*pairs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in pairs)
    sx = sum((x - mx) ** 2 for x in xs) ** 0.5
    sy = sum((y - my) ** 2 for y in ys) ** 0.5
    return round(sxy / (sx * sy), 3) if sx and sy else None


STOP = set("""a an the and or of to in on for with by at from as is are was were be been it its this that these those
into over under after before about amid via vs new says say said will may can could would should than more most
up down out off per not no yet still also just how why what who when where which india indian govt government
centre center state states year years day days week month amp us its his her their our you your all one two three
s 1 2 3 4 5 6 7 8 9 10 rs cr crore lakh lakhs per cent percent pc demo jan feb mar apr may jun jul aug sep sept oct
nov dec january february march april june july august september october november december today amid""".split())


@app.get("/api/keywords")
def keywords(start: str | None = None, end: str | None = None, sources: str | None = None,
             topic: str | None = None, q: str | None = None, limit: int = 40):
    where, p = _where(**Filters(start, end, sources, None, topic, q))
    rows = _rows(f"SELECT title, ensemble_score FROM articles{where}", p)
    cnt, tot = Counter(), defaultdict(float)
    for r in rows:
        for w in set(re.findall(r"[a-z][a-z\-]{2,}", r["title"].lower())):
            if w in STOP:
                continue
            cnt[w] += 1
            tot[w] += r["ensemble_score"] or 0
    return [{"word": w, "n": n, "avg": round(tot[w] / n, 3)} for w, n in cnt.most_common(limit) if n > 1]


SORTS = {"newest": "published_at DESC", "oldest": "published_at ASC",
         "positive": "ensemble_score DESC", "negative": "ensemble_score ASC", "relevance": "r_score DESC"}


@app.get("/api/articles")
def articles(start: str | None = None, end: str | None = None, sources: str | None = None,
             sentiment: str | None = None, topic: str | None = None, q: str | None = None,
             sort: str = "newest", page: int = 1, size: int = Query(12, le=100)):
    where, p = _where(**Filters(start, end, sources, sentiment, topic, q))
    total = _rows(f"SELECT COUNT(*) n FROM articles{where}", p)[0]["n"]
    order = SORTS.get(sort, SORTS["newest"])
    items = _rows(f"SELECT * FROM articles{where} ORDER BY {order} LIMIT ? OFFSET ?",
                  p + [size, (max(page, 1) - 1) * size])
    return {"total": total, "page": page, "size": size, "items": items}


@app.get("/api/export.csv")
def export_csv(start: str | None = None, end: str | None = None, sources: str | None = None,
               sentiment: str | None = None, topic: str | None = None, q: str | None = None):
    where, p = _where(**Filters(start, end, sources, sentiment, topic, q))
    rows = _rows(f"SELECT * FROM articles{where} ORDER BY published_at DESC", p)
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    fname = f"agri_sentiment_{datetime.now():%Y%m%d}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.get("/api/runs")
def runs():
    return db.last_runs(15)


@app.post("/api/refresh")
def refresh(x_admin_token: str | None = Header(default=None)):
    if config.ADMIN_TOKEN and x_admin_token != config.ADMIN_TOKEN:
        raise HTTPException(401, "Invalid admin token")
    if state["running"]:
        return {"started": False, "message": "An update is already running"}
    threading.Thread(target=run_pipeline, daemon=True).start()
    return {"started": True, "message": "Update started"}


# --------------------------------------------------------------------------- visitor counter
VID_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")


def _today_ist():
    return (datetime.utcnow() + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")


def _visit_stats():
    today = _today_ist()
    r = _rows("""SELECT COALESCE(SUM(hits),0) total, COUNT(DISTINCT vid) uniq,
        COUNT(DISTINCT CASE WHEN day=? THEN vid END) today_uniq,
        COALESCE(SUM(CASE WHEN day=? THEN hits END),0) today_hits, MIN(day) since FROM visits""", (today, today))[0]
    off = config.VISITOR_OFFSET
    return {"total": r["total"] + off, "unique": r["uniq"] + off, "today": r["today_uniq"],
            "today_visits": r["today_hits"], "since": r["since"]}


@app.post("/api/visit")
def record_visit(payload: dict = Body(default={})):
    vid = str(payload.get("vid", ""))
    if VID_RE.match(vid):
        h = hashlib.sha256(("agri-sentiment:" + vid).encode()).hexdigest()[:24]
        with db.get_conn() as conn:
            conn.execute("""INSERT INTO visits (vid, day, hits) VALUES (?, ?, 1)
                ON CONFLICT(vid, day) DO UPDATE SET hits = hits + 1""", (h, _today_ist()))
    return _visit_stats()


@app.get("/api/visits")
def visits():
    return _visit_stats()


# --------------------------------------------------------------------------- static site
app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(config.STATIC_DIR / "index.html")
