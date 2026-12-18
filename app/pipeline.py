"""Daily pipeline:  collect -> skip already-scored -> sort (agriculture) -> sentiment -> ensemble -> store.

Run it by hand with:   python -m app.pipeline
"""
import threading
from datetime import datetime

from . import db, nlp
from .fetchers import IST, collect_all

_run_lock = threading.Lock()
state = {"running": False, "last_message": ""}


def run_pipeline(log=print):
    if not _run_lock.acquire(blocking=False):
        log("A pipeline run is already in progress.")
        return None
    state["running"] = True
    db.init_db()
    mode = nlp.active_mode()
    started = datetime.now(IST).isoformat(timespec="seconds")
    run_id = db.start_run(mode, started)
    try:
        log(f"[{started}] Collecting news (model mode: {mode})")
        articles, stats = collect_all(log)
        known = db.existing_ids([a["id"] for a in articles])
        new = [a for a in articles if a["id"] not in known]
        log(f"Fetched {len(articles)} headlines, {len(new)} new")

        relevant = nlp.filter_relevant(new)
        keep = {a["id"] for a in relevant}
        db.mark_rejected([a for a in new if a["id"] not in keep], started)
        log(f"{len(relevant)} agriculture-relevant (cutoff r_score > {nlp.config.RELEVANCE_CUTOFF})")

        nlp.score_articles(relevant)
        for a in relevant:
            a["is_demo"] = 0
        inserted = db.insert_articles(relevant)

        ok_sources = sum(1 for s in stats.values() if s["ok"])
        status = "success" if ok_sources else "failed"
        if inserted:
            with db.get_conn() as conn:  # live data replaces any demo rows
                conn.execute("DELETE FROM articles WHERE is_demo=1")
        msg = f"{inserted} new articles from {ok_sources}/{len(stats)} sources"
        db.finish_run(run_id, finished_at=datetime.now(IST).isoformat(timespec="seconds"), status=status,
                      fetched=len(articles), new_items=len(new), relevant=len(relevant), inserted=inserted,
                      message=msg, source_stats=stats)
        state["last_message"] = msg
        log("Done: " + msg)
        return {"status": status, "inserted": inserted, "fetched": len(articles)}
    except Exception as exc:
        db.finish_run(run_id, finished_at=datetime.now(IST).isoformat(timespec="seconds"),
                      status="failed", message=str(exc)[:500])
        state["last_message"] = f"failed: {exc}"
        log(f"Pipeline failed: {exc}")
        raise
    finally:
        state["running"] = False
        _run_lock.release()


if __name__ == "__main__":
    run_pipeline()
