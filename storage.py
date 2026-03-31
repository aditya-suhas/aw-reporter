import json
import logging
import os
import sqlite3
from datetime import datetime, timedelta

from config import DB_PATH, DATA_DIR

logger = logging.getLogger(__name__)


class AwReporterDB:
    def __init__(self, db_path=None):
        self.db_path = db_path or DB_PATH
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self._create_tables()

    def _create_tables(self):
        c = self.conn.cursor()

        c.execute("""CREATE TABLE IF NOT EXISTS daily_metrics (
            date TEXT PRIMARY KEY,
            score INTEGER,
            deep_work_quality REAL,
            goal_alignment REAL,
            focus_block_quality REAL,
            distraction_penalty REAL,
            context_switch_penalty REAL,
            screen_time_min REAL,
            deep_work_min REAL,
            entertainment_min REAL,
            switches INTEGER,
            focus_block_count INTEGER,
            longest_block_min REAL,
            vscode_min REAL
        )""")

        c.execute("""CREATE TABLE IF NOT EXISTS daily_domains (
            date TEXT,
            domain_name TEXT,
            minutes REAL,
            percentage REAL,
            PRIMARY KEY (date, domain_name)
        )""")

        c.execute("""CREATE TABLE IF NOT EXISTS focus_blocks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT,
            start_time TEXT,
            end_time TEXT,
            duration_min REAL,
            domain TEXT,
            apps TEXT,
            quality INTEGER
        )""")

        c.execute("""CREATE TABLE IF NOT EXISTS hourly_data (
            date TEXT,
            hour INTEGER,
            productive_min REAL,
            total_min REAL,
            dominant_domain TEXT,
            switches INTEGER,
            PRIMARY KEY (date, hour)
        )""")

        c.execute("""CREATE TABLE IF NOT EXISTS app_transitions (
            date TEXT,
            from_app TEXT,
            to_app TEXT,
            count INTEGER,
            PRIMARY KEY (date, from_app, to_app)
        )""")

        c.execute("""CREATE TABLE IF NOT EXISTS flow_states (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT,
            start_time TEXT,
            end_time TEXT,
            duration_min REAL,
            domain TEXT,
            trigger_app TEXT,
            breaker_app TEXT
        )""")

        c.execute("""CREATE TABLE IF NOT EXISTS daily_reports (
            date TEXT,
            report_type TEXT DEFAULT 'daily',
            html_content TEXT,
            PRIMARY KEY (date, report_type)
        )""")

        c.execute("""CREATE TABLE IF NOT EXISTS daily_health (
            date TEXT PRIMARY KEY,
            sleep_minutes REAL,
            sleep_efficiency REAL,
            deep_sleep_minutes REAL,
            rem_sleep_minutes REAL,
            light_sleep_minutes REAL,
            steps INTEGER,
            calories INTEGER,
            active_minutes INTEGER,
            sedentary_minutes INTEGER,
            resting_hr INTEGER,
            avg_hr INTEGER,
            max_hr INTEGER,
            distance_km REAL,
            hrv_daily_rmssd REAL,
            hrv_deep_rmssd REAL,
            spo2_avg REAL,
            breathing_rate REAL,
            skin_temp_variation REAL,
            raw_json TEXT
        )""")

        c.execute("""CREATE TABLE IF NOT EXISTS streaks (
            date TEXT,
            streak_type TEXT,
            current_streak INTEGER,
            best_streak INTEGER,
            PRIMARY KEY (date, streak_type)
        )""")

        self.conn.commit()

    def save_daily_metrics(self, date_str, metrics):
        c = self.conn.cursor()
        sub = metrics.get("sub_scores", {})
        focus_blocks = metrics.get("focus_blocks", [])
        longest = max((b["duration_minutes"] for b in focus_blocks), default=0)

        c.execute("""INSERT OR REPLACE INTO daily_metrics VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
            date_str,
            metrics.get("score", 0),
            sub.get("deep_work_quality", 0),
            sub.get("goal_alignment", 0),
            sub.get("focus_block_quality", 0),
            sub.get("distraction_penalty", 0),
            sub.get("context_switch_penalty", 0),
            metrics.get("total_screen_time_minutes", 0),
            metrics.get("deep_work_minutes", 0),
            metrics.get("entertainment_minutes", 0),
            metrics.get("total_context_switches", 0),
            len(focus_blocks),
            longest,
            metrics.get("vscode_total_minutes", 0),
        ))

        # Save domain data
        for domain, minutes in metrics.get("domain_minutes", {}).items():
            pct = metrics.get("domain_percentages", {}).get(domain, 0)
            c.execute("INSERT OR REPLACE INTO daily_domains VALUES (?,?,?,?)",
                      (date_str, domain, minutes, pct))

        # Save focus blocks
        c.execute("DELETE FROM focus_blocks WHERE date = ?", (date_str,))
        for b in focus_blocks:
            c.execute("INSERT INTO focus_blocks (date, start_time, end_time, duration_min, domain, apps, quality) VALUES (?,?,?,?,?,?,?)",
                      (date_str, b["start"], b["end"], b["duration_minutes"],
                       b["domain"], json.dumps(b["apps"]), b["quality"]))

        # Save hourly data
        for hour, hd in metrics.get("hourly_data", {}).items():
            c.execute("INSERT OR REPLACE INTO hourly_data VALUES (?,?,?,?,?,?)",
                      (date_str, int(hour), hd["productive_min"], hd["total_min"],
                       hd["dominant_domain"], hd["switches"]))

        # Save transitions
        c.execute("DELETE FROM app_transitions WHERE date = ?", (date_str,))
        for t in metrics.get("top_transitions", []):
            c.execute("INSERT OR REPLACE INTO app_transitions VALUES (?,?,?,?)",
                      (date_str, t["from"], t["to"], t["count"]))

        # Save flow states
        c.execute("DELETE FROM flow_states WHERE date = ?", (date_str,))
        for f in metrics.get("flow_states", []):
            c.execute("INSERT INTO flow_states (date, start_time, end_time, duration_min, domain, trigger_app, breaker_app) VALUES (?,?,?,?,?,?,?)",
                      (date_str, f["start"], f["end"], f["duration_minutes"],
                       f["domain"], f["trigger_app"], f["breaker_app"]))

        # Update streaks
        self._update_streaks(date_str, metrics)

        self.conn.commit()
        logger.info(f"Saved metrics for {date_str} to database")

    def _update_streaks(self, date_str, metrics):
        c = self.conn.cursor()
        score = metrics.get("score", 0)

        streak_types = {
            "above_50": score >= 50,
            "above_70": score >= 70,
            "deep_work_30m": metrics.get("deep_work_minutes", 0) >= 30,
            "low_entertainment": metrics.get("entertainment_minutes", 0) < 60,
        }

        for streak_type, qualifies in streak_types.items():
            # Get previous day's streak
            prev_date = (datetime.strptime(date_str, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
            c.execute("SELECT current_streak, best_streak FROM streaks WHERE date = ? AND streak_type = ?",
                      (prev_date, streak_type))
            row = c.fetchone()
            prev_current = row["current_streak"] if row else 0
            prev_best = row["best_streak"] if row else 0

            if qualifies:
                current = prev_current + 1
            else:
                current = 0

            best = max(prev_best, current)
            c.execute("INSERT OR REPLACE INTO streaks VALUES (?,?,?,?)",
                      (date_str, streak_type, current, best))

    def save_report(self, date_str, html_content, report_type="daily"):
        c = self.conn.cursor()
        c.execute("INSERT OR REPLACE INTO daily_reports VALUES (?,?,?)",
                  (date_str, report_type, html_content))
        self.conn.commit()

    def get_last_n_days(self, n=7, before_date=None):
        c = self.conn.cursor()
        if before_date is None:
            before_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.strptime(before_date, "%Y-%m-%d") - timedelta(days=n)).strftime("%Y-%m-%d")
        c.execute("SELECT * FROM daily_metrics WHERE date > ? AND date <= ? ORDER BY date",
                  (start_date, before_date))
        return [dict(row) for row in c.fetchall()]

    def get_streaks(self, date_str=None):
        c = self.conn.cursor()
        if date_str is None:
            date_str = datetime.now().strftime("%Y-%m-%d")
        c.execute("SELECT * FROM streaks WHERE date = ?", (date_str,))
        return {row["streak_type"]: {"current": row["current_streak"], "best": row["best_streak"]}
                for row in c.fetchall()}

    def get_personal_bests(self):
        c = self.conn.cursor()
        bests = {}
        c.execute("SELECT MAX(score) as val, date FROM daily_metrics")
        row = c.fetchone()
        if row and row["val"] is not None:
            bests["highest_score"] = {"value": row["val"], "date": row["date"]}

        c.execute("SELECT MAX(deep_work_min) as val, date FROM daily_metrics")
        row = c.fetchone()
        if row and row["val"] is not None:
            bests["most_deep_work"] = {"value": row["val"], "date": row["date"]}

        c.execute("SELECT MIN(entertainment_min) as val, date FROM daily_metrics WHERE entertainment_min > 0")
        row = c.fetchone()
        if row and row["val"] is not None:
            bests["least_entertainment"] = {"value": row["val"], "date": row["date"]}

        c.execute("SELECT MAX(longest_block_min) as val, date FROM daily_metrics")
        row = c.fetchone()
        if row and row["val"] is not None:
            bests["longest_focus_block"] = {"value": row["val"], "date": row["date"]}

        c.execute("SELECT MAX(best_streak) as val, streak_type FROM streaks GROUP BY streak_type")
        for row in c.fetchall():
            bests[f"best_streak_{row['streak_type']}"] = row["val"]

        return bests

    def get_weekly_summary(self, week_end_date=None):
        if week_end_date is None:
            week_end_date = datetime.now().strftime("%Y-%m-%d")

        days = self.get_last_n_days(7, before_date=week_end_date)
        if not days:
            return None

        # Previous week for comparison
        prev_end = (datetime.strptime(week_end_date, "%Y-%m-%d") - timedelta(days=7)).strftime("%Y-%m-%d")
        prev_days = self.get_last_n_days(7, before_date=prev_end)

        scores = [d["score"] for d in days]
        avg_score = round(sum(scores) / len(scores), 1) if scores else 0
        prev_scores = [d["score"] for d in prev_days]
        prev_avg = round(sum(prev_scores) / len(prev_scores), 1) if prev_scores else None

        best_day = max(days, key=lambda d: d["score"]) if days else None
        worst_day = min(days, key=lambda d: d["score"]) if days else None

        total_screen = round(sum(d["screen_time_min"] for d in days), 1)
        total_deep_work = round(sum(d["deep_work_min"] for d in days), 1)
        total_entertainment = round(sum(d["entertainment_min"] for d in days), 1)

        # Domain totals for the week
        c = self.conn.cursor()
        start_date = (datetime.strptime(week_end_date, "%Y-%m-%d") - timedelta(days=7)).strftime("%Y-%m-%d")
        c.execute("""SELECT domain_name, SUM(minutes) as total_min
                     FROM daily_domains WHERE date > ? AND date <= ?
                     GROUP BY domain_name ORDER BY total_min DESC""",
                  (start_date, week_end_date))
        domain_totals = {row["domain_name"]: round(row["total_min"], 1) for row in c.fetchall()}

        return {
            "days": days,
            "scores": scores,
            "avg_score": avg_score,
            "prev_avg_score": prev_avg,
            "score_trend": "up" if prev_avg and avg_score > prev_avg else "down" if prev_avg and avg_score < prev_avg else "stable",
            "best_day": best_day,
            "worst_day": worst_day,
            "total_screen_min": total_screen,
            "total_deep_work_min": total_deep_work,
            "total_entertainment_min": total_entertainment,
            "domain_totals": domain_totals,
            "days_tracked": len(days),
        }

    def get_all_metrics(self):
        c = self.conn.cursor()
        c.execute("SELECT * FROM daily_metrics ORDER BY date")
        return [dict(row) for row in c.fetchall()]

    def get_domain_data(self, start_date=None, end_date=None):
        c = self.conn.cursor()
        if start_date and end_date:
            c.execute("SELECT * FROM daily_domains WHERE date >= ? AND date <= ? ORDER BY date",
                      (start_date, end_date))
        else:
            c.execute("SELECT * FROM daily_domains ORDER BY date")
        return [dict(row) for row in c.fetchall()]

    def get_focus_blocks(self, date_str=None):
        c = self.conn.cursor()
        if date_str:
            c.execute("SELECT * FROM focus_blocks WHERE date = ? ORDER BY duration_min DESC", (date_str,))
        else:
            c.execute("SELECT * FROM focus_blocks ORDER BY date, duration_min DESC")
        return [dict(row) for row in c.fetchall()]

    def get_flow_states(self, date_str=None):
        c = self.conn.cursor()
        if date_str:
            c.execute("SELECT * FROM flow_states WHERE date = ? ORDER BY duration_min DESC", (date_str,))
        else:
            c.execute("SELECT * FROM flow_states ORDER BY date, duration_min DESC")
        return [dict(row) for row in c.fetchall()]

    def get_report(self, date_str, report_type="daily"):
        c = self.conn.cursor()
        c.execute("SELECT html_content FROM daily_reports WHERE date = ? AND report_type = ?",
                  (date_str, report_type))
        row = c.fetchone()
        return row["html_content"] if row else None

    def get_streak_history(self, streak_type):
        c = self.conn.cursor()
        c.execute("SELECT date, current_streak, best_streak FROM streaks WHERE streak_type = ? ORDER BY date",
                  (streak_type,))
        return [dict(row) for row in c.fetchall()]

    def save_health_data(self, date_str, health_data):
        c = self.conn.cursor()
        c.execute("""INSERT OR REPLACE INTO daily_health VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
            date_str,
            health_data.get("sleep_minutes", 0),
            health_data.get("sleep_efficiency", 0),
            health_data.get("deep_sleep_minutes", 0),
            health_data.get("rem_sleep_minutes", 0),
            health_data.get("light_sleep_minutes", 0),
            health_data.get("steps", 0),
            health_data.get("calories", 0),
            health_data.get("active_minutes", 0),
            health_data.get("sedentary_minutes", 0),
            health_data.get("resting_hr", 0),
            health_data.get("avg_hr", 0),
            health_data.get("max_hr", 0),
            health_data.get("distance_km", 0),
            health_data.get("hrv_daily_rmssd", 0),
            health_data.get("hrv_deep_rmssd", 0),
            health_data.get("spo2_avg", 0),
            health_data.get("breathing_rate", 0),
            health_data.get("skin_temp_variation", 0),
            json.dumps(health_data),
        ))
        self.conn.commit()
        logger.info(f"Saved health data for {date_str}")

    def get_health_data(self, date_str=None, last_n_days=None):
        c = self.conn.cursor()
        if date_str:
            c.execute("SELECT * FROM daily_health WHERE date = ?", (date_str,))
            row = c.fetchone()
            return dict(row) if row else None
        elif last_n_days:
            start = (datetime.now() - timedelta(days=last_n_days)).strftime("%Y-%m-%d")
            c.execute("SELECT * FROM daily_health WHERE date > ? ORDER BY date", (start,))
            return [dict(row) for row in c.fetchall()]
        else:
            c.execute("SELECT * FROM daily_health ORDER BY date")
            return [dict(row) for row in c.fetchall()]

    def close(self):
        self.conn.close()
