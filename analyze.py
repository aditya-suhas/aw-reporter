import logging
from datetime import datetime, timezone, timedelta
from collections import defaultdict
from config import GOAL_DOMAINS, FOCUS_BLOCK_MIN_MINUTES, AFK_THRESHOLD_MINUTES

logger = logging.getLogger(__name__)

JUNK_APPS = {"loginwindow", "screensaver", "ScreenSaverEngine", "LockScreen"}

# Build a flat lookup: keyword -> domain name (lowercase keywords)
_DOMAIN_LOOKUP = []
for domain in GOAL_DOMAINS:
    for kw in domain["keywords"]:
        _DOMAIN_LOOKUP.append((kw.lower(), domain["name"]))
# Sort by keyword length descending so longer/more-specific keywords match first
_DOMAIN_LOOKUP.sort(key=lambda x: -len(x[0]))

PRODUCTIVE_DOMAINS = {
    "Programming & AI Development",
    "JEE Preparation",
    "School Academics",
    "Creative Output",
    "Intellectual Exploration",
    "Systems & Meta-Improvement",
}

ENTERTAINMENT_DOMAIN = "Recreation"


def get_dur(event):
    return event.get("duration", 0)


def extract_domain(url):
    try:
        from urllib.parse import urlparse
        return urlparse(url).netloc.replace("www.", "")
    except Exception as e:
        logger.debug(f"extract_domain failed for {url!r}: {e}")
        return url


def local_time(ts_str):
    try:
        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        return ts.astimezone().strftime("%H:%M")
    except Exception as e:
        logger.debug(f"local_time failed for {ts_str!r}: {e}")
        return "?"


def parse_ts(ts_str):
    """Parse a timestamp string into a datetime object (timezone-aware)."""
    try:
        return datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    except Exception as e:
        logger.debug(f"parse_ts failed for {ts_str!r}: {e}")
        return None


# ─── Phase 1: Domain Classification ──────────────────────────────────────────

def classify_activity(app, title, url=""):
    """Map an event to one of the 9 goal domains using keyword matching.
    Checks app name, window title, and URL against GOAL_DOMAINS keywords.
    Returns the domain name string.
    """
    searchable = f"{app} {title} {url}".lower()

    for keyword, domain_name in _DOMAIN_LOOKUP:
        if keyword in searchable:
            return domain_name

    return "Miscellaneous"


# ─── Phase 1: Focus Block Detection ─────────────────────────────────────────

