import os

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GMAIL_ADDRESS = os.environ.get("GMAIL_ADDRESS", "")

AW_BASE_URL = "http://localhost:5600"

AW_WINDOW_BUCKET = "aw-watcher-window_suhass-Mac-mini.local"
AW_WEB_BUCKET = "aw-watcher-web-brave_suhass-Mac-mini.local"
AW_AFK_BUCKET = "aw-watcher-afk_suhass-Mac-mini.local"
AW_VSCODE_BUCKET = "aw-watcher-vscode_suhass-Mac-mini.local"

GOAL_DOMAINS = [
    {
        "name": "Programming & AI Development",
        "description": "Deep work toward IOI, ML, coding skills, competitive programming, AI projects",
        "keywords": ["vscode", "code", "leetcode", "codeforces", "github", "terminal", "python", "jupyter", "stackoverflow", "ioi", "ml", "neural", "kaggle", "replit", "cursor", "xcode"]
    },
    {
        "name": "JEE Preparation",
        "description": "Focused exam-oriented problem solving, advanced physics chemistry math for JEE",
        "keywords": ["jee", "physics", "chemistry", "ncert", "allen", "fiitjee", "calculus", "mechanics", "inorganic", "organic", "jeemain", "jeeadvanced", "irodov"]
    },
    {
        "name": "School Academics",
        "description": "Homework, classwork, mandatory curriculum, French language",
        "keywords": ["school", "homework", "french", "duolingo", "classroom", "assignment", "curriculum", "cbse", "class"]
    },
    {
        "name": "Creative Output",
        "description": "Blogging, YouTube content creation, writing, publishing, synthesis of ideas",
        "keywords": ["blog", "substack", "medium", "write", "draft", "publish", "premiere", "davinci", "resolve", "final cut", "canva", "figma"]
    },
    {
        "name": "Intellectual Exploration",
        "description": "Reading blogs, Hacker News, research papers, intentional learning not scrolling",
        "keywords": ["hacker news", "arxiv", "research", "paper", "wikipedia", "read", "article", "news.ycombinator"]
    },
    {
        "name": "Systems & Meta-Improvement",
        "description": "Building productivity tools, automation, workflows, audits, self-improvement systems",
        "keywords": ["activitywatch", "automation", "workflow", "obsidian", "notion", "raycast", "alfred", "script", "launchd"]
    },
    {
        "name": "Maintenance & Admin",
        "description": "Email, file management, logistics, updates, calendar, installations",
        "keywords": ["gmail", "mail", "calendar", "finder", "settings", "system preferences", "update", "install", "downloads"]
    },
    {
        "name": "Recreation",
        "description": "Entertainment, YouTube non-educational, passive content, games, social media",
        "keywords": ["youtube", "netflix", "spotify", "reddit", "instagram", "twitter", "x.com", "steam", "twitch", "discord", "meme", "reels"]
    },
    {
        "name": "Miscellaneous",
        "description": "Anything that does not clearly fit the above domains",
        "keywords": []
    }
]

REPORT_HOUR = 8
REPORT_MINUTE = 0
FOCUS_BLOCK_MIN_MINUTES = 20
AFK_THRESHOLD_MINUTES = 3
DAY_CUTOFF_HOUR = 4  # Before this hour, report on yesterday

# Phase 2: SQLite database path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "aw_reporter.db")

# Fitbit integration
FITBIT_CLIENT_ID = os.environ.get("FITBIT_CLIENT_ID", "")
FITBIT_CLIENT_SECRET = os.environ.get("FITBIT_CLIENT_SECRET", "")
FITBIT_TOKEN_FILE = os.path.join(DATA_DIR, "fitbit_token.json")
FITBIT_ENABLED = bool(FITBIT_CLIENT_ID and FITBIT_CLIENT_SECRET)
