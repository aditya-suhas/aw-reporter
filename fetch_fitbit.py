"""Fitbit health data fetcher using python-fitbit library.

Fetches sleep, activity, and heart rate data for a given date.
Requires FITBIT_CLIENT_ID and FITBIT_CLIENT_SECRET env vars.
First-time use requires browser-based OAuth2 authorization.
"""
import json
import logging
import os

from config import FITBIT_CLIENT_ID, FITBIT_CLIENT_SECRET, FITBIT_TOKEN_FILE

logger = logging.getLogger(__name__)


def _load_tokens():
    """Load saved OAuth2 tokens from disk."""
    if os.path.exists(FITBIT_TOKEN_FILE):
        with open(FITBIT_TOKEN_FILE, "r") as f:
            return json.load(f)
    return None


def _save_tokens(token_dict):
    """Persist OAuth2 tokens to disk."""
    os.makedirs(os.path.dirname(FITBIT_TOKEN_FILE), exist_ok=True)
    with open(FITBIT_TOKEN_FILE, "w") as f:
        json.dump(token_dict, f)
    logger.info("Fitbit tokens saved")


def _get_fitbit_client():
    """Create an authenticated Fitbit API client.

    Uses saved tokens if available, otherwise initiates browser OAuth2 flow.
    Tokens are auto-refreshed when expired.
    """
    import fitbit

    tokens = _load_tokens()

    if tokens and "access_token" in tokens and "refresh_token" in tokens:
        # Try using saved tokens with auto-refresh
        client = fitbit.Fitbit(
            FITBIT_CLIENT_ID,
            FITBIT_CLIENT_SECRET,
            access_token=tokens["access_token"],
            refresh_token=tokens["refresh_token"],
            expires_at=tokens.get("expires_at", 0),
            refresh_cb=lambda tok: _save_tokens(tok),
            system="en_US",
        )
        return client

    # First-time: browser-based OAuth2 flow using built-in HTTP server
    logger.info("No saved Fitbit tokens — starting browser OAuth2 flow...")
    try:
        import threading
        import webbrowser
        from http.server import HTTPServer, BaseHTTPRequestHandler
        from urllib.parse import urlparse, parse_qs

        oauth_client = fitbit.FitbitOauth2Client(FITBIT_CLIENT_ID, FITBIT_CLIENT_SECRET)
        url, _ = oauth_client.authorize_token_url(
            redirect_uri="http://127.0.0.1:8080/",
            scope=["sleep", "heartrate", "activity", "profile", "settings",
                   "oxygen_saturation", "respiratory_rate", "temperature"],
        )

        auth_code = [None]

        class CallbackHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                query = parse_qs(urlparse(self.path).query)
                auth_code[0] = query.get("code", [None])[0]
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<h1>Fitbit authorized! You can close this tab.</h1>")

            def log_message(self, format, *args):
                pass  # suppress server logs

        server = HTTPServer(("127.0.0.1", 8080), CallbackHandler)
        logger.info("Opening browser for Fitbit authorization...")
        webbrowser.open(url)

        # Wait for the callback
        server.handle_request()
        server.server_close()

        if not auth_code[0]:
            raise RuntimeError("No authorization code received from Fitbit")

        token = oauth_client.fetch_access_token(auth_code[0], redirect_uri="http://127.0.0.1:8080/")
        token_dict = {
            "access_token": token["access_token"],
            "refresh_token": token["refresh_token"],
            "expires_at": token.get("expires_at", 0),
        }
        _save_tokens(token_dict)

        client = fitbit.Fitbit(
            FITBIT_CLIENT_ID,
            FITBIT_CLIENT_SECRET,
            access_token=token_dict["access_token"],
            refresh_token=token_dict["refresh_token"],
            expires_at=token_dict["expires_at"],
            refresh_cb=lambda tok: _save_tokens(tok),
            system="en_US",
        )
        return client
    except Exception as e:
        logger.error(f"Fitbit OAuth2 flow failed: {e}")
        raise