def detect_focus_blocks(window_events, afk_events):
    """Identify contiguous 20+ min blocks in the same domain.

    Brief interruptions (<2 min) and short AFK (<5 min) don't break blocks.
    Each block gets a quality rating 1-10.
    Returns list of block dicts.
    """
    if not window_events:
        return []

    sorted_events = sorted(window_events, key=lambda e: e.get("timestamp", ""))

    # Build a set of AFK intervals for quick lookup
    afk_intervals = []
    for e in (afk_events or []):
        if e.get("data", {}).get("status") == "afk":
            start = parse_ts(e.get("timestamp", ""))
            if start:
                dur = get_dur(e)
                end = start + timedelta(seconds=dur)
                afk_intervals.append((start, end, dur))

    def is_short_afk_at(ts, threshold_sec=300):
        """Check if timestamp falls within a short AFK period (<5 min)."""
        for afk_start, afk_end, afk_dur in afk_intervals:
            if afk_start <= ts <= afk_end and afk_dur < threshold_sec:
                return True
        return False

    blocks = []
    current_domain = None
    block_start = None
    block_events = []
    block_apps = set()
    interruption_seconds = 0

    for event in sorted_events:
        app = event.get("data", {}).get("app", "Unknown")
        title = event.get("data", {}).get("title", "")
        dur = get_dur(event)
        ts = parse_ts(event.get("timestamp", ""))
        if not ts:
            continue

        domain = classify_activity(app, title)

        if current_domain is None:
            current_domain = domain
            block_start = ts
            block_events = [event]
            block_apps = {app}
            interruption_seconds = 0
            continue

        if domain == current_domain:
            block_events.append(event)
            block_apps.add(app)
        elif dur < 120:  # <2 min interruption doesn't break block
            interruption_seconds += dur
            block_events.append(event)
        else:
            # Finalize current block
            if block_events:
                total_dur = sum(get_dur(e) for e in block_events) - interruption_seconds
                if total_dur >= FOCUS_BLOCK_MIN_MINUTES * 60:
                    quality = _rate_block_quality(
                        total_dur, interruption_seconds, len(block_apps), current_domain
                    )
                    last_ts = parse_ts(block_events[-1].get("timestamp", ""))
                    last_dur = get_dur(block_events[-1])
                    block_end = last_ts + timedelta(seconds=last_dur) if last_ts else block_start
                    blocks.append({
                        "start": block_start.astimezone().strftime("%H:%M"),
                        "end": block_end.astimezone().strftime("%H:%M"),
                        "duration_minutes": round(total_dur / 60, 1),
                        "domain": current_domain,
                        "apps": list(block_apps),
                        "quality": quality,
                        "interruption_minutes": round(interruption_seconds / 60, 1),
                    })

            # Start new block
            current_domain = domain
            block_start = ts
            block_events = [event]
            block_apps = {app}
            interruption_seconds = 0

    # Finalize last block
    if block_events:
        total_dur = sum(get_dur(e) for e in block_events) - interruption_seconds
        if total_dur >= FOCUS_BLOCK_MIN_MINUTES * 60:
            quality = _rate_block_quality(
                total_dur, interruption_seconds, len(block_apps), current_domain
            )
            last_ts = parse_ts(block_events[-1].get("timestamp", ""))
            last_dur = get_dur(block_events[-1])
            block_end = last_ts + timedelta(seconds=last_dur) if last_ts else block_start
            blocks.append({
                "start": block_start.astimezone().strftime("%H:%M"),
                "end": block_end.astimezone().strftime("%H:%M"),
                "duration_minutes": round(total_dur / 60, 1),
                "domain": current_domain,
                "apps": list(block_apps),
                "quality": quality,
                "interruption_minutes": round(interruption_seconds / 60, 1),
            })

    return sorted(blocks, key=lambda b: b["duration_minutes"], reverse=True)


def _rate_block_quality(total_seconds, interruption_seconds, app_count, domain):
    """Rate a focus block 1-10 based on duration, interruptions, app diversity, and domain."""
    score = 5.0

    # Duration bonus: longer blocks are better
    minutes = total_seconds / 60
    if minutes >= 90:
        score += 2.5
    elif minutes >= 60:
        score += 2.0
    elif minutes >= 40:
        score += 1.0

    # Interruption penalty
    interrupt_ratio = interruption_seconds / max(total_seconds, 1)
    if interrupt_ratio < 0.02:
        score += 1.5
    elif interrupt_ratio < 0.05:
        score += 0.5
    else:
        score -= 1.0

    # App diversity: fewer apps = more focused
    if app_count == 1:
        score += 1.0
    elif app_count <= 2:
        score += 0.5
    elif app_count >= 5:
        score -= 1.0

    # Productive domain bonus
    if domain in PRODUCTIVE_DOMAINS:
        score += 0.5

    return max(1, min(10, round(score)))


# ─── Phase 1: Deterministic Score ────────────────────────────────────────────

