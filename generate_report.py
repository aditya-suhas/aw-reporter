import json
import logging
from google import genai
from google.genai import types
from config import GEMINI_API_KEY, GOAL_DOMAINS

logger = logging.getLogger(__name__)
_client = None

def _get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=GEMINI_API_KEY)
    return _client

SYSTEM_PROMPT = """You are a brutally honest personal productivity analyst. You receive raw screen time data from ActivityWatch and produce a detailed HTML productivity report.

Rules:
- Be direct, specific, and non-generic. Reference actual app names, window titles, and timestamps from the data.
- Never fabricate numbers. Only use figures present in the data.
- Be harsh about wasted time but fair about genuine work.
- Classify all activity into the correct goal domain based on context.
- Output ONLY clean HTML. No markdown, no backticks, no preamble, no explanation.
- Use <h2> for section headers, <p> for paragraphs, <ul><li> for lists.
- Use <span class="good"> for wins/positives and <span class="bad"> for mistakes/negatives.
- Use <span class="neutral"> for observations.
- Use <span class="score"> for numeric scores.
- Every section must be substantive — no filler sentences.
- Do not wrap output in any outer tags like <html> or <body>.
- Write at least 150 words per section. Be thorough and specific.
- NEVER use unicode block characters like █, ▓, ▒, ░ or similar. For any bar/chart visualization, use HTML <div> elements with inline styles for width and background color instead.
- For HTML tables, use <table>, <tr>, <th>, <td> with simple inline styles if needed.

CRITICAL ANTI-REPETITION RULES:
- Each section must provide UNIQUE insights. Do NOT repeat specific numbers, observations, or conclusions from previous sections.
- If you mentioned a specific app's time in one section, do NOT state the same number in another section. Reference briefly ("as noted in Section X") if needed.
- Section 1 is high-level overview ONLY — no detailed breakdowns.
- Section 2 uses the PROVIDED score exactly — do NOT invent a different score.
- Section 8 is the ONLY section for distraction specifics — other sections should not detail distractions.
- Section 9 is raw data table format — no narrative overlap with other sections."""