def fetch_sleep(client, date_str):
    """Fetch sleep data for a given date.

    Returns dict with sleep metrics or empty dict on failure.
    """
    try:
        sleep_data = client.sleep(date=date_str)
        summary = sleep_data.get("summary", {})
        stages = summary.get("stages", {})

        # Get main sleep log if available
        sleep_logs = sleep_data.get("sleep", [])
        main_sleep = None
        for log in sleep_logs:
            if log.get("isMainSleep"):
                main_sleep = log
                break

        result = {
            "sleep_minutes": summary.get("totalMinutesAsleep", 0),
            "sleep_efficiency": main_sleep.get("efficiency", 0) if main_sleep else 0,
            "deep_sleep_minutes": stages.get("deep", 0),
            "rem_sleep_minutes": stages.get("rem", 0),
            "light_sleep_minutes": stages.get("light", 0),
            "wake_minutes": stages.get("wake", 0),
            "bedtime": main_sleep.get("startTime", "") if main_sleep else "",
            "wake_time": main_sleep.get("endTime", "") if main_sleep else "",
        }
        logger.info(f"Sleep: {result['sleep_minutes']}min, efficiency: {result['sleep_efficiency']}%")
        return result
    except Exception as e:
        logger.warning(f"Failed to fetch sleep data: {e}")
        return {}


def fetch_activity(client, date_str):
    """Fetch activity/steps data for a given date.

    Returns dict with activity metrics or empty dict on failure.
    """
    try:
        activity_data = client.activities(date=date_str)
        summary = activity_data.get("summary", {})
        distances = summary.get("distances", [])
        total_distance = 0
        for d in distances:
            if d.get("activity") == "total":
                total_distance = d.get("distance", 0)
                break

        result = {
            "steps": summary.get("steps", 0),
            "calories": summary.get("caloriesOut", 0),
            "active_minutes": (summary.get("fairlyActiveMinutes", 0) +
                               summary.get("veryActiveMinutes", 0)),
            "lightly_active_minutes": summary.get("lightlyActiveMinutes", 0),
            "sedentary_minutes": summary.get("sedentaryMinutes", 0),
            "distance_km": round(total_distance, 2),
        }
        logger.info(f"Activity: {result['steps']} steps, {result['active_minutes']}min active")
        return result
    except Exception as e:
        logger.warning(f"Failed to fetch activity data: {e}")
        return {}


def fetch_heart_rate(client, date_str):
    """Fetch heart rate data for a given date.

    Returns dict with HR metrics or empty dict on failure.
    """
    try:
        hr_data = client.intraday_time_series("activities/heart", base_date=date_str, detail_level="1min")
        hr_value = hr_data.get("activities-heart", [{}])[0].get("value", {})
        resting_hr = hr_value.get("restingHeartRate", 0)

        # Heart rate zones
        zones = {}
        for zone in hr_value.get("heartRateZones", []):
            zones[zone.get("name", "unknown")] = {
                "minutes": zone.get("minutes", 0),
                "calories": round(zone.get("caloriesOut", 0), 1),
            }

        # Intraday hourly averages
        intraday = hr_data.get("activities-heart-intraday", {}).get("dataset", [])
        hourly_hr = {}
        hourly_counts = {}
        for point in intraday:
            time_str = point.get("time", "")
            value = point.get("value", 0)
            if time_str and value > 0:
                hour = int(time_str.split(":")[0])
                hourly_hr[hour] = hourly_hr.get(hour, 0) + value
                hourly_counts[hour] = hourly_counts.get(hour, 0) + 1

        hourly_avg = {}
        all_values = []
        for h in hourly_hr:
            avg = round(hourly_hr[h] / hourly_counts[h])
            hourly_avg[h] = avg
            all_values.append(avg)

        result = {
            "resting_hr": resting_hr,
            "hourly_hr": hourly_avg,
            "hr_zones": zones,
            "avg_hr": round(sum(all_values) / len(all_values)) if all_values else 0,
            "max_hr": max(all_values) if all_values else 0,
            "min_hr": min(all_values) if all_values else 0,
        }
        logger.info(f"Heart rate: resting={resting_hr}, avg={result['avg_hr']}")
        return result
    except Exception as e:
        logger.warning(f"Failed to fetch heart rate data: {e}")
        return {}