def compute_score(metrics):
    """Deterministic scoring formula. 100 points total, 5 sub-scores.

    Returns (total_score, sub_scores_dict).
    """
    deep_work_min = metrics.get("deep_work_minutes", 0)
    focus_blocks = metrics.get("focus_blocks", [])
    avg_block_quality = (
        sum(b["quality"] for b in focus_blocks) / len(focus_blocks)
        if focus_blocks else 0
    )
    productive_domain_pct = sum(
        metrics.get("domain_percentages", {}).get(d, 0)
        for d in PRODUCTIVE_DOMAINS
    )
    entertainment_min = metrics.get("entertainment_minutes", 0)
    switches = metrics.get("total_context_switches", 0)
    longest_block = max((b["duration_minutes"] for b in focus_blocks), default=0)
    num_blocks = len(focus_blocks)

    # Sub-score 1: Deep Work Quality (0-25)
    deep_work_score = min(25, (deep_work_min / 180) * 20 + (avg_block_quality / 10) * 5)

    # Sub-score 2: Goal Alignment (0-25)
    goal_alignment_score = min(25, (productive_domain_pct / 80) * 25)

    # Sub-score 3: Focus Block Quality (0-20)
    focus_block_score = min(20, num_blocks * 3 + min(5, longest_block / 60 * 5))

    # Sub-score 4: Distraction Penalty (0-15)
    distraction_score = max(0, 15 - (entertainment_min / 120) * 15)

    # Sub-score 5: Context Switch Penalty (0-15)
    context_switch_score = max(0, 15 - max(0, (switches - 100) / 300) * 15)

    total = round(
        deep_work_score + goal_alignment_score + focus_block_score +
        distraction_score + context_switch_score
    )
    total = max(0, min(100, total))

    sub_scores = {
        "deep_work_quality": round(deep_work_score, 1),
        "goal_alignment": round(goal_alignment_score, 1),
        "focus_block_quality": round(focus_block_score, 1),
        "distraction_penalty": round(distraction_score, 1),
        "context_switch_penalty": round(context_switch_score, 1),
    }

    return total, sub_scores


# ─── Phase 3: Hourly Data ────────────────────────────────────────────────────

def compute_hourly_data(window_events):
    """Per-hour (0-23) breakdown of total_min, productive_min, dominant_domain, switches.
    Splits events spanning hour boundaries proportionally.
    """
    hourly = {h: {"total_min": 0, "productive_min": 0, "domains": defaultdict(float), "switches": 0}
              for h in range(24)}

    prev_app_by_hour = {h: None for h in range(24)}

    for event in sorted(window_events, key=lambda e: e.get("timestamp", "")):
        app = event.get("data", {}).get("app", "Unknown")
        title = event.get("data", {}).get("title", "")
        if app in JUNK_APPS:
            continue

        ts = parse_ts(event.get("timestamp", ""))
        if not ts:
            continue
        ts_local = ts.astimezone()
        dur_seconds = get_dur(event)
        domain = classify_activity(app, title)
        is_productive = domain in PRODUCTIVE_DOMAINS

        # Distribute event across hours it spans
        remaining = dur_seconds
        current = ts_local
        while remaining > 0:
            hour = current.hour
            seconds_left_in_hour = (60 - current.minute) * 60 - current.second
            allocated = min(remaining, seconds_left_in_hour)
            allocated_min = allocated / 60

            hourly[hour]["total_min"] += allocated_min
            if is_productive:
                hourly[hour]["productive_min"] += allocated_min
            hourly[hour]["domains"][domain] += allocated_min

            if prev_app_by_hour[hour] is not None and prev_app_by_hour[hour] != app:
                hourly[hour]["switches"] += 1
            prev_app_by_hour[hour] = app

            remaining -= allocated
            current = current.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)

    result = {}
    for h in range(24):
        total = round(hourly[h]["total_min"], 1)
        productive = round(hourly[h]["productive_min"], 1)
        domains = hourly[h]["domains"]
        dominant = max(domains, key=domains.get) if domains else "None"
        result[h] = {
            "total_min": total,
            "productive_min": productive,
            "productivity_pct": round(productive / total * 100, 1) if total > 0 else 0,
            "dominant_domain": dominant,
            "switches": hourly[h]["switches"],
        }
    return result


