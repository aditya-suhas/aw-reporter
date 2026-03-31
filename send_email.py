import base64
import logging
import os
import re
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from config import GMAIL_ADDRESS

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CREDENTIALS_FILE = os.path.join(BASE_DIR, "credentials.json")
TOKEN_FILE = os.path.join(BASE_DIR, "token.json")

HTML_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #f0f2f5; margin: 0; padding: 20px; color: #1a1a1a; }}
  .container {{ max-width: 740px; margin: 0 auto; background: white; border-radius: 16px; overflow: hidden; box-shadow: 0 4px 24px rgba(0,0,0,0.10); }}
  .header {{ background: linear-gradient(135deg, #0f0c29 0%, #302b63 50%, #24243e 100%); color: white; padding: 40px 32px 32px; text-align: center; }}
  .header h1 {{ margin: 0 0 4px 0; font-size: 13px; font-weight: 500; letter-spacing: 3px; text-transform: uppercase; opacity: 0.6; }}
  .score-number {{ font-size: 80px; font-weight: 900; color: {score_color}; line-height: 1; margin: 12px 0 4px; }}
  .score-label {{ font-size: 12px; letter-spacing: 2px; text-transform: uppercase; opacity: 0.5; }}
  .date-line {{ font-size: 14px; opacity: 0.5; margin-top: 16px; }}
  .sparkline-row {{ margin-top: 16px; }}
  .charts-row {{ padding: 20px 36px; background: #fafbfc; border-bottom: 1px solid #f0f0f0; }}
  .chart-title {{ font-size: 11px; font-weight: 700; color: #4361ee; letter-spacing: 1px; text-transform: uppercase; margin: 16px 0 8px; }}
  .body {{ padding: 4px 0; }}
  .section {{ padding: 28px 36px; border-bottom: 1px solid #f0f0f0; }}
  .section:last-child {{ border-bottom: none; }}
  .section:nth-child(even) {{ background: #fafbfc; }}
  h2 {{ font-size: 13px; font-weight: 700; color: #4361ee; margin: 0 0 16px 0; letter-spacing: 0.5px; padding-left: 12px; border-left: 3px solid #4361ee; }}
  p {{ font-size: 14px; line-height: 1.8; margin: 8px 0; color: #333; }}
  ul {{ padding-left: 0; margin: 8px 0; list-style: none; }}
  li {{ font-size: 14px; line-height: 1.7; color: #333; margin-bottom: 6px; padding-left: 16px; position: relative; }}
  li::before {{ content: "→"; position: absolute; left: 0; color: #aaa; font-size: 12px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 12px 0; font-size: 13px; }}
  th {{ text-align: left; padding: 6px 10px; border-bottom: 2px solid #e0e0e0; color: #666; font-weight: 600; font-size: 11px; }}
  td {{ padding: 5px 10px; border-bottom: 1px solid #f0f0f0; }}
  .good {{ color: #1a9e5c; font-weight: 600; }}
  .bad {{ color: #e03e3e; font-weight: 600; }}
  .neutral {{ color: #7c4dff; font-weight: 600; }}
  .score {{ font-size: 20px; font-weight: 800; color: #4361ee; }}
  .footer {{ background: #f8f8f8; padding: 20px 32px; text-align: center; font-size: 11px; color: #bbb; letter-spacing: 0.5px; }}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <h1>Productivity Report</h1>
    <div class="score-number">{score}</div>
    <div class="score-label">out of 100</div>
    <div class="sparkline-row">{sparkline}</div>
    <div class="date-line">{date}</div>
  </div>
  <div class="charts-row">
    <div class="chart-title">Domain Distribution</div>
    {domain_chart}
    <div class="chart-title">Hourly Productivity</div>
    {heatmap}
    <div class="chart-title">Focus Timeline (6am&ndash;midnight)</div>
    {timeline}
    {hr_overlay_section}
  </div>
  <div class="body">
    {sections}
  </div>
  <div class="footer">
    AW Reporter &nbsp;·&nbsp; ActivityWatch + Gemini 3 Flash &nbsp;·&nbsp; {date}
  </div>
</div>
</body>
</html>"""

WEEKLY_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #f0f2f5; margin: 0; padding: 20px; color: #1a1a1a; }}
  .container {{ max-width: 740px; margin: 0 auto; background: white; border-radius: 16px; overflow: hidden; box-shadow: 0 4px 24px rgba(0,0,0,0.10); }}
  .header {{ background: linear-gradient(135deg, #1a1a6e 0%, #2d5aa0 50%, #1e3c72 100%); color: white; padding: 40px 32px 32px; text-align: center; }}
  .header h1 {{ margin: 0 0 4px 0; font-size: 13px; font-weight: 500; letter-spacing: 3px; text-transform: uppercase; opacity: 0.6; }}
  .score-number {{ font-size: 80px; font-weight: 900; color: {score_color}; line-height: 1; margin: 12px 0 4px; }}
  .score-label {{ font-size: 12px; letter-spacing: 2px; text-transform: uppercase; opacity: 0.5; }}
  .date-line {{ font-size: 14px; opacity: 0.5; margin-top: 16px; }}
  .sparkline-row {{ margin-top: 16px; }}
  .charts-row {{ padding: 20px 36px; background: #fafbfc; border-bottom: 1px solid #f0f0f0; }}
  .chart-title {{ font-size: 11px; font-weight: 700; color: #2d5aa0; letter-spacing: 1px; text-transform: uppercase; margin: 16px 0 8px; }}
  .body {{ padding: 4px 0; }}
  .section {{ padding: 28px 36px; border-bottom: 1px solid #f0f0f0; }}
  .section:last-child {{ border-bottom: none; }}
  .section:nth-child(even) {{ background: #fafbfc; }}
  h2 {{ font-size: 13px; font-weight: 700; color: #2d5aa0; margin: 0 0 16px 0; letter-spacing: 0.5px; padding-left: 12px; border-left: 3px solid #2d5aa0; }}
  p {{ font-size: 14px; line-height: 1.8; margin: 8px 0; color: #333; }}
  ul {{ padding-left: 0; margin: 8px 0; list-style: none; }}
  li {{ font-size: 14px; line-height: 1.7; color: #333; margin-bottom: 6px; padding-left: 16px; position: relative; }}
  li::before {{ content: "→"; position: absolute; left: 0; color: #aaa; font-size: 12px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 12px 0; font-size: 13px; }}
  th {{ text-align: left; padding: 6px 10px; border-bottom: 2px solid #e0e0e0; color: #666; font-weight: 600; font-size: 11px; }}
  td {{ padding: 5px 10px; border-bottom: 1px solid #f0f0f0; }}
  .good {{ color: #1a9e5c; font-weight: 600; }}
  .bad {{ color: #e03e3e; font-weight: 600; }}
  .neutral {{ color: #7c4dff; font-weight: 600; }}
  .score {{ font-size: 20px; font-weight: 800; color: #2d5aa0; }}
  .footer {{ background: #f8f8f8; padding: 20px 32px; text-align: center; font-size: 11px; color: #bbb; letter-spacing: 0.5px; }}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <h1>Weekly Digest</h1>
    <div class="score-number">{score}</div>
    <div class="score-label">weekly average</div>
    <div class="sparkline-row">{sparkline}</div>
    <div class="date-line">{date}</div>
  </div>
  <div class="charts-row">
    <div class="chart-title">Domain Distribution (Week)</div>
    {domain_chart}
  </div>
  <div class="body">
    {sections}
  </div>
  <div class="footer">
    AW Reporter Weekly &nbsp;·&nbsp; ActivityWatch + Gemini 3 Flash &nbsp;·&nbsp; {date}
  </div>
</div>
</body>
</html>"""


def extract_score(html_content):
    patterns = [
        r'overall[^0-9]{0,60}?(\d{2,3})\s*/\s*100',
        r'productivity score[^0-9]{0,60}?(\d{2,3})\s*/\s*100',
        r'total score[^0-9]{0,30}?(\d{2,3})',
        r'score is (\d{2,3})',
        r'scored (\d{2,3})',
        r'(\d{2,3})\s*/\s*100',
        r'<span class="score">(\d{2,3})',
    ]
    candidates = []
    for pattern in patterns:
        for match in re.finditer(pattern, html_content, re.IGNORECASE):
            score = int(match.group(1))
            if 0 <= score <= 100:
                candidates.append(score)
    if candidates:
        from collections import Counter
        counts = Counter(candidates)
        return counts.most_common(1)[0][0]
    return 50


def wrap_sections(html_content):
    parts = re.split(r'(?=<h2)', html_content)
    wrapped = ""
    for part in parts:
        if part.strip():
            wrapped += f'<div class="section">{part}</div>\n'
    return wrapped


def get_gmail_service():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)


def send_report(html_content, score=None, charts=None):
    if score is None:
        score = extract_score(html_content)

    score_color = "#2ecc71" if score >= 70 else "#f39c12" if score >= 50 else "#e74c3c"
    date_str = datetime.now().strftime("%A, %B %d %Y")
    sections = wrap_sections(html_content)

    chart_data = charts or {}

    hr_overlay = chart_data.get("hr_overlay", "")
    hr_overlay_section = ""
    if hr_overlay:
        hr_overlay_section = (
            '<div class="chart-title">Heart Rate vs Productivity</div>\n'
            + hr_overlay
        )

    full_html = HTML_TEMPLATE.format(
        score=score,
        score_color=score_color,
        date=date_str,
        sections=sections,
        sparkline=chart_data.get("sparkline", ""),
        domain_chart=chart_data.get("domain_chart", ""),
        heatmap=chart_data.get("heatmap", ""),
        timeline=chart_data.get("timeline", ""),
        hr_overlay_section=hr_overlay_section,
    )

    subject = f"\U0001f4ca Productivity Report — {datetime.now().strftime('%b %d')} | Score: {score}/100"

    msg = MIMEMultipart("alternative")
    msg["From"] = GMAIL_ADDRESS
    msg["To"] = GMAIL_ADDRESS
    msg["Subject"] = subject
    msg.attach(MIMEText(full_html, "html"))

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()

    service = get_gmail_service()
    result = service.users().messages().send(userId="me", body={"raw": raw}).execute()
    logger.info(f"Email sent. Message ID: {result.get('id')}")
    return score


def send_weekly_report(html_content, avg_score, sparkline_html="", domain_chart_html=""):
    score_color = "#2ecc71" if avg_score >= 70 else "#f39c12" if avg_score >= 50 else "#e74c3c"
    date_str = datetime.now().strftime("%A, %B %d %Y")
    sections = wrap_sections(html_content)

    full_html = WEEKLY_TEMPLATE.format(
        score=round(avg_score),
        score_color=score_color,
        date=date_str,
        sections=sections,
        sparkline=sparkline_html,
        domain_chart=domain_chart_html,
    )

    subject = f"\U0001f4c8 Weekly Digest — {datetime.now().strftime('%b %d')} | Avg Score: {round(avg_score)}/100"

    msg = MIMEMultipart("alternative")
    msg["From"] = GMAIL_ADDRESS
    msg["To"] = GMAIL_ADDRESS
    msg["Subject"] = subject
    msg.attach(MIMEText(full_html, "html"))

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()

    service = get_gmail_service()
    result = service.users().messages().send(userId="me", body={"raw": raw}).execute()
    logger.info(f"Weekly digest sent. Message ID: {result.get('id')}")
    return round(avg_score)
