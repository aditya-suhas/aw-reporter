import json
import logging
from datetime import datetime, timedelta

from google import genai
from google.genai import types
from config import GEMINI_API_KEY

logger = logging.getLogger(__name__)
client = genai.Client(api_key=GEMINI_API_KEY)

WEEKLY_SYSTEM_PROMPT = """You are a brutally honest personal productivity analyst writing a weekly digest.
You summarize 7 days of productivity data into actionable insights.

Rules:
- Be direct, specific, and reference actual numbers from the data.
- Never fabricate numbers.
- Output ONLY clean HTML. No markdown, no backticks, no preamble.
- Use <h2> for section headers, <p> for paragraphs, <ul><li> for lists.
- Use <span class="good"> for wins/positives and <span class="bad"> for negatives.
- Use <span class="neutral"> for observations.
- Every section must be substantive — no filler.
- Do not wrap output in <html> or <body> tags."""


def compute_weekly_stats(daily_metrics):
    """Compute summary statistics from a list of daily metric dicts."""
    if not daily_metrics:
        return None

    scores = [d["score"] for d in daily_metrics]
    avg_score = round(sum(scores) / len(scores), 1)
    best_day = max(daily_metrics, key=lambda d: d["score"])
    worst_day = min(daily_metrics, key=lambda d: d["score"])

    total_screen = round(sum(d["screen_time_min"] for d in daily_metrics), 1)
    total_deep_work = round(sum(d["deep_work_min"] for d in daily_metrics), 1)
    total_entertainment = round(sum(d["entertainment_min"] for d in daily_metrics), 1)
    avg_switches = round(sum(d["switches"] for d in daily_metrics) / len(daily_metrics), 1)

    trend = "improving" if len(scores) >= 3 and scores[-1] > scores[0] else \
            "declining" if len(scores) >= 3 and scores[-1] < scores[0] else "stable"

    return {
        "days_tracked": len(daily_metrics),
        "avg_score": avg_score,
        "scores": scores,
        "best_day": {"date": best_day["date"], "score": best_day["score"]},
        "worst_day": {"date": worst_day["date"], "score": worst_day["score"]},
        "total_screen_min": total_screen,
        "total_deep_work_min": total_deep_work,
        "total_entertainment_min": total_entertainment,
        "avg_switches": avg_switches,
        "trend": trend,
    }


def generate_weekly_digest(db, week_end_date=None):
    """Generate a weekly digest from SQLite data.

    Returns (html_content, avg_score, sparkline_data, domain_data) or None.
    """
    from charts import score_sparkline, domain_donut

    if week_end_date is None:
        week_end_date = datetime.now().strftime("%Y-%m-%d")

    summary = db.get_weekly_summary(week_end_date)
    if not summary or not summary["days"]:
        logger.warning("No data available for weekly digest")
        return None

    stats = compute_weekly_stats(summary["days"])
    if not stats:
        return None

    # Build sparkline data
    sparkline_data = [{"date": d["date"], "score": d["score"]} for d in summary["days"]]
    sparkline_html = score_sparkline(sparkline_data)

    # Build domain chart from weekly totals
    domain_totals = summary.get("domain_totals", {})
    total_domain_min = sum(domain_totals.values()) if domain_totals else 1
    domain_pcts = {d: round(m / total_domain_min * 100, 1) for d, m in domain_totals.items()}
    domain_chart_html = domain_donut(domain_pcts)

    # Streaks
    streaks = db.get_streaks(week_end_date)
    personal_bests = db.get_personal_bests()

    # Previous week comparison
    prev_avg = summary.get("prev_avg_score")
    comparison = ""
    if prev_avg:
        diff = round(stats["avg_score"] - prev_avg, 1)
        direction = "up" if diff > 0 else "down" if diff < 0 else "unchanged"
        comparison = f"Week-over-week: {direction} {abs(diff)} points (prev: {prev_avg})"

    data_block = f"""WEEKLY SUMMARY ({stats['days_tracked']} days tracked, ending {week_end_date}):
Average Score: {stats['avg_score']}/100
Daily Scores: {json.dumps(stats['scores'])}
Best Day: {stats['best_day']['date']} (score: {stats['best_day']['score']})
Worst Day: {stats['worst_day']['date']} (score: {stats['worst_day']['score']})
Trend: {stats['trend']}
{comparison}

Total Screen Time: {stats['total_screen_min']} min ({round(stats['total_screen_min']/60, 1)} hours)
Total Deep Work: {stats['total_deep_work_min']} min ({round(stats['total_deep_work_min']/60, 1)} hours)
Total Entertainment: {stats['total_entertainment_min']} min ({round(stats['total_entertainment_min']/60, 1)} hours)
Avg Context Switches/Day: {stats['avg_switches']}

DOMAIN TOTALS (week):
{json.dumps(domain_totals, indent=2)}

STREAKS:
{json.dumps(streaks, indent=2)}

PERSONAL BESTS:
{json.dumps(personal_bests, indent=2)}

DAILY BREAKDOWN:
{json.dumps([{k: v for k, v in d.items()} for d in summary['days']], indent=2)}"""

    sections_prompt = """Produce 5 sections for the weekly digest. Each section must be an <h2> followed by at least 150 words of substantive content.

1. Week at a Glance — Average score, best/worst days, total screen time, overall verdict. Score trend direction and what it means.

2. Domain Shifts — How time allocation changed across the week. Which domains got more/less attention? Any concerning trends?

3. Patterns & Rhythms — Which days of the week were most productive? Any daily patterns visible? What triggers good vs bad days?

4. Wins & Improvements — Best achievements of the week. Longest streaks, personal bests, most productive sessions. Be specific.

5. Next Week's Focus — 5 specific, actionable goals for next week based on this week's data. Each tied to a specific observation.

Output only HTML. Start with the first <h2>."""

    logger.info("Calling Gemini for weekly digest...")
    response = client.models.generate_content(
        model="gemini-3-flash-preview",
        contents=WEEKLY_SYSTEM_PROMPT + "\n\n" + data_block + "\n\n" + sections_prompt,
        config=types.GenerateContentConfig(
            temperature=0.3,
            max_output_tokens=65536,
            thinking_config=types.ThinkingConfig(thinking_level="minimal")
        )
    )
    html = response.text.replace("```html", "").replace("```", "").strip()
    logger.info(f"Weekly digest generated: {len(html)} chars")

    return html, stats["avg_score"], sparkline_html, domain_chart_html