# ─── Phase 3: App Transitions ────────────────────────────────────────────────

def compute_app_transitions(window_events):
    """Count consecutive app-to-app transitions.
    Detect 'distraction pipelines' — chains of 3+ transitions from productive to recreational.
    """
    sorted_events = sorted(window_events, key=lambda e: e.get("timestamp", ""))
    transition_counts = defaultdict(int)
    prev_app = None

    for event in sorted_events:
        app = event.get("data", {}).get("app", "Unknown")
        if app in JUNK_APPS:
            continue
        if prev_app and app != prev_app:
            transition_counts[(prev_app, app)] += 1
        prev_app = app

    top_transitions = sorted(transition_counts.items(), key=lambda x: -x[1])[:30]
    top_transitions = [
        {"from": pair[0], "to": pair[1], "count": count}
        for pair, count in top_transitions
    ]

    # Detect distraction pipelines: sequences from productive -> ... -> recreational
    pipelines = []
    chain = []
    prev_domain = None
    for event in sorted_events:
        app = event.get("data", {}).get("app", "Unknown")
        title = event.get("data", {}).get("title", "")
        if app in JUNK_APPS:
            continue
        domain = classify_activity(app, title)

        if prev_domain and domain != prev_domain:
            chain.append({"app": app, "domain": domain,
                          "time": local_time(event.get("timestamp", ""))})
            # Check if we have a pipeline (productive -> ... -> recreational)
            if len(chain) >= 3:
                first_domain = chain[0]["domain"]
                last_domain = chain[-1]["domain"]
                if first_domain in PRODUCTIVE_DOMAINS and last_domain == ENTERTAINMENT_DOMAIN:
                    pipelines.append(list(chain))
                    chain = [chain[-1]]
        elif domain != prev_domain:
            chain = [{"app": app, "domain": domain,
                      "time": local_time(event.get("timestamp", ""))}]

        prev_domain = domain

    return top_transitions, pipelines[:10]


# ─── Phase 3: Flow State Detection ──────────────────────────────────────────

