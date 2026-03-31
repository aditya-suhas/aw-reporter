#!/bin/bash
MARKER_FILE="$HOME/aw-reporter/logs/last_run_date.txt"
WEEKLY_MARKER="$HOME/aw-reporter/logs/last_weekly_date.txt"
PYTHON="$HOME/aw-reporter/venv/bin/python3"
MAIN="$HOME/aw-reporter/main.py"
TODAY=$(date +%Y-%m-%d)

# ─── Daily report ────────────────────────────────────────────
YESTERDAY=$(date -v-1d +%Y-%m-%d)
SEND_DAILY=true
if [ -f "$MARKER_FILE" ]; then
    LAST_RUN=$(cat "$MARKER_FILE")
    if [[ "$LAST_RUN" > "$YESTERDAY" || "$LAST_RUN" == "$YESTERDAY" ]]; then
        echo "Already up to date (last: $LAST_RUN, yesterday: $YESTERDAY). Skipping daily."
        SEND_DAILY=false
    fi
fi

if [ "$SEND_DAILY" == "true" ]; then
    $PYTHON $MAIN
fi

# ─── Weekly digest ───────────────────────────────────────────
# Runs on Monday, OR on Tue/Wed if Monday was missed (computer was off).
# Uses the weekly marker to track the ISO week number so it sends exactly
# once per week regardless of which day it actually fires.

CURRENT_WEEK=$(date +%G-W%V)   # e.g. 2026-W08
DAY_OF_WEEK=$(date +%u)        # 1=Mon ... 7=Sun

SEND_WEEKLY=false

# Only attempt weekly on Mon/Tue/Wed (days 1-3) to give a 3-day catch-up window
if [ "$DAY_OF_WEEK" -le 3 ]; then
    if [ -f "$WEEKLY_MARKER" ]; then
        LAST_WEEKLY_WEEK=$(cat "$WEEKLY_MARKER")
        if [ "$LAST_WEEKLY_WEEK" == "$CURRENT_WEEK" ]; then
            echo "Weekly digest already sent for $CURRENT_WEEK. Skipping."
        else
            SEND_WEEKLY=true
        fi
    else
        SEND_WEEKLY=true
    fi
fi

if [ "$SEND_WEEKLY" == "true" ]; then
    $PYTHON $MAIN --weekly
    if [ $? -eq 0 ]; then
        echo "$CURRENT_WEEK" > "$WEEKLY_MARKER"
        echo "Weekly digest sent for $CURRENT_WEEK."
    fi
fi
