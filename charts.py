"""Gmail-safe HTML charts using inline-styled <table> elements.

All charts use HTML tables with inline styles — no SVG, JS, or CSS-grid.
This ensures they render correctly in Gmail's web and mobile clients.
"""
import logging

logger = logging.getLogger(__name__)

# Domain color map
DOMAIN_COLORS = {
    "Programming & AI Development": "#4361ee",
    "JEE Preparation": "#f72585",
    "School Academics": "#7209b7",
    "Creative Output": "#3a0ca3",
    "Intellectual Exploration": "#4cc9f0",
    "Systems & Meta-Improvement": "#06d6a0",
    "Maintenance & Admin": "#ffd166",
    "Recreation": "#ef476f",
    "Miscellaneous": "#adb5bd",
}


def _score_color(score):
    if score >= 70:
        return "#2ecc71"
    elif score >= 50:
        return "#f39c12"
    return "#e74c3c"


def score_sparkline(scores):
    """7-column table, each cell is a vertical colored bar with score number below.

    Args:
        scores: list of dicts with 'date' and 'score' keys (up to 7 days)
    """
    if not scores:
        return ""

    max_score = max(s["score"] for s in scores) if scores else 100
    max_score = max(max_score, 1)

    cells = ""
    labels = ""
    for s in scores[-7:]:
        score = s["score"]
        height = max(4, int((score / 100) * 60))
        color = _score_color(score)
        day_label = s.get("date", "")[-5:]  # MM-DD

        cells += (
            f'<td style="vertical-align:bottom;text-align:center;padding:0 4px;">'
            f'<div style="width:28px;height:{height}px;background:{color};border-radius:3px 3px 0 0;margin:0 auto;"></div>'
            f'<div style="font-size:14px;font-weight:700;color:{color};margin-top:2px;">{score}</div>'
            f'</td>'
        )
        labels += f'<td style="text-align:center;font-size:10px;color:#999;padding:0 4px;">{day_label}</td>'

    return f'''<table style="border-collapse:collapse;margin:12px auto;" cellpadding="0" cellspacing="0">
<tr>{cells}</tr>
<tr>{labels}</tr>
</table>'''


def domain_donut(domain_data):
    """Horizontal stacked bar showing domain proportions with legend.

    Args:
        domain_data: dict of {domain_name: percentage}
    """
    if not domain_data:
        return ""

    # Filter to domains with at least 1%
    filtered = {d: p for d, p in domain_data.items() if p >= 1}
    if not filtered:
        return ""

    # Build stacked bar cells
    bar_cells = ""
    for domain, pct in sorted(filtered.items(), key=lambda x: -x[1]):
        color = DOMAIN_COLORS.get(domain, "#adb5bd")
        bar_cells += (
            f'<td style="width:{pct}%;background:{color};height:24px;'
            f'border:none;padding:0;"></td>'
        )

    # Build legend
    legend_items = ""
    for domain, pct in sorted(filtered.items(), key=lambda x: -x[1]):
        color = DOMAIN_COLORS.get(domain, "#adb5bd")
        short_name = domain.split("&")[0].strip() if "&" in domain else domain
        legend_items += (
            f'<span style="display:inline-block;margin:2px 8px 2px 0;">'
            f'<span style="display:inline-block;width:10px;height:10px;background:{color};'
            f'border-radius:2px;vertical-align:middle;margin-right:3px;"></span>'
            f'<span style="font-size:11px;color:#666;vertical-align:middle;">{short_name} {pct}%</span>'
            f'</span>'
        )

    return f'''<table style="width:100%;border-collapse:collapse;margin:12px 0;border-radius:6px;overflow:hidden;" cellpadding="0" cellspacing="0">
<tr>{bar_cells}</tr>
</table>
<div style="margin:4px 0 12px;line-height:1.8;">{legend_items}</div>'''