def detect_flow_states(window_events, afk_events):
    """Stricter than focus blocks: 25+ min with ZERO interruptions in a productive domain.
    Tracks trigger app (started flow) and breaker app (ended flow).
    """
    if not window_events:
        return []

    sorted_events = sorted(window_events, key=lambda e: e.get("timestamp", ""))

    # Build AFK intervals
    afk_intervals = []
    for e in (afk_events or []):
        if e.get("data", {}).get("status") == "afk":
            start = parse_ts(e.get("timestamp", ""))
            if start:
                dur = get_dur(e)
                end = start + timedelta(seconds=dur)
                afk_intervals.append((start, end))

    def overlaps_afk(start, end):
        for afk_start, afk_end in afk_intervals:
            if start < afk_end and end > afk_start:
                return True
        return False

    flow_states = []
    current_domain = None
    flow_start = None
    flow_events = []
    trigger_app = None

    for i, event in enumerate(sorted_events):
        app = event.get("data", {}).get("app", "Unknown")
        title = event.get("data", {}).get("title", "")
        if app in JUNK_APPS:
            continue

        ts = parse_ts(event.get("timestamp", ""))
        if not ts:
            continue

        domain = classify_activity(app, title)
        is_productive = domain in PRODUCTIVE_DOMAINS

        if not is_productive:
            # End current flow if any
            if flow_events and current_domain:
                total_dur = sum(get_dur(e) for e in flow_events)
                if total_dur >= 25 * 60:  # 25+ minutes
                    last_ts = parse_ts(flow_events[-1].get("timestamp", ""))
                    last_dur = get_dur(flow_events[-1])
                    flow_end = last_ts + timedelta(seconds=last_dur) if last_ts else flow_start
                    flow_states.append({
                        "start": flow_start.astimezone().strftime("%H:%M"),
                        "end": flow_end.astimezone().strftime("%H:%M"),
                        "duration_minutes": round(total_dur / 60, 1),
                        "domain": current_domain,
                        "trigger_app": trigger_app,
                        "breaker_app": app,
                    })
            current_domain = None
            flow_events = []
            flow_start = None
            trigger_app = None
            continue

        if current_domain is None or domain != current_domain:
            # Check if old flow qualifies
            if flow_events and current_domain:
                total_dur = sum(get_dur(e) for e in flow_events)
                if total_dur >= 25 * 60:
                    last_ts = parse_ts(flow_events[-1].get("timestamp", ""))
                    last_dur = get_dur(flow_events[-1])
                    flow_end = last_ts + timedelta(seconds=last_dur) if last_ts else flow_start
                    flow_states.append({
                        "start": flow_start.astimezone().strftime("%H:%M"),
                        "end": flow_end.astimezone().strftime("%H:%M"),
                        "duration_minutes": round(total_dur / 60, 1),
                        "domain": current_domain,
                        "trigger_app": trigger_app,
                        "breaker_app": app,
                    })

            current_domain = domain
            flow_start = ts
            flow_events = [event]
            trigger_app = app
        else:
            # Same productive domain — check for AFK interruption
            prev_ts = parse_ts(flow_events[-1].get("timestamp", ""))
            prev_dur = get_dur(flow_events[-1])
            if prev_ts:
                prev_end = prev_ts + timedelta(seconds=prev_dur)
                if overlaps_afk(prev_end, ts):
                    # AFK break — end flow
                    total_dur = sum(get_dur(e) for e in flow_events)
                    if total_dur >= 25 * 60:
                        flow_end = prev_end
                        flow_states.append({
                            "start": flow_start.astimezone().strftime("%H:%M"),
                            "end": flow_end.astimezone().strftime("%H:%M"),
                            "duration_minutes": round(total_dur / 60, 1),
                            "domain": current_domain,
                            "trigger_app": trigger_app,
                            "breaker_app": "(AFK)",
                        })
                    current_domain = domain
                    flow_start = ts
                    flow_events = [event]
                    trigger_app = app
                    continue

            flow_events.append(event)

    # Finalize last flow
    if flow_events and current_domain:
        total_dur = sum(get_dur(e) for e in flow_events)
        if total_dur >= 25 * 60:
            last_ts = parse_ts(flow_events[-1].get("timestamp", ""))
            last_dur = get_dur(flow_events[-1])
            flow_end = last_ts + timedelta(seconds=last_dur) if last_ts else flow_start
            flow_states.append({
                "start": flow_start.astimezone().strftime("%H:%M"),
                "end": flow_end.astimezone().strftime("%H:%M"),
                "duration_minutes": round(total_dur / 60, 1),
                "domain": current_domain,
                "trigger_app": trigger_app,
                "breaker_app": "(session end)",
            })

    return sorted(flow_states, key=lambda f: f["duration_minutes"], reverse=True)


# ─── Phase 3: Switches by Hour ──────────────────────────────────────────────

def compute_switches_by_hour(window_events):
    """Hourly context switch counts."""
    sorted_events = sorted(window_events, key=lambda e: e.get("timestamp", ""))
    hourly_switches = defaultdict(int)
    prev_app = None
    prev_hour = None

    for event in sorted_events:
        app = event.get("data", {}).get("app", "Unknown")
        if app in JUNK_APPS:
            continue
        ts = parse_ts(event.get("timestamp", ""))
        if not ts:
            continue
        hour = ts.astimezone().hour

        if prev_app and app != prev_app:
            hourly_switches[hour] += 1
        prev_app = app
        prev_hour = hour

    return dict(hourly_switches)


# ─── Main analyze function ───────────────────────────────────────────────────

