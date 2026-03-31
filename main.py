import argparse
import logging
import os
import sys
from datetime import datetime, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(os.path.join(LOG_DIR, "report.log")),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("main")

sys.path.insert(0, BASE_DIR)


def main():
    parser = argparse.ArgumentParser(description="AW Reporter")
    parser.add_argument("--weekly", action="store_true", help="Generate and send weekly digest instead of daily report")
    args = parser.parse_args()

    logger.info("=" * 60)
    logger.info(f"AW Reporter starting — {datetime.now().strftime('%Y-%m-%d %H:%M')}")

    from storage import AwReporterDB
    db = AwReporterDB()

    if args.weekly:
        run_weekly(db)
    else:
        run_daily(db)

    db.close()


def run_daily(db):
    from fetch_data import get_unreported_dates, check_aw_running
    from config import DAY_CUTOFF_HOUR

    # Step 1: Check ActivityWatch
    if not check_aw_running():
        logger.error("ActivityWatch is not running. Exiting.")
        sys.exit(1)
    logger.info("ActivityWatch is running")

    # Most recent complete day (respects the 4am cutoff)
    now = datetime.now().astimezone()
    if now.hour < DAY_CUTOFF_HOUR:
        yesterday = (now - timedelta(days=2)).date()
    else:
        yesterday = (now - timedelta(days=1)).date()

    # 1 sequential backfill date (oldest unreported, capped at 1)
    backfill_dates = get_unreported_dates()

    marker_path = os.path.join(LOG_DIR, "last_run_date.txt")

    # Build work list: [('backfill', date), ('current', yesterday)]
    # Always include yesterday unless it's already in the DB or same as backfill date
    work = []
    if backfill_dates:
        work.append(('backfill', backfill_dates[0]))

    if not backfill_dates or yesterday != backfill_dates[0]:
        c = db.conn.cursor()
        c.execute("SELECT 1 FROM daily_metrics WHERE date = ?", (str(yesterday),))
        if c.fetchone():
            logger.info(f"Yesterday ({yesterday}) already in DB — skipping")
        else:
            work.append(('current', yesterday))

    if not work:
        logger.info("Nothing to process — already up to date.")
        logger.info("=" * 60)
        return

    logger.info(f"Processing: {[(k, str(d)) for k, d in work]}")

    for kind, report_date in work:
        logger.info("-" * 40)
        logger.info(f"Processing {report_date} ({kind})...")
        result = _process_single_day(db, report_date)
        if result is not False and kind == 'backfill':
            # True (success) or None (no data) both advance the marker
            with open(marker_path, "w") as f:
                f.write(str(report_date))
            logger.info(f"Marker updated to {report_date}")
        elif result is False:
            logger.warning(f"Failed on {report_date} — will retry next run")
            if kind == 'backfill':
                break  # Real failure: don't process current day

    logger.info("=" * 60)


def _process_single_day(db, report_date):
    """Process a single day's report.
    Returns True on success, None if no data (skip), False on failure (retry).
    """
    from fetch_data import fetch_all
    from analyze import analyze
    from generate_report import generate_report
    from send_email import send_report
    from charts import generate_all_charts
    from config import FITBIT_ENABLED

    try:
        # Fetch data
        logger.info(f"Fetching data from ActivityWatch for {report_date}...")
        window_events, web_events, afk_events, vscode_events, _ = fetch_all(target_date=report_date)
        if window_events is None:
            logger.error(f"Failed to fetch data for {report_date}.")
            return False
        logger.info(f"Got {len(window_events)} window, {len(web_events)} web, {len(afk_events)} AFK, {len(vscode_events)} VSCode events")

        if len(window_events) == 0:
            logger.warning(f"No window events for {report_date}. Skipping.")
            return None  # Not a failure — advance marker, don't retry

        # Fetch Fitbit data (graceful degradation)
        fitbit_data = None
        if FITBIT_ENABLED:
            try:
                from fetch_fitbit import fetch_fitbit_data
                logger.info("Fetching Fitbit health data...")
                fitbit_data = fetch_fitbit_data(report_date)
                if fitbit_data:
                    logger.info("Fitbit data fetched successfully")
                else:
                    logger.warning("Fitbit returned no data")
            except ImportError:
                logger.warning("python-fitbit not installed — skipping Fitbit data")
            except Exception as e:
                logger.warning(f"Fitbit fetch failed (non-fatal): {e}")
        else:
            logger.info("Fitbit not configured — skipping health data")

        # Analyze
        logger.info("Running local analysis...")
        metrics = analyze(window_events, web_events, afk_events, vscode_events,
                          report_date=report_date, fitbit_data=fitbit_data)
        logger.info(f"Analysis done — Screen time: {metrics['total_screen_time_minutes']}min, "
                    f"Switches: {metrics['total_context_switches']}, Score: {metrics['score']}/100")

        # Save metrics to SQLite
        date_str = metrics["data_completeness"]["date"]
        logger.info("Saving metrics to database...")
        db.save_daily_metrics(date_str, metrics)

        # Save Fitbit health data if available
        if fitbit_data:
            try:
                db.save_health_data(date_str, fitbit_data)
                logger.info("Health data saved to database")
            except Exception as e:
                logger.warning(f"Failed to save health data: {e}")

        # Get historical data for charts and streaks
        historical = db.get_last_n_days(7)
        historical_scores = [{"date": d["date"], "score": d["score"]} for d in historical]
        streak_data = db.get_streaks(date_str)
        personal_bests = db.get_personal_bests()

        # Generate charts
        logger.info("Generating charts...")
        charts = generate_all_charts(metrics, historical_scores, fitbit_data=fitbit_data)

        # Generate report via Gemini
        logger.info("Sending to Gemini 3 Flash for report generation...")
        report_streak_data = {
            "streaks": streak_data,
            "personal_bests": personal_bests,
        }
        html_content = generate_report(metrics, streak_data=report_streak_data, fitbit_data=fitbit_data)
        logger.info("Report generated successfully")

        # Save report to database
        db.save_report(date_str, html_content, report_type="daily")

        # Send email with computed score and charts
        logger.info("Sending email via Gmail API...")
        score = send_report(html_content, score=metrics["score"], charts=charts)
        logger.info(f"Done. Report for {report_date} sent. Score: {score}/100")
        return True

    except Exception as e:
        logger.error(f"Error processing {report_date}: {e}", exc_info=True)
        return False


def run_weekly(db):
    from weekly_digest import generate_weekly_digest
    from send_email import send_weekly_report

    logger.info("Generating weekly digest...")

    result = generate_weekly_digest(db)
    if result is None:
        logger.warning("Not enough data for weekly digest. Need at least 1 day of data.")
        sys.exit(0)

    html_content, avg_score, sparkline_html, domain_chart_html = result

    # Save weekly report
    date_str = datetime.now().strftime("%Y-%m-%d")
    db.save_report(date_str, html_content, report_type="weekly")

    # Send email
    logger.info("Sending weekly digest via Gmail API...")
    score = send_weekly_report(html_content, avg_score, sparkline_html, domain_chart_html)
    logger.info(f"Done. Weekly digest sent. Avg score: {score}/100")
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