def build_data_block(metrics, fitbit_data=None):
    domains_str = "\n".join([f"- {d['name']}: {d['description']}" for d in GOAL_DOMAINS])

    # Phase 1: Include computed score and sub-scores
    sub_scores = metrics.get("sub_scores", {})
    score_block = f"""
COMPUTED PRODUCTIVITY SCORE: {metrics.get('score', 'N/A')}/100
SUB-SCORES:
- Deep Work Quality: {sub_scores.get('deep_work_quality', 'N/A')}/25
- Goal Alignment: {sub_scores.get('goal_alignment', 'N/A')}/25
- Focus Block Quality: {sub_scores.get('focus_block_quality', 'N/A')}/20
- Distraction Penalty: {sub_scores.get('distraction_penalty', 'N/A')}/15
- Context Switch Penalty: {sub_scores.get('context_switch_penalty', 'N/A')}/15"""

    # Domain breakdown
    domain_block = "\nDOMAIN BREAKDOWN (minutes / %):\n"
    for d, m in metrics.get("domain_minutes", {}).items():
        pct = metrics.get("domain_percentages", {}).get(d, 0)
        domain_block += f"- {d}: {m} min ({pct}%)\n"

    # Focus blocks summary
    focus_block_str = "\nFOCUS BLOCKS (20+ min same domain):\n"
    for b in metrics.get("focus_blocks", [])[:15]:
        focus_block_str += (f"- {b['start']}-{b['end']}: {b['duration_minutes']}min in {b['domain']} "
                           f"(apps: {', '.join(b['apps'][:3])}, quality: {b['quality']}/10)\n")

    # Deep work
    deep_work_block = f"\nDEEP WORK MINUTES (productive domain focus blocks): {metrics.get('deep_work_minutes', 0)}"

    # Phase 3: Hourly data summary
    hourly_block = "\nHOURLY PRODUCTIVITY DATA:\n"
    hourly_data = metrics.get("hourly_data", {})
    for h in range(24):
        hd = hourly_data.get(h, {})
        if hd.get("total_min", 0) > 0:
            hourly_block += (f"- {h:02d}:00: {hd['total_min']}min total, {hd['productive_min']}min productive "
                            f"({hd['productivity_pct']}%), {hd['switches']} switches, dominant: {hd['dominant_domain']}\n")

    # Phase 3: Top transitions
    transition_block = "\nTOP APP TRANSITIONS:\n"
    for t in metrics.get("top_transitions", [])[:15]:
        transition_block += f"- {t['from']} → {t['to']}: {t['count']}x\n"

    # Phase 3: Distraction pipelines
    pipeline_block = "\nDISTRACTION PIPELINES (productive → recreational chains):\n"
    pipelines = metrics.get("distraction_pipelines", [])
    if pipelines:
        for i, chain in enumerate(pipelines[:5]):
            steps = " → ".join(f"{s['app']}({s['domain']})" for s in chain)
            pipeline_block += f"- Pipeline {i+1}: {steps}\n"
    else:
        pipeline_block += "- None detected\n"

    # Phase 3: Flow states
    flow_block = "\nFLOW STATES (25+ min zero-interruption productive work):\n"
    for f in metrics.get("flow_states", [])[:10]:
        flow_block += (f"- {f['start']}-{f['end']}: {f['duration_minutes']}min in {f['domain']} "
                      f"(trigger: {f['trigger_app']}, breaker: {f['breaker_app']})\n")
    if not metrics.get("flow_states"):
        flow_block += "- None detected\n"

    # Phase 3: Switches by hour
    switches_block = "\nCONTEXT SWITCHES BY HOUR:\n"
    switches_by_hour = metrics.get("switches_by_hour", {})
    for h in sorted(switches_by_hour.keys()):
        switches_block += f"- {h:02d}:00: {switches_by_hour[h]} switches\n"

    # Health data block (Fitbit)
    health_block = ""
    if fitbit_data:
        health_block = "\nHEALTH DATA (Fitbit):\n"
        health_block += f"- Sleep: {fitbit_data.get('sleep_minutes', 0)}min ({round(fitbit_data.get('sleep_minutes', 0) / 60, 1)}h), Efficiency: {fitbit_data.get('sleep_efficiency', 0)}%\n"
        health_block += f"- Deep sleep: {fitbit_data.get('deep_sleep_minutes', 0)}min, REM: {fitbit_data.get('rem_sleep_minutes', 0)}min, Light: {fitbit_data.get('light_sleep_minutes', 0)}min\n"
        if fitbit_data.get("bedtime"):
            health_block += f"- Bedtime: {fitbit_data['bedtime']}, Wake: {fitbit_data.get('wake_time', '')}\n"
        health_block += f"- Steps: {fitbit_data.get('steps', 0)}, Calories: {fitbit_data.get('calories', 0)}\n"
        health_block += f"- Active minutes: {fitbit_data.get('active_minutes', 0)}, Sedentary: {fitbit_data.get('sedentary_minutes', 0)}\n"
        health_block += f"- Distance: {fitbit_data.get('distance_km', 0)}km\n"
        health_block += f"- Resting HR: {fitbit_data.get('resting_hr', 0)}, Avg HR: {fitbit_data.get('avg_hr', 0)}, Max HR: {fitbit_data.get('max_hr', 0)}\n"
        health_block += f"- HRV: daily RMSSD={fitbit_data.get('hrv_daily_rmssd', 0)}, deep sleep RMSSD={fitbit_data.get('hrv_deep_rmssd', 0)}\n"
        health_block += f"- SpO2: avg={fitbit_data.get('spo2_avg', 0)}%, min={fitbit_data.get('spo2_min', 0)}%, max={fitbit_data.get('spo2_max', 0)}%\n"
        health_block += f"- Breathing rate: {fitbit_data.get('breathing_rate', 0)} breaths/min\n"
        health_block += f"- Skin temp variation: {fitbit_data.get('skin_temp_variation', 0)}° (nightly relative)\n"
        hourly_hr = fitbit_data.get("hourly_hr", {})
        if hourly_hr:
            health_block += "- Hourly HR averages:\n"
            for h in sorted(hourly_hr.keys()):
                health_block += f"  {h:02d}:00 — {hourly_hr[h]} bpm\n"

        # Add correlations if computed
        correlations = metrics.get("health_correlations")
        if correlations:
            health_block += "\nHEALTH-PRODUCTIVITY CORRELATIONS:\n"
            health_block += f"- Sleep vs Productivity: {correlations.get('sleep_vs_productivity', 'N/A')}\n"
            health_block += f"- Activity vs Screentime: {correlations.get('activity_vs_screentime', 'N/A')}\n"
            health_block += f"- Sleep vs Switching: {correlations.get('sleep_vs_switching', 'N/A')}\n"
            health_block += f"- HRV vs Focus: {correlations.get('hrv_vs_focus', 'N/A')}\n"

    return f"""Date: {metrics['data_completeness']['date']} | Timezone: {metrics['data_completeness']['timezone']}
Total screen time: {metrics['total_screen_time_minutes']} minutes
Total context switches: {metrics['total_context_switches']}
Entertainment minutes: {metrics['entertainment_minutes']}
VSCode total minutes: {metrics['vscode_total_minutes']}
{score_block}
{deep_work_block}

GOAL DOMAINS:
{domains_str}
{domain_block}
{focus_block_str}
{hourly_block}
{transition_block}
{pipeline_block}
{flow_block}
{switches_block}

APP TIME (minutes):
{json.dumps(metrics['app_time_minutes'], indent=2)}

WEB DOMAIN TIME (minutes):
{json.dumps(metrics['web_domain_time_minutes'], indent=2)}

AFK BLOCKS:
{json.dumps(metrics['afk_blocks'], indent=2)}

RAW WINDOW EVENTS SAMPLE (local time, top 150 by duration):
{json.dumps(metrics['raw_window_sample'], indent=2)}

RAW WEB EVENTS SAMPLE (local time, top 80 by duration):
{json.dumps(metrics['raw_web_sample'], indent=2)}

IMPORTANT: All timestamps are already in the user's LOCAL time (IST). Use them directly.

{health_block}"""