def hourly_heatmap(hourly_data):
    """4x6 table heatmap (rows: 00-05, 06-11, 12-17, 18-23).

    Each cell background-color intensity maps to productivity percentage.
    """
    if not hourly_data:
        return ""

    def cell_color(pct, total_min):
        if total_min < 1:
            return "#f8f8f8", "#ccc"  # bg, text
        if pct >= 70:
            return "#d4edda", "#155724"
        elif pct >= 40:
            return "#fff3cd", "#856404"
        elif pct > 0:
            return "#f8d7da", "#721c24"
        return "#f8f8f8", "#ccc"

    rows = ""
    for row_start in range(0, 24, 6):
        cells = ""
        for h in range(row_start, row_start + 6):
            hd = hourly_data.get(h, hourly_data.get(str(h), {}))
            total = hd.get("total_min", 0)
            pct = hd.get("productivity_pct", 0)
            bg, txt = cell_color(pct, total)
            label = f"{h:02d}"
            detail = f"{round(total)}m" if total >= 1 else ""

            cells += (
                f'<td style="width:16.6%;text-align:center;padding:8px 4px;'
                f'background:{bg};border:2px solid white;border-radius:4px;">'
                f'<div style="font-size:11px;font-weight:700;color:{txt};">{label}:00</div>'
                f'<div style="font-size:10px;color:{txt};opacity:0.8;">{detail}</div>'
                f'<div style="font-size:10px;color:{txt};opacity:0.7;">{round(pct)}%</div>'
                f'</td>'
            )
        rows += f"<tr>{cells}</tr>"

    return f'''<table style="width:100%;border-collapse:separate;border-spacing:0;margin:12px 0;" cellpadding="0" cellspacing="0">
{rows}
</table>
<div style="margin:4px 0;font-size:10px;color:#999;">
<span style="display:inline-block;width:12px;height:12px;background:#d4edda;border-radius:2px;vertical-align:middle;margin-right:2px;"></span> Productive (70%+)
<span style="display:inline-block;width:12px;height:12px;background:#fff3cd;border-radius:2px;vertical-align:middle;margin:0 2px 0 8px;"></span> Mixed (40-70%)
<span style="display:inline-block;width:12px;height:12px;background:#f8d7da;border-radius:2px;vertical-align:middle;margin:0 2px 0 8px;"></span> Distracted (&lt;40%)
</div>'''


def focus_timeline(focus_blocks):
    """Single-row table representing 6am-midnight. Colored cells for focus blocks.

    Spacer cells for gaps between blocks.
    """
    if not focus_blocks:
        return ""

    START_HOUR = 6
    END_HOUR = 24
    TOTAL_MINUTES = (END_HOUR - START_HOUR) * 60  # 1080 minutes

    def time_to_min(time_str):
        """Convert HH:MM to minutes since START_HOUR."""
        try:
            parts = time_str.split(":")
            h, m = int(parts[0]), int(parts[1])
            return (h - START_HOUR) * 60 + m
        except Exception as e:
            logger.debug(f"time_to_min failed for {time_str!r}: {e}")
            return 0

    # Build segments: list of (start_min, duration_min, domain, is_block)
    segments = []
    for b in focus_blocks:
        start_min = time_to_min(b["start"])
        dur = b["duration_minutes"]
        if start_min < 0:
            dur += start_min
            start_min = 0
        if start_min + dur > TOTAL_MINUTES:
            dur = TOTAL_MINUTES - start_min
        if dur > 0:
            segments.append((start_min, dur, b.get("domain", "Miscellaneous"), True))

    segments.sort(key=lambda x: x[0])

    # Fill gaps
    filled = []
    pos = 0
    for start, dur, domain, is_block in segments:
        if start > pos:
            filled.append((pos, start - pos, "", False))
        filled.append((start, dur, domain, is_block))
        pos = start + dur
    if pos < TOTAL_MINUTES:
        filled.append((pos, TOTAL_MINUTES - pos, "", False))

    if not filled:
        return ""

    cells = ""
    for start, dur, domain, is_block in filled:
        pct = round(dur / TOTAL_MINUTES * 100, 1)
        if pct < 0.5:
            continue
        if is_block:
            color = DOMAIN_COLORS.get(domain, "#adb5bd")
            label = f"{round(dur)}m"
            cells += (
                f'<td style="width:{pct}%;background:{color};height:20px;'
                f'text-align:center;font-size:9px;color:white;font-weight:600;'
                f'border-radius:2px;padding:0 1px;white-space:nowrap;overflow:hidden;">{label}</td>'
            )
        else:
            cells += f'<td style="width:{pct}%;background:#f0f0f0;height:20px;padding:0;"></td>'

    # Hour markers
    hour_cells = ""
    for h in range(START_HOUR, END_HOUR + 1, 2):
        pct = round(2 / (END_HOUR - START_HOUR) * 100, 1)
        hour_cells += f'<td style="width:{pct}%;text-align:left;font-size:9px;color:#999;padding:0;">{h:02d}</td>'

    return f'''<table style="width:100%;border-collapse:collapse;margin:12px 0;border-radius:6px;overflow:hidden;" cellpadding="0" cellspacing="1">
<tr>{cells}</tr>
</table>
<table style="width:100%;border-collapse:collapse;margin:0;" cellpadding="0" cellspacing="0">
<tr>{hour_cells}</tr>
</table>'''


