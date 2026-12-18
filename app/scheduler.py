"""Automatic daily updates (APScheduler, Indian Standard Time by default)."""
import threading
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from . import config, db
from .pipeline import run_pipeline

_scheduler = None


def _safe_run():
    try:
        run_pipeline()
    except Exception as exc:
        print(f"Scheduled run failed: {exc}")


def _is_stale():
    runs = [r for r in db.last_runs(20) if r["status"] == "success"]
    if not runs:
        return True
    last = datetime.fromisoformat(runs[0]["finished_at"])
    return datetime.now(last.tzinfo) - last > timedelta(hours=config.STALE_AFTER_HOURS)


def start_scheduler():
    global _scheduler
    if _scheduler:
        return
    _scheduler = BackgroundScheduler(timezone=config.TIMEZONE)
    for t in config.UPDATE_TIMES:
        hh, mm = t.split(":")
        _scheduler.add_job(_safe_run, CronTrigger(hour=int(hh), minute=int(mm), timezone=config.TIMEZONE),
                           id=f"daily_{hh}{mm}", misfire_grace_time=3600, coalesce=True, max_instances=1)
    _scheduler.start()
    print(f"Scheduler started: daily updates at {', '.join(config.UPDATE_TIMES)} ({config.TIMEZONE})")
    if config.RUN_ON_STARTUP and _is_stale():
        print("Data is missing or stale - starting an update now in the background")
        threading.Thread(target=_safe_run, daemon=True).start()


def stop_scheduler():
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def next_run_time():
    if not _scheduler:
        return None
    times = [j.next_run_time for j in _scheduler.get_jobs() if j.next_run_time]
    return min(times).isoformat(timespec="minutes") if times else None