SECTIONS_PART1 = """Produce sections 1 through 8 of the productivity report. Each section must be an <h2> followed by at least 150 words of substantive content referencing actual data.

1. Day at a Glance — HIGH-LEVEL OVERVIEW ONLY. Total screen time, first/last activity with actual timestamps from the raw events, AFK time, one-paragraph verdict on the day. Do NOT break down individual apps or domains here — that belongs in later sections.

2. Productivity Score — Use the PROVIDED computed score EXACTLY as given in the data. Do NOT invent a different score. Display the exact sub-scores provided. For each sub-score, provide specific evidence from the data explaining why it received that value. Show each sub-score with the provided number and your analysis.

3. Goal Domain Allocation — Use the provided domain breakdown. Show minutes and % of total for each domain. Flag domains with zero time. Do NOT repeat the score or sub-scores from section 2.

4. Goal Alignment Analysis — For each active domain, list specific apps/titles that contributed. Rate genuine vs surface engagement. Give alignment score 1-10 per domain. Focus on QUALITY of engagement, not minutes (those are in section 3).

5. Focus Blocks — Use the provided focus blocks data. List each: time, app, duration, domain, quality rating. Highlight best block. Do NOT re-state domain totals from section 3.

6. Context Switching — Total switches, switches broken down by hour as a simple HTML table (columns: hour, switch count, a short inline colored bar using a <div> with background #4361ee and width proportional to count as a percentage of the worst hour, max-width 200px), worst hour, top 3 switch spirals, cognitive cost assessment. Do NOT use █ or any unicode block characters.

7. Pivot Points — Every moment of switching from productive to recreational (and back). Timestamp, what was abandoned, what replaced it. Pattern observation at end. Keep this focused on TRANSITIONS only.

8. Distraction Patterns — THIS IS THE ONLY SECTION FOR DISTRACTION SPECIFICS. Which apps/sites caused distraction, at what times, duration, whether you returned to the original task. Name single worst distraction. Use the distraction pipeline data if available.

Output only HTML. Start directly with the first <h2>."""