def hr_productivity_overlay(hourly_hr, hourly_productivity):
    """Dual-row bar chart: HR and productivity % per hour side by side.

    Args:
        hourly_hr: dict of {hour_int: avg_bpm}
        hourly_productivity: dict of hourly_data from analyze (hour -> {productivity_pct, ...})

    Returns HTML string, or empty string if no data.
    """
    if not hourly_hr:
        return ""

    # Find ranges for scaling
    hr_values = [v for v in hourly_hr.values() if v > 0]
    if not hr_values:
        return ""
    max_hr = max(hr_values)
    min_hr = min(hr_values)
    hr_range = max(max_hr - min_hr, 1)

    rows = ""
    for h in range(24):
        hr = hourly_hr.get(h, 0)
        hd = hourly_productivity.get(h, hourly_productivity.get(str(h), {}))
        prod_pct = hd.get("productivity_pct", 0)
        total_min = hd.get("total_min", 0)

        if hr == 0 and total_min < 1:
            continue

        # HR bar (scaled relative to min-max range)
        hr_width = round((hr - min_hr + 10) / (hr_range + 10) * 120) if hr > 0 else 0
        hr_color = "#e74c3c" if hr > (min_hr + hr_range * 0.7) else "#f39c12" if hr > (min_hr + hr_range * 0.3) else "#2ecc71"

        # Productivity bar
        prod_width = round(prod_pct * 1.2)
        prod_color = "#4361ee"

        hr_label = f"{hr} bpm" if hr > 0 else ""
        prod_label = f"{round(prod_pct)}%" if total_min >= 1 else ""

        rows += f'''<tr>
<td style="width:40px;text-align:right;font-size:11px;color:#666;padding:1px 6px;font-weight:600;">{h:02d}:00</td>
<td style="padding:1px 4px;"><div style="display:inline-block;width:{hr_width}px;height:10px;background:{hr_color};border-radius:2px;vertical-align:middle;"></div> <span style="font-size:10px;color:#999;">{hr_label}</span></td>
<td style="padding:1px 4px;"><div style="display:inline-block;width:{prod_width}px;height:10px;background:{prod_color};border-radius:2px;vertical-align:middle;"></div> <span style="font-size:10px;color:#999;">{prod_label}</span></td>
</tr>'''

    if not rows:
        return ""

    return f'''<table style="border-collapse:collapse;margin:12px 0;width:100%;" cellpadding="0" cellspacing="0">
<tr>
<th style="width:40px;"></th>
<th style="text-align:left;font-size:10px;color:#e74c3c;font-weight:600;padding:2px 4px;">Heart Rate</th>
<th style="text-align:left;font-size:10px;color:#4361ee;font-weight:600;padding:2px 4px;">Productivity</th>
</tr>
{rows}
</table>'''


def generate_all_charts(metrics, historical_scores=None, fitbit_data=None):
    """Generate all chart HTML strings for insertion into the email.

    Returns dict of chart name -> HTML string.
    """
    charts = {}

    # Score sparkline (needs historical data)
    if historical_scores:
        charts["sparkline"] = score_sparkline(historical_scores)
    else:
        # Just show today's score
        score = metrics.get("score", 0)
        date = metrics.get("data_completeness", {}).get("date", "")
        charts["sparkline"] = score_sparkline([{"date": date, "score": score}])

    # Domain donut
    charts["domain_chart"] = domain_donut(metrics.get("domain_percentages", {}))

    # Hourly heatmap
    charts["heatmap"] = hourly_heatmap(metrics.get("hourly_data", {}))

    # Focus timeline
    charts["timeline"] = focus_timeline(metrics.get("focus_blocks", []))

    # HR overlay (only if Fitbit data with hourly HR exists)
    if fitbit_data and fitbit_data.get("hourly_hr"):
        charts["hr_overlay"] = hr_productivity_overlay(
            fitbit_data["hourly_hr"],
            metrics.get("hourly_data", {})
        )
    else:
        charts["hr_overlay"] = ""

    return charts
