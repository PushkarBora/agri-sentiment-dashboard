"""Collect the latest headlines from RSS feeds and (optionally) keyed news APIs."""
import calendar
import hashlib
import html
import re
from datetime import datetime, timedelta, timezone

import feedparser
import requests

from . import config
from .sources import SOURCES

IST = timezone(timedelta(hours=5, minutes=30))
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 AgriSentimentBot/1.0",
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
}
TAG_RE = re.compile(r"<[^>]+>")


def clean_text(s):
    if not s:
        return ""
    s = html.unescape(TAG_RE.sub(" ", s))
    return re.sub(r"\s+", " ", s).strip()


def article_id(title):
    norm = re.sub(r"[^a-z0-9]+", "", title.lower())
    return hashlib.sha1(norm.encode()).hexdigest()[:16]


def _to_dt(struct):
    if not struct:
        return None
    try:
        return datetime.fromtimestamp(calendar.timegm(struct), tz=timezone.utc)
    except Exception:
        return None


def _make(title, summary, url, published, src, publisher=None):
    now = datetime.now(timezone.utc)
    published = published or now
    if published > now + timedelta(hours=1):
        published = now
    pub_ist = published.astimezone(IST)
    return {
        "id": article_id(title),
        "title": title,
        "summary": summary[:600],
        "url": url,
        "source_id": src["id"],
        "source": src["name"],
        "source_group": src["group"],
        "publisher": publisher or src["name"],
        "agri_feed": src.get("agri", False),
        "published_at": pub_ist.isoformat(timespec="seconds"),
        "date": pub_ist.strftime("%Y-%m-%d"),
        "fetched_at": now.astimezone(IST).isoformat(timespec="seconds"),
    }


def fetch_rss(src):
    resp = requests.get(src["url"], headers=HEADERS, timeout=config.HTTP_TIMEOUT)
    resp.raise_for_status()
    feed = feedparser.parse(resp.content)
    items = []
    for e in feed.entries:
        title = clean_text(e.get("title"))
        if not title:
            continue
        publisher = None
        if "news.google.com" in src["url"]:
            # Google News titles end in " - Publisher"; keep the real publisher name
            src_info = e.get("source") or {}
            publisher = src_info.get("title") if isinstance(src_info, dict) else None
            if " - " in title:
                head, tail = title.rsplit(" - ", 1)
                publisher = publisher or tail.strip()
                title = head.strip()
        summary = clean_text(e.get("summary") or e.get("description"))
        if summary.startswith(title):
            summary = summary[len(title):].strip(" -–")
        published = _to_dt(e.get("published_parsed") or e.get("updated_parsed"))
        items.append(_make(title, summary, e.get("link"), published, src, publisher))
    return items


# ---------------- optional keyed APIs ----------------
API_QUERY = "agriculture OR farmers OR crop OR kharif OR rabi OR MSP OR mandi"


def _iso(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def fetch_newsapi():
    src = {"id": "newsapi", "name": "NewsAPI.org", "group": "API", "agri": True}
    r = requests.get("https://newsapi.org/v2/everything", timeout=config.HTTP_TIMEOUT, params={
        "q": f"India AND ({API_QUERY})", "language": "en", "sortBy": "publishedAt",
        "pageSize": 100, "apiKey": config.NEWSAPI_KEY})
    r.raise_for_status()
    return [_make(clean_text(a.get("title")), clean_text(a.get("description")), a.get("url"),
                  _iso(a.get("publishedAt") or ""), src, (a.get("source") or {}).get("name"))
            for a in r.json().get("articles", []) if a.get("title")]


def fetch_gnewsio():
    src = {"id": "gnewsio", "name": "GNews.io", "group": "API", "agri": True}
    r = requests.get("https://gnews.io/api/v4/search", timeout=config.HTTP_TIMEOUT, params={
        "q": "agriculture OR farmers", "country": "in", "lang": "en", "max": 50, "apikey": config.GNEWS_KEY})
    r.raise_for_status()
    return [_make(clean_text(a.get("title")), clean_text(a.get("description")), a.get("url"),
                  _iso(a.get("publishedAt") or ""), src, (a.get("source") or {}).get("name"))
            for a in r.json().get("articles", []) if a.get("title")]


def fetch_newsdata():
    src = {"id": "newsdata", "name": "NewsData.io", "group": "API", "agri": True}
    r = requests.get("https://newsdata.io/api/1/latest", timeout=config.HTTP_TIMEOUT, params={
        "q": "agriculture", "country": "in", "language": "en", "apikey": config.NEWSDATA_KEY})
    r.raise_for_status()
    out = []
    for a in r.json().get("results", []) or []:
        if not a.get("title"):
            continue
        pub = None
        if a.get("pubDate"):
            try:
                pub = datetime.strptime(a["pubDate"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            except ValueError:
                pass
        out.append(_make(clean_text(a["title"]), clean_text(a.get("description")), a.get("link"), pub, src,
                         a.get("source_name") or a.get("source_id")))
    return out


def collect_all(log=print):
    """Fetch every enabled source. Returns (articles, per-source stats)."""
    jobs = [(s, lambda s=s: fetch_rss(s)) for s in SOURCES if s.get("enabled", True)]
    if config.NEWSAPI_KEY:
        jobs.append(({"id": "newsapi", "name": "NewsAPI.org"}, fetch_newsapi))
    if config.GNEWS_KEY:
        jobs.append(({"id": "gnewsio", "name": "GNews.io"}, fetch_gnewsio))
    if config.NEWSDATA_KEY:
        jobs.append(({"id": "newsdata", "name": "NewsData.io"}, fetch_newsdata))

    cutoff = (datetime.now(IST) - timedelta(days=config.MAX_ARTICLE_AGE_DAYS)).strftime("%Y-%m-%d")
    articles, stats = {}, {}
    for src, fn in jobs:
        via, note = "direct", None
        try:
            try:
                raw = fn()
            except Exception as exc:
                if not src.get("fallback"):
                    raise
                # direct feed refused (e.g. PIB returns 403 to scripts): use the backup route
                via, note = "backup", f"Direct feed unavailable ({str(exc)[:80]}); collected via Google News"
                raw = fetch_rss({**src, "url": src["fallback"]})
            items = [a for a in raw if a["date"] >= cutoff]
            for a in items:
                articles.setdefault(a["id"], a)  # first source wins for duplicates
            stats[src["id"]] = {"name": src["name"], "ok": True, "count": len(items), "via": via, "note": note}
            log(f"  ✓ {src['name']}: {len(items)} items" + (" (via backup route)" if via == "backup" else ""))
        except Exception as exc:  # one broken feed never stops the run
            stats[src["id"]] = {"name": src["name"], "ok": False, "count": 0, "error": str(exc)[:200]}
            log(f"  ✗ {src['name']}: {exc}")
    return list(articles.values()), stats