def _assess_sleep_productivity(fitbit_data, metrics):
    """Assess correlation between sleep quality and productivity score."""
    sleep_min = fitbit_data.get("sleep_minutes", 0)
    sleep_eff = fitbit_data.get("sleep_efficiency", 0)
    score = metrics.get("score", 0)
    sleep_hours = round(sleep_min / 60, 1)

    assessment = f"Sleep: {sleep_hours}h (efficiency: {sleep_eff}%), Score: {score}/100. "
    if sleep_hours >= 7 and score >= 60:
        assessment += "Good sleep correlated with solid productivity."
    elif sleep_hours < 6 and score < 50:
        assessment += "Poor sleep likely contributed to low productivity."
    elif sleep_hours >= 7 and score < 50:
        assessment += "Adequate sleep but low productivity — other factors at play."
    elif sleep_hours < 6 and score >= 60:
        assessment += "Productive despite poor sleep — may not be sustainable."
    else:
        assessment += "Mixed signals — moderate sleep, moderate output."
    return assessment


def _assess_activity_screentime(fitbit_data, metrics):
    """Assess correlation between physical activity and entertainment time."""
    steps = fitbit_data.get("steps", 0)
    active_min = fitbit_data.get("active_minutes", 0)
    entertainment = metrics.get("entertainment_minutes", 0)

    assessment = f"Steps: {steps}, Active minutes: {active_min}, Entertainment: {entertainment}min. "
    if active_min >= 30 and entertainment < 60:
        assessment += "Active day with controlled entertainment — healthy balance."
    elif active_min < 15 and entertainment > 90:
        assessment += "Sedentary + high entertainment — classic avoidance pattern."
    elif active_min >= 30 and entertainment > 90:
        assessment += "Physically active but also high entertainment — check if entertainment was post-exercise wind-down."
    else:
        assessment += "Moderate activity and entertainment levels."
    return assessment


def _assess_sleep_switching(fitbit_data, metrics):
    """Assess correlation between deep sleep and context switching."""
    deep_sleep = fitbit_data.get("deep_sleep_minutes", 0)
    switches = metrics.get("total_context_switches", 0)

    assessment = f"Deep sleep: {deep_sleep}min, Context switches: {switches}. "
    if deep_sleep >= 60 and switches < 150:
        assessment += "Good deep sleep correlated with focused work (fewer switches)."
    elif deep_sleep < 30 and switches > 200:
        assessment += "Poor deep sleep may explain scattered attention and high switching."
    elif deep_sleep >= 60 and switches > 200:
        assessment += "Good deep sleep but high switching — distractions may be environmental, not fatigue."
    else:
        assessment += "No strong pattern between sleep quality and focus."
    return assessment


def _assess_hrv_focus(fitbit_data, metrics):
    """Assess correlation between HRV and focus/deep work quality."""
    hrv = fitbit_data.get("hrv_daily_rmssd", 0)
    deep_work = metrics.get("deep_work_minutes", 0)
    flow_count = metrics.get("flow_state_count", 0)

    assessment = f"HRV (RMSSD): {hrv}, Deep work: {deep_work}min, Flow states: {flow_count}. "
    if hrv >= 50 and deep_work >= 60:
        assessment += "High HRV + strong deep work — good recovery enabled sustained focus."
    elif hrv < 30 and deep_work < 30:
        assessment += "Low HRV + low deep work — poor recovery may be limiting cognitive performance."
    elif hrv >= 50 and deep_work < 30:
        assessment += "Good recovery but low deep work — the body was ready, but focus wasn't directed."
    elif hrv < 30 and deep_work >= 60:
        assessment += "Productive despite low HRV — pushing through, but watch for burnout."
    else:
        assessment += "Moderate HRV and work output."
    return assessment