SECTIONS_PART2 = """Produce sections 9 through 16 of the productivity report. Each section must be an <h2> followed by at least 150 words of substantive content referencing actual data.

9. App Breakdown — RAW DATA TABLE FORMAT. Every app with: minutes, % of total, domain assigned, verdict (productive/neutral/distracting). Use an HTML table. Minimal narrative — this is a reference table.

10. Browser & Web Breakdown — Every web domain with: minutes, % of web time, what was actually being consumed (use titles), verdict. Table format preferred.

11. AFK & Idle Analysis — List every AFK block with start time and duration. For each: verdict on whether it was a genuine break, meal, or abandonment based on what came before/after in the window events.

12. Peak Productivity Windows — Identify best and worst 2-hour windows using the hourly data provided. Show which hours had concentrated work vs distraction. State what the natural daily rhythm looks like.

13. Entertainment Audit — Total recreation time, exactly what was consumed (game names, video topics from titles), time of day, whether it was earned downtime or escapist avoidance. Be direct.

14. Mistakes & Inefficiencies — Numbered list of at least 5 specific mistakes from today. Reference actual times and apps. Be harsh and specific. Do NOT repeat observations already made in other sections — find NEW mistakes.

15. Wins of the Day — At least 3 specific wins backed by data. Longest focus block, best productive sequence, domains with solid engagement. NEW observations only.

16. Patterns & Insights — Behavioral correlations and patterns not covered above. Look for: do recreational sessions precede or follow work? Are there time-of-day patterns? Any procrastination rituals visible in the data?

Output only HTML. Start directly with the first <h2> (which will be section 9)."""

SECTIONS_PART3 = """Produce sections 17 through 23 of the productivity report. Each section must be an <h2> followed by at least 150 words of substantive content referencing actual data.

17. Tomorrow's Recommendations — Exactly 5 actionable changes for tomorrow, each tied to a specific observation from today. No generic advice.

18. VSCode Deep Dive — Coding time, files worked on, languages. If no VSCode data, note it and analyze Terminal usage from window events as a proxy for coding activity.

19. Data Summary — Event counts, data completeness, any anomalies or gaps noticed in the raw data.

20. Habit Streaks & Records — Use the streak data provided (if any). Discuss current streaks, personal bests, and what maintaining or breaking streaks means for productivity habits. If no historical data is available yet, note this is the first tracked day and set baseline expectations.

21. App Transition Graph — Analyze the top app transitions and distraction pipelines provided. Which transitions are most frequent? Which represent productive workflows vs distraction spirals? Identify the most costly transition pattern.

22. Flow State Detection — Analyze the flow states provided. For each: what triggered the flow, what broke it, how long it lasted. What conditions enable flow? What are the biggest flow-killers? If no flow states detected, analyze why.

23. Time-of-Day Heatmap — Analyze the hourly productivity data provided. Which hours are golden productive hours? Which are dead zones? What does the productivity curve look like across the day? Suggest optimal scheduling based on the data. Note: A visual heatmap chart will be inserted separately.

Output only HTML. Start directly with the first <h2> (which will be section 17)."""