def fetch_hrv(client, date_str):
    """Fetch Heart Rate Variability data for a given date."""
    try:
        hrv_data = client.make_request(
            f"https://api.fitbit.com/1/user/-/hrv/date/{date_str}.json"
        )
        values = hrv_data.get("hrv", [{}])[0].get("value", {})
        result = {
            "hrv_daily_rmssd": round(values.get("dailyRmssd", 0), 1),
            "hrv_deep_rmssd": round(values.get("deepRmssd", 0), 1),
        }
        logger.info(f"HRV: daily={result['hrv_daily_rmssd']}, deep={result['hrv_deep_rmssd']}")
        return result
    except Exception as e:
        logger.warning(f"Failed to fetch HRV data: {e}")
        return {}


def fetch_spo2(client, date_str):
    """Fetch blood oxygen (SpO2) data for a given date."""
    try:
        spo2_data = client.make_request(
            f"https://api.fitbit.com/1/user/-/spo2/date/{date_str}.json"
        )
        values = spo2_data.get("value", {})
        result = {
            "spo2_avg": round(values.get("avg", 0), 1),
            "spo2_min": round(values.get("min", 0), 1),
            "spo2_max": round(values.get("max", 0), 1),
        }
        logger.info(f"SpO2: avg={result['spo2_avg']}%, range={result['spo2_min']}-{result['spo2_max']}%")
        return result
    except Exception as e:
        logger.warning(f"Failed to fetch SpO2 data: {e}")
        return {}


def fetch_breathing_rate(client, date_str):
    """Fetch breathing rate data for a given date."""
    try:
        br_data = client.make_request(
            f"https://api.fitbit.com/1/user/-/br/date/{date_str}.json"
        )
        values = br_data.get("br", [{}])[0].get("value", {})
        result = {
            "breathing_rate": round(values.get("breathingRate", 0), 1),
        }
        logger.info(f"Breathing rate: {result['breathing_rate']} breaths/min")
        return result
    except Exception as e:
        logger.warning(f"Failed to fetch breathing rate data: {e}")
        return {}


def fetch_skin_temp(client, date_str):
    """Fetch skin temperature variation data for a given date."""
    try:
        temp_data = client.make_request(
            f"https://api.fitbit.com/1/user/-/temp/skin/date/{date_str}.json"
        )
        values = temp_data.get("tempSkin", [{}])[0].get("value", {})
        result = {
            "skin_temp_variation": round(values.get("nightlyRelative", 0), 2),
        }
        logger.info(f"Skin temp variation: {result['skin_temp_variation']}°")
        return result
    except Exception as e:
        logger.warning(f"Failed to fetch skin temp data: {e}")
        return {}


def fetch_fitbit_data(target_date):
    """Main entry point. Fetches all Fitbit data for the given date.

    Args:
        target_date: datetime.date object

    Returns:
        Combined dict of all health metrics, or None on failure.
    """
    try:
        client = _get_fitbit_client()
    except Exception as e:
        logger.error(f"Could not create Fitbit client: {e}")
        return None

    date_str = target_date.strftime("%Y-%m-%d") if hasattr(target_date, 'strftime') else str(target_date)

    sleep = fetch_sleep(client, date_str)
    activity = fetch_activity(client, date_str)
    heart = fetch_heart_rate(client, date_str)
    hrv = fetch_hrv(client, date_str)
    spo2 = fetch_spo2(client, date_str)
    breathing = fetch_breathing_rate(client, date_str)
    skin_temp = fetch_skin_temp(client, date_str)

    if not sleep and not activity and not heart:
        logger.warning("No Fitbit data returned for any category")
        return None

    combined = {}
    combined.update(sleep)
    combined.update(activity)
    combined.update(heart)
    combined.update(hrv)
    combined.update(spo2)
    combined.update(breathing)
    combined.update(skin_temp)
    combined["date"] = date_str

    return combined