def compute_health_correlations(fitbit_data, metrics):
    """Compute correlations between Fitbit health data and productivity metrics."""
    if not fitbit_data:
        return None

    return {
        "sleep_vs_productivity": _assess_sleep_productivity(fitbit_data, metrics),
        "activity_vs_screentime": _assess_activity_screentime(fitbit_data, metrics),
        "sleep_vs_switching": _assess_sleep_switching(fitbit_data, metrics),
        "hrv_vs_focus": _assess_hrv_focus(fitbit_data, metrics),
        "summary": {
            "sleep_hours": round(fitbit_data.get("sleep_minutes", 0) / 60, 1),
            "sleep_efficiency": fitbit_data.get("sleep_efficiency", 0),
            "deep_sleep_min": fitbit_data.get("deep_sleep_minutes", 0),
            "steps": fitbit_data.get("steps", 0),
            "active_minutes": fitbit_data.get("active_minutes", 0),
            "resting_hr": fitbit_data.get("resting_hr", 0),
            "hrv_daily_rmssd": fitbit_data.get("hrv_daily_rmssd", 0),
            "spo2_avg": fitbit_data.get("spo2_avg", 0),
            "breathing_rate": fitbit_data.get("breathing_rate", 0),
            "score": metrics.get("score", 0),
        }
    }


