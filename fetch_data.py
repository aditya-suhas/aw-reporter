import os
import requests
import logging
from datetime import datetime, timezone, timedelta, date
from config import AW_BASE_URL, AW_WINDOW_BUCKET, AW_WEB_BUCKET, AW_AFK_BUCKET, AW_VSCODE_BUCKET, DAY_CUTOFF_HOUR

logger = logging.getLogger(__name__)


def determine_report_date():
    """Return the calendar date to report on.

    If the current local time is before DAY_CUTOFF_HOUR (e.g. 4am),
    report on yesterday (since today barely has data yet).
    Otherwise report on today.
    """
    now = datetime.now().astimezone()
    if now.hour < DAY_CUTOFF_HOUR:
        target = (now - timedelta(days=1)).date()
        logger.info(f"Before {DAY_CUTOFF_HOUR}am cutoff — reporting on yesterday: {target}")
    else:
        target = now.date()
        logger.info(f"Reporting on today: {target}")
    return target


def get_last_reported_date():
    """Read the last successfully reported date from the marker file.

    Returns a date object, or None if the marker file doesn't exist.
    """
    marker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "last_run_date.txt")
    if not os.path.exists(marker):
        return None
    try:
        with open(marker) as f:
            text = f.read().strip()
        return date.fromisoformat(text)
    except (ValueError, OSError):
        logger.warning(f"Could not parse marker file: {marker}")
        return None


def get_unreported_dates():
    """Return a list of dates that still need reports, oldest first.

    Computes every date from (last_reported + 1) through yesterday.
    Caps at 7 days to prevent runaway backfill.
    Returns [yesterday] on first run (no marker file).
    """
    now = datetime.now().astimezone()
    if now.hour < DAY_CUTOFF_HOUR:
        yesterday = (now - timedelta(days=2)).date()
    else:
        yesterday = (now - timedelta(days=1)).date()

    last = get_last_reported_date()
    if last is None:
        logger.info(f"No marker file found — first run, will report on {yesterday}")
        return [yesterday]

    if last >= yesterday:
        logger.info(f"Already up to date (last reported: {last}, yesterday: {yesterday})")
        return []

    dates = []
    d = last + timedelta(days=1)
    while d <= yesterday:
        dates.append(d)
        d += timedelta(days=1)

    if len(dates) > 1:
        logger.info(f"Capping backfill to 1 day (oldest unreported: {dates[0]}, {len(dates)} pending)")
        dates = dates[:1]

    logger.info(f"Unreported dates: {[str(d) for d in dates]}")
    return dates


def get_day_boundaries(target_date):
    """Convert a date to local-midnight-to-midnight UTC ISO strings.

    Returns (start_iso, end_iso) as UTC ISO-8601 strings suitable for AW API.
    """
    local_tz = datetime.now().astimezone().tzinfo
    start_local = datetime(target_date.year, target_date.month, target_date.day,
                           0, 0, 0, tzinfo=local_tz)
    end_local = start_local + timedelta(days=1)
    start_utc = start_local.astimezone(timezone.utc)
    end_utc = end_local.astimezone(timezone.utc)
    logger.info(f"Fetching data for {target_date}: {start_utc.isoformat()} to {end_utc.isoformat()}")
    return start_utc.isoformat(), end_utc.isoformat()


def check_aw_running():
    try:
        r = requests.get(f"{AW_BASE_URL}/api/0/info", timeout=5)
        return r.status_code == 200
    except Exception as e:
        logger.debug(f"check_aw_running: {e}")
        return False

def fetch_events(bucket_id, start_iso, end_iso):
    params = {
        "start": start_iso,
        "end": end_iso,
        "limit": 100000
    }
    try:
        url = f"{AW_BASE_URL}/api/0/buckets/{bucket_id}/events"
        r = requests.get(url, params=params, timeout=10)
        if r.status_code == 200:
            events = r.json()
            logger.info(f"Fetched {len(events)} events from {bucket_id}")
            return events
        else:
            logger.warning(f"Bucket {bucket_id} returned status {r.status_code}")
            return []
    except Exception as e:
        logger.error(f"Failed to fetch from {bucket_id}: {e}")
        return []

def fetch_all(target_date=None):
    if not check_aw_running():
        logger.error("ActivityWatch is not running at localhost:5600")
        return None, None, None, None, None

    if target_date is None:
        target_date = determine_report_date()

    start_iso, end_iso = get_day_boundaries(target_date)

    available_buckets = []
    try:
        r = requests.get(f"{AW_BASE_URL}/api/0/buckets", timeout=5)
        available_buckets = list(r.json().keys())
    except Exception as e:
        logger.error(f"Could not list buckets: {e}")
        return None, None, None, None, None

    for bucket in [AW_WINDOW_BUCKET, AW_WEB_BUCKET, AW_AFK_BUCKET, AW_VSCODE_BUCKET]:
        if bucket not in available_buckets:
            logger.warning(f"Bucket not found: {bucket}. Available: {available_buckets}")

    window_events = fetch_events(AW_WINDOW_BUCKET, start_iso, end_iso)
    web_events = fetch_events(AW_WEB_BUCKET, start_iso, end_iso)
    afk_events = fetch_events(AW_AFK_BUCKET, start_iso, end_iso)
    vscode_events = fetch_events(AW_VSCODE_BUCKET, start_iso, end_iso)

    return window_events, web_events, afk_events, vscode_events, target_date