SECTIONS_PART4_HEALTH = """Produce section 24 of the productivity report. This section must be an <h2> followed by at least 200 words of substantive content referencing actual data.

24. Body & Mind Correlation — Analyze the Fitbit health data provided alongside the productivity metrics. Cover:
- Sleep quality and duration vs productivity score and focus block quality. Was today's sleep adequate for cognitive performance?
- Heart rate patterns: resting HR as a stress/recovery indicator, how HR varied across productive vs non-productive hours. If hourly HR data is available, identify if high-productivity hours correlated with elevated or calm HR.
- Physical activity (steps, active minutes) vs sedentary screen time and entertainment consumption. Did physical activity precede or follow productive periods?
- Deep sleep vs context switching — did quality sleep predict better sustained focus?
- Provide 3 specific, data-backed recommendations for optimizing the body-mind-productivity loop tomorrow.
- Be specific: reference actual numbers from both the health data and productivity metrics.

Output only HTML. Start directly with <h2>."""


def call_gemini(prompt, max_retries=5):
    import time
    for attempt in range(max_retries):
        try:
            response = _get_client().models.generate_content(
                model="gemini-3-flash-preview",
                contents=SYSTEM_PROMPT + "\n\n" + prompt,
                config=types.GenerateContentConfig(
                    temperature=0.3,
                    max_output_tokens=65536,
                    thinking_config=types.ThinkingConfig(thinking_level="minimal")
                )
            )
            text = response.text
            return text.replace("```html", "").replace("```", "").strip()
        except Exception as e:
            err = str(e)
            if "429" in err or "RESOURCE_EXHAUSTED" in err:
                wait = 30 * (attempt + 1)
                logger.warning(f"Rate limited (attempt {attempt+1}/{max_retries}). Waiting {wait}s...")
                time.sleep(wait)
            elif "503" in err or "UNAVAILABLE" in err:
                wait = 20 * (attempt + 1)
                logger.warning(f"Gemini unavailable (attempt {attempt+1}/{max_retries}). Waiting {wait}s...")
                time.sleep(wait)
            else:
                raise
    raise RuntimeError("Gemini API unavailable after all retries")


def generate_report(metrics, streak_data=None, fitbit_data=None):
    data_block = build_data_block(metrics, fitbit_data=fitbit_data)

    # Add streak data if available
    if streak_data:
        data_block += f"\n\nSTREAK DATA:\n{json.dumps(streak_data, indent=2)}"
    else:
        data_block += "\n\nSTREAK DATA: No historical data available yet (first tracked day)."

    logger.info(f"Data block length: ~{len(data_block)//4} tokens")

    logger.info("Calling Gemini for Part 1 (sections 1-8)...")
    part1 = call_gemini(data_block + "\n\n" + SECTIONS_PART1)
    logger.info(f"Part 1 done: {len(part1)} chars")

    logger.info("Calling Gemini for Part 2 (sections 9-16)...")
    part2 = call_gemini(data_block + "\n\n" + SECTIONS_PART2)
    logger.info(f"Part 2 done: {len(part2)} chars")

    logger.info("Calling Gemini for Part 3 (sections 17-23)...")
    part3 = call_gemini(data_block + "\n\n" + SECTIONS_PART3)
    logger.info(f"Part 3 done: {len(part3)} chars")

    combined = part1 + "\n" + part2 + "\n" + part3

    # Part 4: Health section (only if Fitbit data exists)
    if fitbit_data and metrics.get("health_correlations"):
        logger.info("Calling Gemini for Part 4 (section 24 — health)...")
        part4 = call_gemini(data_block + "\n\n" + SECTIONS_PART4_HEALTH)
        logger.info(f"Part 4 done: {len(part4)} chars")
        combined += "\n" + part4
        logger.info(f"Total report: {len(combined)} chars, 24 sections")
    else:
        logger.info(f"Total report: {len(combined)} chars, 23 sections (no Fitbit data)")

    return combined