def analyze(window_events, web_events, afk_events, vscode_events, report_date=None, fitbit_data=None):
    metrics = {}

    window_events = [e for e in window_events
                     if e.get("data", {}).get("app", "") not in JUNK_APPS]

    total_seconds = sum(get_dur(e) for e in window_events)
    metrics["total_screen_time_minutes"] = round(total_seconds / 60, 1)

    app_time = defaultdict(float)
    for e in window_events:
        app_time[e.get("data", {}).get("app", "Unknown")] += get_dur(e)
    metrics["app_time_minutes"] = {
        app: round(s / 60, 1)
        for app, s in sorted(app_time.items(), key=lambda x: -x[1])
    }

    web_domain_time = defaultdict(float)
    for e in web_events:
        d = extract_domain(e.get("data", {}).get("url", ""))
        if d:
            web_domain_time[d] += get_dur(e)
    metrics["web_domain_time_minutes"] = {
        d: round(s / 60, 1)
        for d, s in sorted(web_domain_time.items(), key=lambda x: -x[1])
    }

    prev_app = None
    switches = 0
    for e in sorted(window_events, key=lambda e: e.get("timestamp", "")):
        app = e.get("data", {}).get("app", "Unknown")
        if prev_app and app != prev_app:
            switches += 1
        prev_app = app
    metrics["total_context_switches"] = switches

    rec_keywords = ["youtube", "netflix", "spotify", "reddit", "instagram",
                    "twitter", "x.com", "steam", "twitch", "discord", "roblox"]
    metrics["entertainment_minutes"] = round(sum(
        s for app, s in app_time.items()
        if any(k in app.lower() for k in rec_keywords)
    ) / 60, 1)

    vscode_files = defaultdict(float)
    vscode_languages = defaultdict(float)
    for e in vscode_events:
        data = e.get("data", {})
        vscode_files[data.get("file", data.get("title", "unknown"))] += get_dur(e)
        vscode_languages[data.get("language", "unknown")] += get_dur(e)
    metrics["vscode_top_files"] = {f: round(s/60,1) for f,s in sorted(vscode_files.items(), key=lambda x: -x[1])[:15]}
    metrics["vscode_languages"] = {l: round(s/60,1) for l,s in sorted(vscode_languages.items(), key=lambda x: -x[1])}
    metrics["vscode_total_minutes"] = round(sum(vscode_files.values()) / 60, 1)

    raw_window = []
    for e in sorted(window_events, key=lambda x: -get_dur(x))[:150]:
        raw_window.append({
            "time": local_time(e.get("timestamp", "")),
            "app": e.get("data", {}).get("app", "Unknown"),
            "title": e.get("data", {}).get("title", "")[:80],
            "duration_minutes": round(get_dur(e) / 60, 2)
        })
    metrics["raw_window_sample"] = raw_window

    raw_web = []
    seen_web = set()
    for e in sorted(web_events, key=lambda x: -get_dur(x))[:80]:
        url = e.get("data", {}).get("url", "")
        title = e.get("data", {}).get("title", "")
        domain = extract_domain(url)
        key = domain + title[:15]
        if key not in seen_web:
            seen_web.add(key)
            raw_web.append({
                "time": local_time(e.get("timestamp", "")),
                "domain": domain,
                "title": title[:80],
                "duration_minutes": round(get_dur(e) / 60, 2)
            })
    metrics["raw_web_sample"] = raw_web

    afk_blocks = []
    for e in afk_events:
        if e.get("data", {}).get("status") == "afk":
            dur = get_dur(e)
            if AFK_THRESHOLD_MINUTES * 60 <= dur < 7200:
                afk_blocks.append({
                    "start": local_time(e.get("timestamp", "")),
                    "duration_minutes": round(dur / 60, 1)
                })
    metrics["afk_blocks"] = sorted(afk_blocks, key=lambda x: -x["duration_minutes"])

    if report_date is not None:
        date_str = report_date.strftime("%Y-%m-%d") if hasattr(report_date, 'strftime') else str(report_date)
    else:
        date_str = datetime.now().strftime("%Y-%m-%d")

    metrics["data_completeness"] = {
        "window_events": len(window_events),
        "web_events": len(web_events),
        "afk_events": len(afk_events),
        "vscode_events": len(vscode_events),
        "date": date_str,
        "timezone": datetime.now().astimezone().strftime("%Z UTC%z")
    }

    # ─── Phase 1: Domain classification & scoring ────────────────────────
    domain_seconds = defaultdict(float)
    for e in window_events:
        app = e.get("data", {}).get("app", "Unknown")
        title = e.get("data", {}).get("title", "")
        domain = classify_activity(app, title)
        domain_seconds[domain] += get_dur(e)

    domain_minutes = {d: round(s / 60, 1) for d, s in sorted(domain_seconds.items(), key=lambda x: -x[1])}
    total_min = metrics["total_screen_time_minutes"]
    domain_percentages = {d: round(m / total_min * 100, 1) if total_min > 0 else 0
                          for d, m in domain_minutes.items()}

    metrics["domain_minutes"] = domain_minutes
    metrics["domain_percentages"] = domain_percentages

    # Deep work = time in productive domains within focus blocks
    focus_blocks = detect_focus_blocks(window_events, afk_events)
    metrics["focus_blocks"] = focus_blocks
    metrics["deep_work_minutes"] = round(
        sum(b["duration_minutes"] for b in focus_blocks if b["domain"] in PRODUCTIVE_DOMAINS), 1
    )

    # Compute deterministic score
    score, sub_scores = compute_score(metrics)
    metrics["score"] = score
    metrics["sub_scores"] = sub_scores

    # ─── Phase 3: New computations ───────────────────────────────────────
    metrics["hourly_data"] = compute_hourly_data(window_events)
    top_transitions, distraction_pipelines = compute_app_transitions(window_events)
    metrics["top_transitions"] = top_transitions
    metrics["distraction_pipelines"] = distraction_pipelines
    metrics["flow_states"] = detect_flow_states(window_events, afk_events)
    metrics["flow_state_count"] = len(metrics["flow_states"])
    metrics["switches_by_hour"] = compute_switches_by_hour(window_events)

    # ─── Health correlations (Fitbit) ───────────────────────────────────
    metrics["health_correlations"] = compute_health_correlations(fitbit_data, metrics)

    logger.info(f"Analysis complete. Screen time: {metrics['total_screen_time_minutes']}min, "
                f"Switches: {switches}, Apps: {len(app_time)}, Web domains: {len(web_domain_time)}, "
                f"Score: {score}/100, Focus blocks: {len(focus_blocks)}, "
                f"Flow states: {metrics['flow_state_count']}")
    return metrics
