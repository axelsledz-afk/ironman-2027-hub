#!/usr/bin/env python3
"""
IRONMAN Belgium Knokke-Heist 2027 — Lokale Web-App Server (Python 3.12 stdlib)
Voor Axel Sledz — zero external dependencies, 100% privé op Mac + Wi-Fi toegang op gsm.

Functionaliteit:
- Lokale SQLite opslag (plan, check-ins, knie-rehab, activiteiten, wellness)
- Live Intervals.icu API v1 koppeling (sync activiteiten + HRV/RHR/slaap/Body Battery + push workouts -> Garmin)
- Slimme Readiness & Adaptatie-engine (op basis van HRV, RHR, slaap, Body Battery, kniepijn & RPE)
- Contextbewuste 'Vraag je Coach' Q&A-engine (werkt 100% offline/gratis + optionele Gemini API koppeling)
"""

import base64
import hashlib
import hmac
import http.cookies
import json
import mimetypes
import os
import re
import secrets
import socket
import sqlite3
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(APP_DIR, "static")
sys.path.insert(0, APP_DIR)

from plan_generator import DB_PATH, MILESTONES, RACE_DATE, START_MONDAY, generate_all_workouts, init_db

PORT = int(os.environ.get("PORT", os.environ.get("IRONMAN_PORT", "8765")))
INTERVALS_BASE = "https://intervals.icu/api/v1"
APP_PASSWORD = os.environ.get("IRONMAN_PASSWORD", "").strip()
SESSION_SECRET = os.environ.get("IRONMAN_SESSION_SECRET", "").strip() or secrets.token_hex(32)


def _sign_session(val="axel_auth"):
    sig = hmac.new(SESSION_SECRET.encode("utf-8"), val.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{val}.{sig}"


def _verify_session(cookie_header):
    if not APP_PASSWORD:
        return True
    if not cookie_header:
        return False
    c = http.cookies.SimpleCookie()
    try:
        c.load(cookie_header)
    except Exception:
        return False
    morsel = c.get("im_session")
    if not morsel:
        return False
    return hmac.compare_digest(morsel.value, _sign_session("axel_auth"))


LOGIN_HTML = """<!DOCTYPE html>
<html lang="nl"><head><meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Login • IRONMAN Knokke-Heist 2027</title>
<style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#080C14;color:#F1F5F9;font-family:-apple-system,BlinkMacSystemFont,sans-serif}
.box{width:100%;max-width:360px;background:#121B2E;border:1px solid #2E4266;border-radius:16px;padding:28px;box-shadow:0 20px 50px rgba(0,0,0,.5)}
.mark{width:46px;height:46px;border-radius:12px;background:linear-gradient(135deg,#F43F5E,#9F1239);display:grid;place-items:center;font-weight:800;margin-bottom:14px}
h1{font-size:19px;margin:0 0 6px}p{font-size:13px;color:#8295B0;margin:0 0 18px}
input{width:100%;box-sizing:border-box;padding:11px 12px;border-radius:9px;border:1px solid #2E4266;background:#0A101D;color:#fff;font-size:14px;margin-bottom:12px}
button{width:100%;padding:11px;border-radius:9px;border:none;background:#3B82F6;color:#fff;font-weight:700;font-size:14px;cursor:pointer}
.err{color:#FDA4AF;font-size:12.5px;margin-top:8px;min-height:18px}
</style></head><body>
<div class="box"><div class="mark">IM</div><h1>IRONMAN Knokke-Heist 2027</h1>
<p>Privé-toegang voor Axel Sledz. Vul je persoonlijke wachtwoord in.</p>
<form id="f"><input type="password" id="pw" placeholder="Wachtwoord..." autofocus required/>
<button type="submit">Inloggen</button><div class="err" id="err"></div></form></div>
<script>
document.getElementById('f').onsubmit=async(e)=>{e.preventDefault();
const r=await fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:document.getElementById('pw').value})});
if(r.ok){location.href='/';}else{document.getElementById('err').textContent='Onjuist wachtwoord.';}};
</script></body></html>"""


def get_ssl_context():
    """Gebruik geverifieerde macOS/certifi CA-certificaten (fixt python.org macOS SSL default)."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    for ca_path in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
        if os.path.exists(ca_path):
            return ssl.create_default_context(cafile=ca_path)
    return ssl.create_default_context()


# ---------------------------------------------------------------------------
# Database Helpers
# ---------------------------------------------------------------------------
def _ensure_activity_columns(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(activities)").fetchall()}
    if "strength_type" not in cols:
        conn.execute("ALTER TABLE activities ADD COLUMN strength_type TEXT DEFAULT ''")
    if "manual_discipline" not in cols:
        conn.execute("ALTER TABLE activities ADD COLUMN manual_discipline INTEGER DEFAULT 0")
    ci_cols = {r[1] for r in conn.execute("PRAGMA table_info(checkins)").fetchall()}
    if "workout_id" not in ci_cols:
        conn.execute("ALTER TABLE checkins ADD COLUMN workout_id INTEGER")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    _ensure_activity_columns(conn)
    return conn


def get_all_settings(conn):
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    d = {r["key"]: r["value"] for r in rows}
    # Optioneel API-key via environment variable laden bij cloud-deploy (nooit in GitHub!)
    if not (d.get("intervals_api_key") or "").strip() and os.environ.get("INTERVALS_API_KEY"):
        d["intervals_api_key"] = os.environ.get("INTERVALS_API_KEY", "").strip()
    if os.environ.get("INTERVALS_ATHLETE_ID"):
        d["intervals_athlete_id"] = os.environ.get("INTERVALS_ATHLETE_ID", "").strip()
    return d


def get_lan_ip():
    # Op macOS eerst expliciet Wi-Fi (en0 / en1) checken zodat VPN-tunnels geen fout IP geven
    for iface in ("en0", "en1"):
        try:
            ip = subprocess.check_output(["ipconfig", "getifaddr", iface], stderr=subprocess.DEVNULL, text=True).strip()
            if ip and not ip.startswith("127."):
                return ip
        except Exception:
            pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def get_bonjour_host():
    try:
        host = subprocess.check_output(["scutil", "--get", "LocalHostName"], stderr=subprocess.DEVNULL, text=True).strip()
        if host:
            return f"{host}.local"
    except Exception:
        pass
    hn = socket.gethostname()
    return hn if hn.endswith(".local") else f"{hn}.local"


def get_storage_status(conn):
    abs_db = os.path.abspath(DB_PATH)
    db_dir = os.path.dirname(abs_db)
    is_mount = bool(os.path.ismount(db_dir)) if os.path.exists(db_dir) else False
    vol_env = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "").strip()
    is_railway = bool(
        os.environ.get("RAILWAY_ENVIRONMENT")
        or os.environ.get("RAILWAY_PROJECT_ID")
        or os.environ.get("RAILWAY_SERVICE_ID")
    )
    is_cloud = is_railway or db_dir == "/data"
    size_bytes = os.path.getsize(abs_db) if os.path.exists(abs_db) else 0
    checkins_cnt = conn.execute("SELECT COUNT(*) FROM checkins").fetchone()[0]
    wo_total = conn.execute("SELECT COUNT(*) FROM workouts").fetchone()[0]
    wo_modified = conn.execute(
        """SELECT COUNT(*) FROM workouts
           WHERE status != 'planned' OR rpe IS NOT NULL OR knee_pain IS NOT NULL
              OR (session_notes IS NOT NULL AND session_notes != '')"""
    ).fetchone()[0]
    acts_cnt = conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0]
    well_cnt = conn.execute("SELECT COUNT(*) FROM wellness").fetchone()[0]
    settings = get_all_settings(conn)
    last_export_date = (settings.get("last_export_date") or "").strip()
    last_export_at = (settings.get("last_export_at") or "").strip()
    today_iso = date.today().isoformat()
    is_sunday = date.today().weekday() == 6
    return {
        "db_path": abs_db,
        "db_dir": db_dir,
        "db_dir_is_mount": is_mount,
        "railway_volume_mount_path": vol_env,
        "is_railway": is_railway,
        "is_cloud": is_cloud,
        "db_size_kb": round(size_bytes / 1024.0, 1),
        "checkins_count": checkins_cnt,
        "workouts_count": wo_total,
        "workouts_modified_count": wo_modified,
        "activities_count": acts_cnt,
        "wellness_count": well_cnt,
        "last_export_date": last_export_date,
        "last_export_at": last_export_at,
        "is_sunday": is_sunday,
        "is_sunday_export_due": is_sunday and last_export_date != today_iso,
    }


def build_backup_payload(conn):
    """Bouwt een schone, herstelbare JSON-backup zonder geheime API-keys of zware raw_json."""
    secret_keys = {"intervals_api_key", "gemini_api_key"}
    settings_rows = conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
    safe_settings = {r["key"]: r["value"] for r in settings_rows if r["key"] not in secret_keys}

    checkins = [dict(r) for r in conn.execute("SELECT * FROM checkins ORDER BY date").fetchall()]
    workouts = [dict(r) for r in conn.execute("SELECT * FROM workouts ORDER BY date, id").fetchall()]
    activities = [dict(r) for r in conn.execute("SELECT * FROM activities ORDER BY date, start_time").fetchall()]
    wellness = [
        dict(r) for r in conn.execute(
            """SELECT date, source, hrv, resting_hr, sleep_secs, sleep_score,
                      body_battery_max, body_battery_min, stress, ctl, atl, tsb,
                      ramp_rate, weight
               FROM wellness ORDER BY date"""
        ).fetchall()
    ]
    rehab_progress = [dict(r) for r in conn.execute("SELECT * FROM rehab_progress").fetchall()]
    coach_undo_log = [dict(r) for r in conn.execute("SELECT * FROM coach_undo_log ORDER BY id DESC LIMIT 30").fetchall()]

    return {
        "schema_version": 1,
        "app": "IRONMAN Knokke-Heist 2027 Training Hub",
        "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "storage": get_storage_status(conn),
        "settings": safe_settings,
        "checkins": checkins,
        "workouts": workouts,
        "activities": activities,
        "wellness": wellness,
        "rehab_progress": rehab_progress,
        "coach_undo_log": coach_undo_log,
    }


def restore_backup_payload(conn, payload):
    """Zet een JSON-backup veilig en atomair terug zonder opgeslagen API-keys te wissen."""
    if not isinstance(payload, dict):
        raise ValueError("Ongeldig backup-bestand (verwacht JSON-object).")
    has_known = any(k in payload for k in ("checkins", "workouts", "activities", "wellness", "rehab_progress", "settings"))
    if not has_known:
        raise ValueError("Dit JSON-bestand lijkt geen IRONMAN backup te zijn.")

    secret_keys = {"intervals_api_key", "gemini_api_key"}
    counts = {"settings": 0, "checkins": 0, "workouts": 0, "activities": 0, "wellness": 0, "rehab_progress": 0}

    try:
        conn.execute("BEGIN")

        if isinstance(payload.get("settings"), dict):
            for k, v in payload["settings"].items():
                if k in secret_keys:
                    continue
                if k is None or v is None:
                    continue
                conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (str(k), str(v)))
                counts["settings"] += 1

        if isinstance(payload.get("checkins"), list):
            for ci in payload["checkins"]:
                if not isinstance(ci, dict) or not ci.get("date"):
                    continue
                conn.execute(
                    """INSERT OR REPLACE INTO checkins
                       (date, rpe, feel, knee_pain_during, knee_pain_24h, sleep_feel, exam_stress, notes, updated_at, workout_id)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        ci["date"], ci.get("rpe"), ci.get("feel"), ci.get("knee_pain_during"),
                        ci.get("knee_pain_24h"), ci.get("sleep_feel"), ci.get("exam_stress"),
                        ci.get("notes", ""), ci.get("updated_at") or datetime.now().isoformat(),
                        ci.get("workout_id"),
                    )
                )
                counts["checkins"] += 1

        if isinstance(payload.get("workouts"), list) and len(payload["workouts"]) > 0:
            conn.execute("DELETE FROM workouts")
            for wo in payload["workouts"]:
                if not isinstance(wo, dict) or not wo.get("date"):
                    continue
                conn.execute(
                    """INSERT OR REPLACE INTO workouts
                       (id, external_id, week_num, date, day_of_week, discipline, title, duration_min,
                        distance_km, zone_target, blocks, coaching_note, intervals_desc,
                        is_key, knee_flag, carbs_g_hr, status, actual_duration_min, actual_distance_km,
                        rpe, knee_pain, session_notes, intervals_event_id)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        wo.get("id"), wo.get("external_id"), wo.get("week_num"), wo["date"],
                        wo.get("day_of_week"), wo.get("discipline", "rest"), wo.get("title", ""),
                        int(wo.get("duration_min") or 0), float(wo.get("distance_km") or 0),
                        wo.get("zone_target", ""), wo.get("blocks", ""), wo.get("coaching_note", ""),
                        wo.get("intervals_desc", ""), int(wo.get("is_key") or 0),
                        int(wo.get("knee_flag") or 0), int(wo.get("carbs_g_hr") or 0),
                        wo.get("status") or "planned", wo.get("actual_duration_min"),
                        wo.get("actual_distance_km"), wo.get("rpe"), wo.get("knee_pain"),
                        wo.get("session_notes"), wo.get("intervals_event_id"),
                    )
                )
                counts["workouts"] += 1

        if isinstance(payload.get("activities"), list):
            for a in payload["activities"]:
                if not isinstance(a, dict) or not a.get("id"):
                    continue
                conn.execute(
                    """INSERT OR REPLACE INTO activities
                       (id, source, date, start_time, discipline, raw_type, name, duration_min,
                        distance_km, avg_hr, max_hr, avg_watts, np_watts, training_load, pace_str,
                        strength_type, manual_discipline)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        a["id"], a.get("source", "backup"), a.get("date", ""), a.get("start_time", ""),
                        a.get("discipline", "other"), a.get("raw_type", ""), a.get("name", ""),
                        a.get("duration_min"), a.get("distance_km"), a.get("avg_hr"), a.get("max_hr"),
                        a.get("avg_watts"), a.get("np_watts"), a.get("training_load"), a.get("pace_str", ""),
                        a.get("strength_type", "") or "", int(a.get("manual_discipline") or 0),
                    )
                )
                counts["activities"] += 1

        if isinstance(payload.get("wellness"), list):
            for w in payload["wellness"]:
                if not isinstance(w, dict) or not w.get("date"):
                    continue
                conn.execute(
                    """INSERT INTO wellness
                       (date, source, hrv, resting_hr, sleep_secs, sleep_score,
                        body_battery_max, body_battery_min, stress, ctl, atl, tsb, ramp_rate, weight, raw_json)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                       ON CONFLICT(date) DO UPDATE SET
                        source=excluded.source,
                        hrv=COALESCE(excluded.hrv, wellness.hrv),
                        resting_hr=COALESCE(excluded.resting_hr, wellness.resting_hr),
                        sleep_secs=COALESCE(excluded.sleep_secs, wellness.sleep_secs),
                        sleep_score=COALESCE(excluded.sleep_score, wellness.sleep_score),
                        body_battery_max=COALESCE(excluded.body_battery_max, wellness.body_battery_max),
                        body_battery_min=COALESCE(excluded.body_battery_min, wellness.body_battery_min),
                        stress=COALESCE(excluded.stress, wellness.stress),
                        ctl=COALESCE(excluded.ctl, wellness.ctl),
                        atl=COALESCE(excluded.atl, wellness.atl),
                        tsb=COALESCE(excluded.tsb, wellness.tsb),
                        ramp_rate=COALESCE(excluded.ramp_rate, wellness.ramp_rate),
                        weight=COALESCE(excluded.weight, wellness.weight)""",
                    (
                        w["date"], w.get("source", "backup"), w.get("hrv"), w.get("resting_hr"),
                        w.get("sleep_secs"), w.get("sleep_score"), w.get("body_battery_max"),
                        w.get("body_battery_min"), w.get("stress"), w.get("ctl"), w.get("atl"),
                        w.get("tsb"), w.get("ramp_rate"), w.get("weight"),
                    )
                )
                counts["wellness"] += 1

        if isinstance(payload.get("rehab_progress"), list):
            for rp in payload["rehab_progress"]:
                if not isinstance(rp, dict) or not rp.get("id") or not rp.get("data_json"):
                    continue
                conn.execute(
                    "INSERT OR REPLACE INTO rehab_progress (id, data_json, updated_at) VALUES (?, ?, ?)",
                    (rp["id"], rp["data_json"], rp.get("updated_at") or datetime.now().isoformat())
                )
                counts["rehab_progress"] += 1

        conn.commit()
        return counts
    except Exception:
        conn.rollback()
        raise


def get_current_week_num(ref_date=None):
    d = ref_date or date.today()
    if d < START_MONDAY:
        return 1
    diff = (d - START_MONDAY).days
    return max(1, min(37, (diff // 7) + 1))


# ---------------------------------------------------------------------------
# Readiness & Slimme Adaptatie-Engine
# ---------------------------------------------------------------------------
def compute_readiness(conn, ref_date=None):
    today = (ref_date or date.today()).isoformat()
    settings = get_all_settings(conn)

    # Laatste 30 dagen wellness (voor HRV & RHR baseline)
    well_rows = [
        dict(r) for r in conn.execute(
            "SELECT * FROM wellness ORDER BY date DESC LIMIT 30"
        ).fetchall()
    ]
    latest_well = None
    if well_rows:
        # Combineer de meest recente niet-lege waarde per metric (zodat bv. na middernacht
        # vóór de nieuwe slaap de echte HRV/slaap van gisteravond netjes getoond wordt!)
        latest_well = dict(well_rows[0])
        for field in ("hrv", "resting_hr", "sleep_secs", "sleep_score",
                      "body_battery_max", "body_battery_min", "ctl", "atl", "tsb", "weight"):
            if latest_well.get(field) is None:
                for wr in well_rows[1:4]:
                    if wr.get(field) is not None:
                        latest_well[field] = wr[field]
                        break

    hrv_vals = [w["hrv"] for w in well_rows if w.get("hrv")]
    rhr_vals = [w["resting_hr"] for w in well_rows if w.get("resting_hr")]
    hrv_baseline = round(sum(hrv_vals) / len(hrv_vals), 1) if hrv_vals else None
    rhr_baseline = round(sum(rhr_vals) / len(rhr_vals), 1) if rhr_vals else float(settings.get("rhr_baseline", 50))

    # Laatste check-in (vandaag of recentste 3 dagen)
    ci_rows = [
        dict(r) for r in conn.execute(
            "SELECT * FROM checkins ORDER BY date DESC LIMIT 7"
        ).fetchall()
    ]
    latest_ci = ci_rows[0] if ci_rows else None

    # Vandaag geplande trainingen
    today_workouts = [
        dict(r) for r in conn.execute(
            "SELECT * FROM workouts WHERE date = ? ORDER BY id", (today,)
        ).fetchall()
    ]

    score = 82
    signals = []
    adaptations = []
    severity = "green"  # green | amber | red

    # 1. HRV analyse
    if latest_well and latest_well.get("hrv") and hrv_baseline:
        hrv = latest_well["hrv"]
        pct_diff = ((hrv - hrv_baseline) / hrv_baseline) * 100.0
        if pct_diff <= -15:
            score -= 22
            signals.append(f"HRV ({hrv:.0f} ms) ligt {abs(pct_diff):.0f}% onder je 30d-baseline ({hrv_baseline:.0f} ms) — verhoogde vermoeidheid/stress.")
            severity = "red"
        elif pct_diff <= -8:
            score -= 10
            signals.append(f"HRV ({hrv:.0f} ms) ligt licht onder baseline ({hrv_baseline:.0f} ms).")
            if severity == "green":
                severity = "amber"
        else:
            score += 5
            signals.append(f"HRV ({hrv:.0f} ms) is sterk t.o.v. baseline ({hrv_baseline:.0f} ms).")

    # 2. Rusthartslag analyse
    if latest_well and latest_well.get("resting_hr") and rhr_baseline:
        rhr = latest_well["resting_hr"]
        diff_rhr = rhr - rhr_baseline
        if diff_rhr >= 5:
            score -= 18
            signals.append(f"Rusthartslag ({rhr:.0f} bpm) is +{diff_rhr:.0f} bpm boven baseline — let op overbelasting of opkomende ziekte.")
            severity = "red"
        elif diff_rhr >= 3:
            score -= 8
            signals.append(f"Rusthartslag ({rhr:.0f} bpm) is licht verhoogd (+{diff_rhr:.0f} bpm).")
            if severity == "green":
                severity = "amber"

    # 3. Slaap & Body Battery
    if latest_well:
        sleep_h = (latest_well.get("sleep_secs") or 0) / 3600.0
        sleep_sc = latest_well.get("sleep_score")
        bb_max = latest_well.get("body_battery_max")
        if sleep_h > 0 and sleep_h < 6.5:
            score -= 14
            signals.append(f"Korte slaap ({sleep_h:.1f}u) — jij hebt 7–8u nodig voor goed herstel.")
            if severity == "green":
                severity = "amber"
        elif sleep_sc and sleep_sc < 60:
            score -= 10
            signals.append(f"Lage slaapscore ({sleep_sc:.0f}/100).")
            if severity == "green":
                severity = "amber"
        if bb_max and bb_max < 55:
            score -= 12
            signals.append(f"Body Battery piek laag ({bb_max:.0f}/100) — onvoldoende opgeladen.")
            if severity == "green":
                severity = "amber"
        tsb = latest_well.get("tsb")
        if tsb is not None and tsb < -25:
            score -= 10
            signals.append(f"Form (TSB {tsb:.0f}) diep negatief — overweeg een extra rust-/hersteldag.")
            if severity == "green":
                severity = "amber"

    # 4. Kniepijn & subjectieve check-in (HOOGSTE PRIORITEIT voor Axel's R-ITBS!)
    knee_during = (latest_ci.get("knee_pain_during") or 0) if latest_ci else 0
    knee_24h = (latest_ci.get("knee_pain_24h") or 0) if latest_ci else 0
    rpe_last = (latest_ci.get("rpe") or 0) if latest_ci else 0
    feel_last = (latest_ci.get("feel") or 3) if latest_ci else 3

    if knee_during >= 5 or knee_24h >= 4:
        score -= 30
        severity = "red"
        signals.append(
            f"KNIE-ALARM: pijn tijdens={knee_during}/10, kniepijn in de ochtend={knee_24h}/10 (boven de veilige 3/10 ITBS-grens!)."
        )
        adaptations.append({
            "action": "knee_offload",
            "title": "Knie ontlasten (ITBS-regel > 3/10)",
            "detail": "Vervang loop- of zware benentraining vandaag door 40' zwemmen (pullbuoy) of 45' superlicht Z1 fietsen (cadans 90+ rpm, <135W) + korte isometrische glute-activatie. Bespreek de reactie met je kinesist."
        })
    elif knee_during >= 3 or knee_24h >= 3:
        score -= 12
        if severity == "green":
            severity = "amber"
        signals.append(
            f"Knie-aandacht: lichte prikkel ({knee_during}/10 tijdens, {knee_24h}/10 in de ochtend) — blijf strikt op hoge cadans en vermijd loop-/heuvelbelasting."
        )
        adaptations.append({
            "action": "reduce_intensity",
            "title": "Intensiteit & volume met 20% temperen",
            "detail": "Houd fietsen strikt op hoge cadans (90+ rpm) zonder zwaar verzet; schuif eventuele loopprikkel 48u op tot ochtendstijfheid <= 2/10 is."
        })

    if rpe_last >= 9 or feel_last <= 2:
        score -= 12
        if severity == "green":
            severity = "amber"
        signals.append("Subjectief gevoel/vermoeidheid hoog — lichaam vraagt om een lichtere dag.")

    # Algemeen adaptatievoorstel als er nog geen specifiek voorstel staat
    if severity == "red" and not adaptations:
        adaptations.append({
            "action": "recovery_swap",
            "title": "Schakel over op Herstelmodus vandaag",
            "detail": "Zet geplande intensiteit om naar 40' rustig Z1 fietsen (<135W) of loszwemmen (1.500m pullbuoy), of neem een volledige rustdag + 8u slaap."
        })
    elif severity == "amber" and not adaptations:
        adaptations.append({
            "action": "reduce_intensity",
            "title": "Training 20% inkorten of naar Z2 terugbrengen",
            "detail": "Voer de training uit maar schrap de zwaarste blokken: blijf comfortabel in Z2 (HR < 145 bpm) en luister naar je benen."
        })
    elif severity == "green":
        if not signals:
            signals.append("Geen verhoogde vermoeidheids- of pijnsignalen gedetecteerd. Sync Intervals.icu voor live HRV/RHR/slaap-analyse!")
        adaptations.append({
            "action": "proceed",
            "title": "Groen licht — voer het schema uit zoals gepland",
            "detail": "Blijf bij fietsen op soepele cadans (88–95 rpm), houd kniepijn bij kine-oefeningen <= 3/10 en vergeet je snelle check-in achteraf niet."
        })

    score = max(15, min(100, int(round(score))))
    label_map = {
        "green": "Groen • Klaar om te bouwen",
        "amber": "Oranje • Slim bijsturen",
        "red": "Rood • Beschermen & herstellen",
    }

    return {
        "date": today,
        "score": score,
        "severity": severity,
        "label": label_map[severity],
        "signals": signals,
        "adaptations": adaptations,
        "latest_wellness": latest_well,
        "hrv_baseline": hrv_baseline,
        "rhr_baseline": rhr_baseline,
        "latest_checkin": latest_ci,
        "today_workouts": today_workouts,
    }


def reset_week_to_original(conn, w_num):
    """Herstelt een week exact naar de originele workouts uit plan_generator en her-koppelt voltooide activiteiten."""
    wk = conn.execute("SELECT * FROM weeks WHERE week_num=?", (w_num,)).fetchone()
    if not wk:
        raise ValueError(f"Week {w_num} niet gevonden.")
    orig_sessions = [s for s in generate_all_workouts() if s["week_num"] == w_num]
    conn.execute("DELETE FROM workouts WHERE week_num=?", (w_num,))
    for s in orig_sessions:
        conn.execute(
            """INSERT INTO workouts
               (external_id, week_num, date, day_of_week, discipline, title, duration_min,
                distance_km, zone_target, blocks, coaching_note, intervals_desc,
                is_key, knee_flag, carbs_g_hr, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned')""",
            (s["external_id"], s["week_num"], s["date"], s["day_of_week"], s["discipline"],
             s["title"], s["duration_min"], s["distance_km"], s["zone_target"], s["blocks"],
             s["coaching_note"], s["intervals_desc"], s["is_key"], s["knee_flag"], s["carbs_g_hr"])
        )
    # Re-match eventuele echte voltooide activiteiten in die week
    acts = conn.execute(
        "SELECT date, discipline, duration_min, distance_km FROM activities WHERE date >= ? AND date <= ? ORDER BY date, start_time",
        (wk["start_date"], wk["end_date"])
    ).fetchall()
    for a in acts:
        match = conn.execute(
            "SELECT id FROM workouts WHERE week_num=? AND date=? AND discipline=? AND status='planned' ORDER BY id LIMIT 1",
            (w_num, a["date"], a["discipline"])
        ).fetchone()
        if match:
            conn.execute(
                "UPDATE workouts SET status='completed', actual_duration_min=?, actual_distance_km=? WHERE id=?",
                (int(round(a["duration_min"] or 0)), round(a["distance_km"] or 0, 2), match["id"])
            )
    conn.commit()
    return len(orig_sessions)


def apply_smart_week_mode(conn, w_num, mode):
    """
    Past een slimme weekmodus idempotent toe: start ALTIJD vanuit de originele week
    zodat modi nooit op elkaar stapelen en duur/titel/intervals_desc altijd 100% kloppen.
    """
    if mode == "reset":
        n = reset_week_to_original(conn, w_num)
        return n, f"Week {w_num} volledig hersteld naar het originele schema ({n} sessies)."

    # Eerst schoon resetten naar originele week zodat modi nooit stapelen!
    reset_week_to_original(conn, w_num)
    wk = dict(conn.execute("SELECT * FROM weeks WHERE week_num=?", (w_num,)).fetchone())
    rows = [dict(r) for r in conn.execute("SELECT * FROM workouts WHERE week_num=? ORDER BY date, id", (w_num,)).fetchall()]
    r2r_stage = int(wk.get("r2r_stage") or 0)
    changed = 0

    if mode == "vacation_no_bike":
        swim_count = sum(1 for r in rows if r["discipline"] == "swim")
        for wo in rows:
            if wo["discipline"] != "bike":
                continue
            if swim_count < 4:
                conn.execute(
                    """UPDATE workouts SET discipline='swim',
                       title='Vakantie (geen fiets): Duurzwem / Open Water (50m)',
                       duration_min=50, distance_km=2.4, zone_target='1:57–2:00/100m • Z2',
                       blocks='• Vakantiemodus zonder fiets: aerobe motor onderhouden in het water.\n• 400m los • 1.600m steady crawl/pullbuoy • 400m los',
                       coaching_note='[Vakantiemodus] Fietsrit slim omgezet naar extra aerobe zwemsessie.',
                       intervals_desc='- 400m 75% Pace\n- 1600m 96% Pace\n- 400m 75% Pace',
                       carbs_g_hr=0, status='adjusted' WHERE id=?""",
                    (wo["id"],)
                )
                swim_count += 1
            elif r2r_stage >= 1:
                conn.execute(
                    """UPDATE workouts SET discipline='run',
                       title='Vakantie (geen fiets): Knie-veilige Duurloop Z2 (40m)',
                       duration_min=40, distance_km=6.5, zone_target='HR < 145 bpm • Cadans 178+',
                       blocks='• Vakantiemodus zonder fiets: rustig vlak lopen (alleen bij kniepijn <= 2/10, anders vervangen door stevige wandeling!).',
                       coaching_note='[Vakantiemodus] Fietsrit omgezet naar rustige Z2 loop/wandel.',
                       intervals_desc='- 40m 66-72% HR',
                       carbs_g_hr=0, knee_flag=1, status='adjusted' WHERE id=?""",
                    (wo["id"],)
                )
            else:
                conn.execute(
                    """UPDATE workouts SET discipline='rest',
                       title='Vakantie (geen fiets): Stevige Wandeling & Mobiliteit (45m)',
                       duration_min=45, distance_km=4.0, zone_target='Actief herstel • Pijnvrij',
                       blocks='• 45 min stevig wandelen + 10 min heup-/glute-activatie met elastiek.',
                       coaching_note='[Vakantiemodus] Extra fietsrit omgezet naar actief herstel (R2R Stage 0: nog geen loopbelasting).',
                       intervals_desc='', carbs_g_hr=0, status='adjusted' WHERE id=?""",
                    (wo["id"],)
                )
            changed += 1
        msg = f"Vakantiemodus (zonder fiets) toegepast op {changed} fietssessie(s) in Week {w_num}."

    elif mode == "exam_light":
        for wo in rows:
            if wo["discipline"] in ("rest", "race"):
                continue
            orig_dur = wo["duration_min"]
            new_dur = max(30, min(60, int(round(orig_dur * 0.65))))
            ratio = new_dur / max(orig_dur, 1)
            new_dist = round((wo["distance_km"] or 0) * ratio, 1)
            new_title = f"[Blok -35%] {wo['title']}"
            new_iv = wo["intervals_desc"]
            if wo["discipline"] == "bike":
                new_iv = f"- 10m 55-62%\n- {max(15, new_dur-15)}m 64-72%\n- 5m 50%"
            elif wo["discipline"] == "run":
                new_iv = f"- {new_dur}m 66-72% HR"
            conn.execute(
                """UPDATE workouts SET title=?, duration_min=?, distance_km=?,
                   coaching_note=?, intervals_desc=?, status='adjusted' WHERE id=?""",
                (
                    new_title, new_dur, new_dist,
                    f"[Examenmodus: compact ingekort naar {new_dur} min voor studietijd & slaap] {wo['coaching_note']}",
                    new_iv, wo["id"]
                )
            )
            changed += 1
        msg = f"Examenmodus toegepast op {changed} sessie(s) in Week {w_num} (compact op max 30–60 min)."

    elif mode == "knee_protect":
        for wo in rows:
            if wo["discipline"] == "run":
                conn.execute(
                    """UPDATE workouts SET discipline='bike',
                       title='Knie-bescherming: Z1 Cadansrit (45m)',
                       duration_min=45, distance_km=20.0, zone_target='125–145W • Cadans 90+ rpm',
                       blocks='• Loopsessie vervangen ter bescherming van de rechterknie (ITBS).\n• 45 min superlicht fietsen op hoge cadans (90+ rpm, nul kracht op pedalen!).',
                       coaching_note='[Knie-bescherming] Geen schokbelasting tot pijn tijdens & 24u later <= 2/10 is.',
                       intervals_desc='- 45m 54-62%', knee_flag=1, status='adjusted' WHERE id=?""",
                    (wo["id"],)
                )
                changed += 1
            elif wo["discipline"] == "bike" and (wo["duration_min"] > 75 or "sweet spot" in wo["title"].lower() or "tempo" in wo["title"].lower()):
                new_dur = min(60, wo["duration_min"])
                conn.execute(
                    """UPDATE workouts SET title=?, duration_min=?, distance_km=?,
                       zone_target='125–145W (Z1–laag Z2) • 90+ rpm • Knie-veilig',
                       blocks='• Knie-ontlasting: intensiteit/duur verlaagd.\n• Blijf strikt op lichte versnelling (90–95 rpm) zonder zwaar te duwen; stop bij pijn > 2/10.',
                       coaching_note='[Knie-bescherming] Zware wattages tijdelijk omgezet naar soepele cadans.',
                       intervals_desc=?, knee_flag=1, status='adjusted' WHERE id=?""",
                    (f"Knie-veilige Fiets Z1–Z2 ({new_dur}')", new_dur, round(new_dur * 0.44, 1), f"- {new_dur}m 55-63%", wo["id"])
                )
                changed += 1
            elif wo["discipline"] == "strength":
                conn.execute(
                    """UPDATE workouts SET title='Knie-ontlasting: Isometrisch & Glute-Band (30m)',
                       duration_min=30, zone_target='Pijn <= 2/10 • Geen diepe squats',
                       blocks='• Clamshells & Monster Walks met elastiek (3×15/zijde)\n• Isometrische Wall Sit / Spanish Squat op comfortabele hoek (3×40s — pijnstillend!)\n• Glute Bridges 3×15 + Side Plank 3×30s + Bovenrug (Rows/Push-ups)',
                       coaching_note='[Knie-bescherming] Dynamische belasting tijdelijk vervangen door pijnstillende isometrische activatie.',
                       knee_flag=1, status='adjusted' WHERE id=?""",
                    (wo["id"],)
                )
                changed += 1
        msg = f"Knie-bescherming toegepast op {changed} sessie(s) in Week {w_num} (loop → Z1 fiets, kracht → isometrisch)."
    else:
        raise ValueError(f"Onbekende weekmodus: {mode}")

    conn.commit()
    return changed, msg


# ---------------------------------------------------------------------------
# Intervals.icu API v1 Client
# ---------------------------------------------------------------------------
def intervals_request(method, path, athlete_id, api_key, payload=None, query=None):
    if not api_key:
        raise ValueError("Vul eerst je Intervals.icu API-key in onder Instellingen.")
    aid = (athlete_id or "0").strip() or "0"
    url = f"{INTERVALS_BASE}/athlete/{urllib.parse.quote(aid)}{path}"
    if query:
        url += "?" + urllib.parse.urlencode(query)

    token = base64.b64encode(f"API_KEY:{api_key.strip()}".encode("utf-8")).decode("ascii")
    headers = {
        "Authorization": f"Basic {token}",
        "Accept": "application/json",
        "User-Agent": "IRONMAN-KnokkeHeist-2027-App/1.0",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25, context=get_ssl_context()) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Intervals.icu HTTP {e.code}: {body[:260]}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Geen verbinding met Intervals.icu: {e.reason}")


def _extract_body_battery(w_obj):
    bb_max = None
    bb_min = None
    for k, v in w_obj.items():
        if v is None:
            continue
        kl = k.lower()
        if "bodybattery" in kl or "body_battery" in kl:
            try:
                fv = float(v)
            except Exception:
                continue
            if "min" in kl or "low" in kl:
                bb_min = fv
            elif "max" in kl or "high" in kl:
                bb_max = fv
            elif bb_max is None:
                bb_max = fv
    return bb_max, bb_min


def sync_from_intervals(conn):
    settings = get_all_settings(conn)
    aid = settings.get("intervals_athlete_id", "i857384")
    key = settings.get("intervals_api_key", "")

    today = date.today()
    oldest_act = (today - timedelta(days=365)).isoformat()
    oldest_well = (today - timedelta(days=180)).isoformat()
    newest = today.isoformat()

    # 1. Athlete profiel (optioneel zones ophalen)
    profile = intervals_request("GET", "", aid, key)

    # 2. Wellness ophalen
    well_data = intervals_request("GET", "/wellness", aid, key, query={"oldest": oldest_well, "newest": newest})
    w_count = 0
    if isinstance(well_data, list):
        for w in well_data:
            d = w.get("id")
            if not d:
                continue
            bb_max, bb_min = _extract_body_battery(w)
            ctl = w.get("ctl")
            atl = w.get("atl")
            tsb = (ctl - atl) if (ctl is not None and atl is not None) else None
            conn.execute(
                """INSERT INTO wellness
                   (date, source, hrv, resting_hr, sleep_secs, sleep_score,
                    body_battery_max, body_battery_min, stress, ctl, atl, tsb, ramp_rate, weight, raw_json)
                   VALUES (?, 'intervals', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(date) DO UPDATE SET
                    source='intervals',
                    hrv=COALESCE(excluded.hrv, wellness.hrv),
                    resting_hr=COALESCE(excluded.resting_hr, wellness.resting_hr),
                    sleep_secs=COALESCE(excluded.sleep_secs, wellness.sleep_secs),
                    sleep_score=COALESCE(excluded.sleep_score, wellness.sleep_score),
                    body_battery_max=COALESCE(excluded.body_battery_max, wellness.body_battery_max),
                    body_battery_min=COALESCE(excluded.body_battery_min, wellness.body_battery_min),
                    stress=COALESCE(excluded.stress, wellness.stress),
                    ctl=COALESCE(excluded.ctl, wellness.ctl),
                    atl=COALESCE(excluded.atl, wellness.atl),
                    tsb=COALESCE(excluded.tsb, wellness.tsb),
                    ramp_rate=COALESCE(excluded.ramp_rate, wellness.ramp_rate),
                    weight=COALESCE(excluded.weight, wellness.weight),
                    raw_json=excluded.raw_json""",
                (
                    d, w.get("hrv"), w.get("restingHR"), w.get("sleepSecs"), w.get("sleepScore"),
                    bb_max, bb_min, w.get("stress"), ctl, atl, tsb, w.get("rampRate"),
                    w.get("weight"), json.dumps(w)
                )
            )
            w_count += 1

    # 3. Activiteiten ophalen
    act_data = intervals_request("GET", "/activities", aid, key, query={"oldest": oldest_act, "newest": newest})
    a_count = 0
    if isinstance(act_data, list):
        for a in act_data:
            act_id = str(a.get("id") or "")
            if not act_id:
                continue
            start_local = a.get("start_date_local") or ""
            d = start_local[:10]
            raw_type = a.get("type") or "Other"
            tl = raw_type.lower()
            act_name = a.get("name") or raw_type
            strength_type = ""
            if "ride" in tl or "cycl" in tl:
                disc = "bike"
            elif "swim" in tl:
                disc = "swim"
            elif "run" in tl:
                disc = "run"
            elif "weight" in tl or "strength" in tl or "workout" in tl:
                nl = act_name.lower()
                if any(k in nl for k in ("upper", "chest", "back", "shoulder", "arm", "boven", "borst", "rug", "schouder")):
                    disc = "upper"
                    strength_type = "upper"
                elif any(k in nl for k in ("leg", "been", "benen", "kine", "glute", "hamstring", "core", "onder")):
                    disc = "strength"
                    strength_type = "legs_core"
                else:
                    disc = "strength"
                    strength_type = ""
            else:
                disc = "other"

            moving_s = float(a.get("moving_time") or a.get("elapsed_time") or 0)
            dist_m = float(a.get("distance") or 0)
            pace_str = ""
            if disc == "swim" and dist_m > 0 and moving_s > 0:
                s100 = moving_s / (dist_m / 100.0)
                pace_str = f"{int(s100//60)}:{int(s100%60):02d}/100m"
            elif disc == "run" and dist_m > 0 and moving_s > 0:
                skm = moving_s / (dist_m / 1000.0)
                pace_str = f"{int(skm//60)}:{int(skm%60):02d}/km"
            elif disc == "bike" and moving_s > 0 and dist_m > 0:
                pace_str = f"{(dist_m/1000.0)/(moving_s/3600.0):.1f} km/u"

            conn.execute(
                """INSERT INTO activities
                   (id, source, date, start_time, discipline, raw_type, name, duration_min,
                    distance_km, avg_hr, max_hr, avg_watts, np_watts, training_load, pace_str,
                    strength_type, manual_discipline)
                   VALUES (?, 'intervals', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                   ON CONFLICT(id) DO UPDATE SET
                    duration_min=excluded.duration_min,
                    distance_km=excluded.distance_km,
                    avg_hr=excluded.avg_hr,
                    max_hr=excluded.max_hr,
                    avg_watts=excluded.avg_watts,
                    np_watts=excluded.np_watts,
                    training_load=excluded.training_load,
                    pace_str=excluded.pace_str,
                    discipline=CASE WHEN activities.manual_discipline=1 THEN activities.discipline ELSE excluded.discipline END,
                    strength_type=CASE WHEN activities.manual_discipline=1 THEN activities.strength_type ELSE excluded.strength_type END""",
                (
                    f"icu_{act_id}", d, start_local, disc, raw_type,
                    act_name, round(moving_s / 60.0, 1),
                    round(dist_m / 1000.0, 2), a.get("average_heartrate"),
                    a.get("max_heartrate"), a.get("icu_average_watts") or a.get("average_watts"),
                    a.get("icu_weighted_avg_watts"), a.get("icu_training_load"), pace_str,
                    strength_type
                )
            )
            a_count += 1

            # Auto-koppel voltooide activiteit aan geplande workout op dezelfde dag & discipline
            if d >= START_MONDAY.isoformat():
                match = conn.execute(
                    """SELECT id FROM workouts
                       WHERE date = ? AND discipline = ? AND status = 'planned'
                       ORDER BY id LIMIT 1""",
                    (d, disc)
                ).fetchone()
                if match:
                    conn.execute(
                        """UPDATE workouts
                           SET status='completed', actual_duration_min=?, actual_distance_km=?
                           WHERE id=?""",
                        (int(round(moving_s / 60.0)), round(dist_m / 1000.0, 2), match["id"])
                    )

    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M")
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('intervals_last_sync', ?)", (now_iso,))
    conn.commit()
    return {
        "ok": True,
        "athlete_name": profile.get("name") or settings.get("athlete_name"),
        "wellness_synced": w_count,
        "activities_synced": a_count,
        "last_sync": now_iso,
    }


def _workout_to_intervals_event(wo):
    disc = wo["discipline"]
    type_map = {"bike": "Ride", "swim": "Swim", "run": "Run", "strength": "WeightTraining", "upper": "WeightTraining"}
    if disc not in type_map:
        return None
    desc = (wo["intervals_desc"] or "").strip()
    if not desc:
        if disc == "bike":
            desc = f"- {wo['duration_min']}m 65-72%"
        elif disc == "run":
            desc = f"- {wo['duration_min']}m 66-73% HR"
        elif disc == "swim":
            dist_m = int((wo["distance_km"] or 2.0) * 1000)
            desc = f"- {dist_m}m 95% Pace"
        else:
            desc = wo["blocks"] or wo["title"]
    full_desc = f"{desc}\n\n[Coach] {wo['coaching_note'] or ''}".strip()
    return {
        "category": "WORKOUT",
        "start_date_local": f"{wo['date']}T09:00:00",
        "type": type_map[disc],
        "name": wo["title"],
        "description": full_desc,
        "external_id": wo["external_id"] or f"im2027_wo_{wo['id']}",
        "moving_time": int(wo["duration_min"]) * 60,
    }


def push_workouts_to_intervals(conn, workouts):
    settings = get_all_settings(conn)
    aid = settings.get("intervals_athlete_id", "i857384")
    key = settings.get("intervals_api_key", "")

    events = []
    wo_ids = []
    for wo in workouts:
        ev = _workout_to_intervals_event(wo)
        if ev:
            events.append(ev)
            wo_ids.append(wo["id"])
    if not events:
        return {"ok": True, "pushed": 0, "message": "Geen zwem/fiets/loop/kracht sessies om te pushen."}

    res = intervals_request("POST", "/events/bulk", aid, key, payload=events, query={"upsert": "true"})
    if isinstance(res, list):
        for idx, created in enumerate(res):
            if idx < len(wo_ids) and isinstance(created, dict) and created.get("id"):
                conn.execute(
                    "UPDATE workouts SET intervals_event_id=? WHERE id=?",
                    (str(created["id"]), wo_ids[idx])
                )
        conn.commit()
    return {
        "ok": True,
        "pushed": len(events),
        "message": f"{len(events)} training(en) gepusht naar Intervals.icu -> synchroniseren automatisch met je Garmin!",
    }


# ---------------------------------------------------------------------------
# Live Schema-Editing Coach Chatbot Engine (Undo-Snapshots + Lokaal NL + Gemini Live Actions)
# ---------------------------------------------------------------------------
NL_DAYS = {
    "maandag": 0, "ma": 0,
    "dinsdag": 1, "di": 1,
    "woensdag": 2, "wo": 2,
    "donderdag": 3, "do": 3,
    "vrijdag": 4, "vr": 4,
    "zaterdag": 5, "za": 5,
    "zondag": 6, "zo": 6,
}

NL_MONTHS = {
    "jan": 1, "januari": 1, "feb": 2, "februari": 2, "mrt": 3, "maart": 3,
    "apr": 4, "april": 4, "mei": 5, "jun": 6, "juni": 6,
    "jul": 7, "juli": 7, "aug": 8, "augustus": 8, "sep": 9, "sept": 9, "september": 9,
    "okt": 10, "oktober": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def save_undo_snapshot(conn, week_nums, summary):
    """Bewaar exacte kopie van alle workouts in de geraakte weken zodat 1-klik Undo altijd werkt."""
    wlist = sorted({int(w) for w in week_nums if 1 <= int(w) <= 37})
    if not wlist:
        return None
    placeholders = ",".join("?" for _ in wlist)
    rows = [dict(r) for r in conn.execute(
        f"SELECT * FROM workouts WHERE week_num IN ({placeholders}) ORDER BY date, id", wlist
    ).fetchall()]
    payload = {"weeks": wlist, "workouts": rows}
    cur = conn.execute(
        "INSERT INTO coach_undo_log (created_at, summary, snapshot_json, undone) VALUES (?, ?, ?, 0)",
        (datetime.now().isoformat(), summary, json.dumps(payload, ensure_ascii=False))
    )
    conn.commit()
    return cur.lastrowid


def undo_coach_change(conn, undo_id):
    row = conn.execute("SELECT * FROM coach_undo_log WHERE id=?", (undo_id,)).fetchone()
    if not row:
        raise ValueError("Undo-snapshot niet gevonden.")
    if row["undone"]:
        return {"ok": True, "message": "Deze aanpassing was al ongedaan gemaakt."}
    snap = json.loads(row["snapshot_json"])
    wlist = snap.get("weeks", [])
    if wlist:
        placeholders = ",".join("?" for _ in wlist)
        conn.execute(f"DELETE FROM workouts WHERE week_num IN ({placeholders})", wlist)
        for wo in snap.get("workouts", []):
            conn.execute(
                """INSERT INTO workouts
                   (id, external_id, week_num, date, day_of_week, discipline, title, duration_min,
                    distance_km, zone_target, blocks, coaching_note, intervals_desc,
                    is_key, knee_flag, carbs_g_hr, status, actual_duration_min, actual_distance_km,
                    rpe, knee_pain, session_notes, intervals_event_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    wo["id"], wo["external_id"], wo["week_num"], wo["date"], wo["day_of_week"],
                    wo["discipline"], wo["title"], wo["duration_min"], wo["distance_km"],
                    wo["zone_target"], wo["blocks"], wo["coaching_note"], wo["intervals_desc"],
                    wo["is_key"], wo["knee_flag"], wo["carbs_g_hr"], wo["status"],
                    wo["actual_duration_min"], wo["actual_distance_km"], wo["rpe"],
                    wo["knee_pain"], wo["session_notes"], wo["intervals_event_id"]
                )
            )
    conn.execute("UPDATE coach_undo_log SET undone=1 WHERE id=?", (undo_id,))
    conn.commit()
    return {"ok": True, "message": f"Aanpassing ongedaan gemaakt ({row['summary']}).", "weeks": wlist}


def _parse_duration_min(text):
    t = text.lower().replace(",", ".")
    # e.g. 1u30, 1u45, 2u
    m = re.search(r"(\d+)\s*u(?:ur)?\s*(\d{1,2})\b", t)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:uur|u)\b", t)
    if m:
        return int(round(float(m.group(1)) * 60))
    m = re.search(r"(\d+)\s*(?:minuten|minuut|min|m|')\b", t)
    if m:
        return int(m.group(1))
    return None


def _parse_discipline(text):
    t = text.lower()
    if any(k in t for k in ["chest", "back", "shoulder", "arms", "upper", "bovenlichaam", "borst", "rug", "schouder", "armen"]):
        return "upper"
    if any(k in t for k in ["kine", "benen", "glute", "hamstring", "kracht", "gym", "fitness"]):
        return "strength"
    if any(k in t for k in ["zwem", "swim", "bad", "open water"]):
        return "swim"
    if any(k in t for k in ["fiets", "zwift", "rit", "bike", "wielren", "polder"]):
        return "bike"
    if any(k in t for k in ["loop", "lopen", "run", "jog", "brick"]):
        return "run"
    if any(k in t for k in ["rust", "vrij", "herstel"]):
        return "rest"
    return None


def _resolve_target_date(text, selected_week=None):
    t = text.lower()
    today = date.today()
    # Explicit ISO date
    m_iso = re.search(r"(202[67]-\d{2}-\d{2})", t)
    if m_iso:
        return date.fromisoformat(m_iso.group(1))
    # Dutch date e.g. "5 jan" or "26 januari"
    m_dm = re.search(r"\b(\d{1,2})\s+(" + "|".join(NL_MONTHS.keys()) + r")\b", t)
    if m_dm:
        day_v = int(m_dm.group(1))
        mon_v = NL_MONTHS[m_dm.group(2)]
        yr = 2026 if mon_v == 12 else 2027
        try:
            return date(yr, mon_v, day_v)
        except ValueError:
            pass
    if "overmorgen" in t:
        return today + timedelta(days=2)
    if "morgen" in t:
        return today + timedelta(days=1)
    if "vandaag" in t:
        return today
    # Named weekday within selected_week (or current/next week)
    base_wk = selected_week or get_current_week_num()
    if "volgende week" in t:
        base_wk = min(37, get_current_week_num() + 1)
    m_wk = re.search(r"\bweek\s*(\d{1,2})\b", t)
    if m_wk:
        base_wk = max(1, min(37, int(m_wk.group(1))))
    wk_mon = START_MONDAY + timedelta(days=(base_wk - 1) * 7)
    for dname, idx in (("maandag", 0), ("dinsdag", 1), ("woensdag", 2), ("donderdag", 3), ("vrijdag", 4), ("zaterdag", 5), ("zondag", 6)):
        if re.search(rf"\b{dname}\b", t):
            return wk_mon + timedelta(days=idx)
    return None


def _week_of_date(d_obj):
    return max(1, min(37, ((d_obj - START_MONDAY).days // 7) + 1))


def _default_workout_template(disc, dur_min, hint_text=""):
    ht = hint_text.lower()
    if disc == "bike":
        dur = dur_min or 75
        return (
            f"Aangepaste Fiets Z2 ({dur}')",
            dur, round(dur * 0.46, 1), "145–165W (Z2) • Cadans 88–95 rpm",
            f"• 10' opwarmen\n• {max(15, dur-20)}' steady Z2 op soepele cadans (knie-vriendelijk)\n• 10' uitfietsen",
            "Toegevoegd/aangepast via jouw Coach Chatbot.",
            f"- 10m 52-60%\n- {max(15, dur-20)}m 64-72%\n- 10m 50%",
            45 if dur >= 75 else 0
        )
    if disc == "swim":
        dur = dur_min or 45
        dist = round((dur / 45.0) * 2.2, 1)
        return (
            f"Aangepaste Zwem ({int(dist*1000)}m • {dur}')",
            dur, dist, "1:56–2:00/100m • Z2",
            f"• 400m los\n• {max(400, int((dist-0.8)*1000))}m steady crawl/pullbuoy @ 1:57/100m\n• 400m uit",
            "Toegevoegd/aangepast via jouw Coach Chatbot.",
            f"- {int(dist*1000)}m 96% Pace",
            0
        )
    if disc == "upper":
        dur = dur_min or 45
        if any(k in ht for k in ["shoulder", "schouder", "arm", "bicep", "tricep"]):
            return (
                "Upper Body B: Shoulders & Arms", dur, 0.0, "RPE 7–8 • Spierbehoud 80 kg",
                "• Dumbbell Overhead Press 4×8–10\n• Lateral Raises 3×12–15 + Rear Delt Flyes 3×15\n• Biceps Curls 3×10–12 + Triceps Pushdowns 3×10–12\n• Rotator cuff elastiek 2×15/zijde",
                "Upper Body B toegevoegd via Coach Chatbot.", "", 0
            )
        return (
            "Upper Body A: Chest & Back", dur, 0.0, "RPE 7–8 • Spierbehoud 80 kg",
            "• Bench Press / DB Press 4×8–10\n• Pull-ups / Lat Pulldown 4×8–10\n• Incline DB Press 3×10 + Seated Cable Row 4×10\n• Face Pulls 3×15 + Core 3×12",
            "Upper Body A toegevoegd via Coach Chatbot.", "", 0
        )
    if disc == "strength":
        dur = dur_min or 40
        return (
            "Kine-Benen & Core (Glutes / Hamstrings / R-Quad)", dur, 0.0, "RPE 6–7 • Knie <= 3/10",
            "• Clamshells & Monster Walks 3×15\n• Single-Leg RDL 3×10 R + 4×10 L\n• Isometrische Wall Sit / Spanish Squat 3×45s\n• Side Plank 3×35s",
            "Kine-kracht toegevoegd via Coach Chatbot.", "", 0
        )
    if disc == "run":
        dur = dur_min or 30
        return (
            f"Knie-veilige Duurloop Z2 ({dur}')", dur, round(dur * 0.165, 1), "HR < 145 bpm • Cadans 178+",
            f"• 5' inlopen • {max(10, dur-10)}' vlak Z2 op hoge cadans • 5' uitlopen\n• Alleen als kniepijn <= 2/10!",
            "Toegevoegd via Coach Chatbot (knie-veilige Z2).", f"- {dur}m 66-72% HR", 0
        )
    return ("Rust & Herstel", 0, 0.0, "Herstel", "• Rust en goed slapen.", "Ingesteld via Coach Chatbot.", "", 0)


def execute_structured_actions(conn, actions, summary_label="Coach-aanpassing"):
    """Voert een lijst gestructureerde DB-acties (van Gemini of de lokale parser) veilig uit met Undo-snapshot."""
    if not actions:
        return None, []
    touched_weeks = set()
    for a in actions:
        if a.get("week_num"):
            touched_weeks.add(int(a["week_num"]))
        if a.get("date"):
            touched_weeks.add(_week_of_date(date.fromisoformat(a["date"])))
        if a.get("to_date"):
            touched_weeks.add(_week_of_date(date.fromisoformat(a["to_date"])))
        if a.get("workout_id"):
            r = conn.execute("SELECT week_num FROM workouts WHERE id=?", (a["workout_id"],)).fetchone()
            if r:
                touched_weeks.add(r["week_num"])
        if a.get("type") == "add_recurring":
            for wn in range(int(a.get("start_week", get_current_week_num())), int(a.get("end_week", 36)) + 1):
                touched_weeks.add(wn)

    undo_id = save_undo_snapshot(conn, touched_weeks, summary_label)
    applied_msgs = []

    for idx, a in enumerate(actions):
        atype = a.get("type")
        if atype == "create_workout":
            dt_obj = date.fromisoformat(a["date"])
            wn = _week_of_date(dt_obj)
            disc = a.get("discipline", "bike")
            dur = int(a.get("duration_min") or 60)
            t_def = _default_workout_template(disc, dur, a.get("title", ""))
            title = a.get("title") or t_def[0]
            dist = float(a.get("distance_km")) if a.get("distance_km") is not None else t_def[2]
            zone = a.get("zone_target") or t_def[3]
            blocks = a.get("blocks") or t_def[4]
            note = a.get("coaching_note") or t_def[5]
            iv = a.get("intervals_desc") if a.get("intervals_desc") is not None else t_def[6]
            carbs = int(a.get("carbs_g_hr") or t_def[7])
            ext_id = f"im2027_coach_{int(datetime.now().timestamp())}_{idx}"
            conn.execute(
                """INSERT INTO workouts
                   (external_id, week_num, date, day_of_week, discipline, title, duration_min,
                    distance_km, zone_target, blocks, coaching_note, intervals_desc,
                    is_key, knee_flag, carbs_g_hr, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'adjusted')""",
                (ext_id, wn, dt_obj.isoformat(), dt_obj.weekday(), disc, title, dur, dist, zone,
                 blocks, note, iv, int(a.get("is_key", 0)), 1 if disc in ("run", "strength") else 0, carbs)
            )
            applied_msgs.append(f"➕ Toegevoegd op {dt_obj.isoformat()} (W{wn}): {title} ({dur}')")

        elif atype == "add_recurring":
            sw = max(1, int(a.get("start_week", get_current_week_num())))
            ew = min(36, int(a.get("end_week", 36)))
            dow = int(a.get("day_of_week", 1))
            disc = a.get("discipline", "upper")
            dur = int(a.get("duration_min") or 45)
            t_def = _default_workout_template(disc, dur, a.get("title", ""))
            title = a.get("title") or t_def[0]
            cnt = 0
            for wn in range(sw, ew + 1):
                if wn == 7:  # Vakantie overslaan
                    continue
                dt_obj = START_MONDAY + timedelta(days=(wn - 1) * 7 + dow)
                ext_id = f"im2027_rec_{wn}_{dow}_{int(datetime.now().timestamp())}_{cnt}"
                conn.execute(
                    """INSERT INTO workouts
                       (external_id, week_num, date, day_of_week, discipline, title, duration_min,
                        distance_km, zone_target, blocks, coaching_note, intervals_desc,
                        is_key, knee_flag, carbs_g_hr, status)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, 'adjusted')""",
                    (ext_id, wn, dt_obj.isoformat(), dow, disc, title, dur, t_def[2],
                     a.get("zone_target") or t_def[3], a.get("blocks") or t_def[4],
                     a.get("coaching_note") or t_def[5], t_def[6],
                     1 if disc in ("run", "strength") else 0, t_def[7])
                )
                cnt += 1
            applied_msgs.append(f"🔁 {cnt}× toegevoegd (W{sw}–W{ew}): {title} ({dur}')")

        elif atype == "update_workout":
            wo_id = int(a["workout_id"])
            row = conn.execute("SELECT * FROM workouts WHERE id=?", (wo_id,)).fetchone()
            if not row:
                continue
            cur = dict(row)
            new_date = a.get("date", cur["date"])
            dt_obj = date.fromisoformat(new_date)
            new_wk = _week_of_date(dt_obj)
            new_disc = a.get("discipline", cur["discipline"])
            new_dur = int(a.get("duration_min", cur["duration_min"]))
            new_title = a.get("title", cur["title"])
            new_dist = float(a.get("distance_km", cur["distance_km"]))
            new_zone = a.get("zone_target", cur["zone_target"])
            new_blocks = a.get("blocks", cur["blocks"])
            new_note = a.get("coaching_note", cur["coaching_note"])
            new_status = a.get("status", "adjusted")
            conn.execute(
                """UPDATE workouts SET week_num=?, date=?, day_of_week=?, discipline=?, title=?,
                   duration_min=?, distance_km=?, zone_target=?, blocks=?, coaching_note=?, status=?
                   WHERE id=?""",
                (new_wk, new_date, dt_obj.weekday(), new_disc, new_title, new_dur, new_dist,
                 new_zone, new_blocks, new_note, new_status, wo_id)
            )
            applied_msgs.append(f"✏️ Bijgewerkt ({new_date}): {new_title} ({new_dur}' • {new_status})")

        elif atype == "move_workout":
            wo_id = int(a["workout_id"])
            row = conn.execute("SELECT * FROM workouts WHERE id=?", (wo_id,)).fetchone()
            if not row:
                continue
            dt_obj = date.fromisoformat(a["to_date"])
            new_wk = _week_of_date(dt_obj)
            conn.execute(
                "UPDATE workouts SET week_num=?, date=?, day_of_week=?, status='adjusted' WHERE id=?",
                (new_wk, dt_obj.isoformat(), dt_obj.weekday(), wo_id)
            )
            applied_msgs.append(f"📅 Verplaatst: {row['title']} ({row['date']} → {dt_obj.isoformat()})")

        elif atype == "delete_workout":
            wo_id = int(a["workout_id"])
            row = conn.execute("SELECT title, date FROM workouts WHERE id=?", (wo_id,)).fetchone()
            if row:
                conn.execute("DELETE FROM workouts WHERE id=?", (wo_id,))
                applied_msgs.append(f"🗑️ Verwijderd ({row['date']}): {row['title']}")

        elif atype == "apply_week_mode":
            wn = int(a["week_num"])
            mode = a["mode"]
            _, msg = apply_smart_week_mode(conn, wn, mode)
            applied_msgs.append(f"⚡ {msg}")

        elif atype == "reset_week":
            wn = int(a["week_num"])
            n = reset_week_to_original(conn, wn)
            applied_msgs.append(f"↩️ Week {wn} hersteld naar originele {n} trainingen")

    conn.commit()
    return undo_id, applied_msgs


def _try_local_schedule_action(conn, question: str, selected_week=None, workout_id=None):
    """
    Herken concrete Nederlandse commando's om het trainingsschema LIVE aan te passen zonder API-key!
    Geeft (reply_text, actions_applied, undo_id) terug, of None als het een gewone coach-vraag is.
    """
    q = question.lower().strip()
    cur_week = selected_week or get_current_week_num()

    # 1. Undo / ongedaan maken
    if any(k in q for k in ["ongedaan", "undo", "terugdraai"]):
        last = conn.execute("SELECT id, summary FROM coach_undo_log WHERE undone=0 ORDER BY id DESC LIMIT 1").fetchone()
        if not last:
            return ("Er is momenteel geen recente Coach-aanpassing om ongedaan te maken.", [], None)
        res = undo_coach_change(conn, last["id"])
        return (f"**✓ {res['message']}**", [res["message"]], None)

    # 2. Reset week
    if any(k in q for k in ["reset week", "herstel week", "originele week", "terug naar origineel", "terugzetten"]):
        m_wk = re.search(r"week\s*(\d{1,2})", q)
        wn = int(m_wk.group(1)) if m_wk else cur_week
        uid, msgs = execute_structured_actions(conn, [{"type": "reset_week", "week_num": wn}], f"Reset Week {wn}")
        return (f"**✓ Week {wn} is teruggezet naar het originele schema!**", msgs, uid)

    # 3. Slimme weekmodi via chat
    if any(k in q for k in ["geen fiets", "zonder fiets", "vakantiemodus"]):
        m_wk = re.search(r"week\s*(\d{1,2})", q)
        wn = int(m_wk.group(1)) if m_wk else (31 if "juli" in q else cur_week)
        uid, msgs = execute_structured_actions(conn, [{"type": "apply_week_mode", "week_num": wn, "mode": "vacation_no_bike"}], f"Vakantiemodus W{wn}")
        return (f"**✓ Vakantiemodus (zonder fiets) toegepast op Week {wn}!**", msgs, uid)

    if any(k in q for k in ["knie-bescherming", "kniebescherming", "knie beschermen", "vervang lopen", "geen lopen deze week"]):
        m_wk = re.search(r"week\s*(\d{1,2})", q)
        wn = int(m_wk.group(1)) if m_wk else cur_week
        uid, msgs = execute_structured_actions(conn, [{"type": "apply_week_mode", "week_num": wn, "mode": "knee_protect"}], f"Knie-bescherming W{wn}")
        return (f"**✓ Knie-bescherming geactiveerd voor Week {wn}!**\nLopen is omgezet naar Z1 fietsen (90+ rpm), intensieve fietsblokken zijn verlicht en Kine-Benen is omgezet naar isometrische ontlasting. Je Upper Body workouts blijven gewoon staan!", msgs, uid)

    if any(k in q for k in ["examenmodus", "week lichter", "deze week lichter", "maak week"]):
        m_wk = re.search(r"week\s*(\d{1,2})", q)
        wn = int(m_wk.group(1)) if m_wk else cur_week
        uid, msgs = execute_structured_actions(conn, [{"type": "apply_week_mode", "week_num": wn, "mode": "exam_light"}], f"Examenmodus W{wn}")
        return (f"**✓ Week {wn} is compacter en lichter gemaakt (max 30–60 min per sessie)!**", msgs, uid)

    # Check of de gebruiker expliciet een aanpassing vraagt (actiewerkwoorden)
    action_verbs = [
        "voeg ", "zet ", "plan ", "verplaats", "schuif ", "kort ", "inkort", "vervang",
        "schrap", "verwijder", "annuleer", "vink ", "voltooid", "maak ", "pas ", "verander", "wissel"
    ]
    if not any(v in q for v in action_verbs):
        return None

    # 4. Verplaatsen: "... van X naar Y"
    if any(k in q for k in ["verplaats", "schuif", "zet door naar"]):
        parts = re.split(r"\bnaar\b", q, maxsplit=1)
        if len(parts) == 2:
            src_date = _resolve_target_date(parts[0], cur_week) or date.today()
            dst_date = _resolve_target_date(parts[1], cur_week)
            if dst_date:
                src_disc = _parse_discipline(parts[0])
                wos = [dict(r) for r in conn.execute("SELECT * FROM workouts WHERE date=? ORDER BY id", (src_date.isoformat(),)).fetchall()]
                if src_disc:
                    wos = [w for w in wos if w["discipline"] == src_disc] or wos
                if not wos:
                    return (f"Ik vond geen geplande training op **{src_date.isoformat()}** om te verplaatsen.", [], None)
                acts = [{"type": "move_workout", "workout_id": w["id"], "to_date": dst_date.isoformat()} for w in wos[:1]]
                uid, msgs = execute_structured_actions(conn, acts, f"Verplaats {wos[0]['title']}")
                return (f"**✓ Gedaan!** Ik heb **{wos[0]['title']}** verplaatst van **{src_date.isoformat()}** naar **{dst_date.isoformat()}**.", msgs, uid)

    # 5. Vervangen door andere discipline
    if "vervang" in q and "door" in q:
        before, after = q.split("door", 1)
        target_date = _resolve_target_date(before, cur_week) or _resolve_target_date(q, cur_week) or date.today()
        src_disc = _parse_discipline(before)
        new_disc = _parse_discipline(after) or "bike"
        new_dur = _parse_duration_min(after) or _parse_duration_min(q)
        wos = [dict(r) for r in conn.execute("SELECT * FROM workouts WHERE date=? ORDER BY id", (target_date.isoformat(),)).fetchall()]
        if src_disc:
            wos = [w for w in wos if w["discipline"] == src_disc] or wos
        t_def = _default_workout_template(new_disc, new_dur or (wos[0]["duration_min"] if wos else 60), after)
        if wos:
            act = {
                "type": "update_workout", "workout_id": wos[0]["id"], "discipline": new_disc,
                "title": t_def[0], "duration_min": t_def[1], "distance_km": t_def[2],
                "zone_target": t_def[3], "blocks": t_def[4], "coaching_note": t_def[5], "status": "adjusted",
            }
        else:
            act = {"type": "create_workout", "date": target_date.isoformat(), "discipline": new_disc, "duration_min": t_def[1], "title": t_def[0]}
        uid, msgs = execute_structured_actions(conn, [act], f"Vervang training op {target_date.isoformat()}")
        return (f"**✓ Schema aangepast op {target_date.isoformat()}!** Ik heb de training vervangen door **{t_def[0]}**.", msgs, uid)

    # 6. Inkorten / duur aanpassen (bv. na slecht slapen!)
    if any(k in q for k in ["kort ", "inkort", "korter", "slecht geslapen", "maak korter"]):
        target_date = _resolve_target_date(q, cur_week) or date.today()
        disc = _parse_discipline(q)
        new_dur = _parse_duration_min(q)
        wos = [dict(r) for r in conn.execute("SELECT * FROM workouts WHERE date=? AND discipline!='rest' ORDER BY id", (target_date.isoformat(),)).fetchall()]
        if disc:
            wos = [w for w in wos if w["discipline"] == disc] or wos
        if not wos:
            return (f"Er staat op **{target_date.isoformat()}** geen actieve training om in te korten.", [], None)
        acts = []
        for w in wos[:1]:
            nd = new_dur if new_dur else max(25, int(round(w["duration_min"] * 0.65)))
            ratio = nd / max(w["duration_min"], 1)
            acts.append({
                "type": "update_workout", "workout_id": w["id"], "duration_min": nd,
                "distance_km": round((w["distance_km"] or 0) * ratio, 1),
                "coaching_note": f"[Ingekort via Coach naar {nd}'] {w['coaching_note']}", "status": "adjusted",
            })
        uid, msgs = execute_structured_actions(conn, acts, f"Kort training in ({target_date.isoformat()})")
        return (f"**✓ Training op {target_date.isoformat()} ingekort naar {acts[0]['duration_min']} min!** Goed dat je naar je herstel/slaap luistert.", msgs, uid)

    # 7. Verwijderen / schrappen
    if any(k in q for k in ["schrap", "verwijder", "annuleer"]):
        target_date = _resolve_target_date(q, cur_week) or date.today()
        disc = _parse_discipline(q)
        wos = [dict(r) for r in conn.execute("SELECT * FROM workouts WHERE date=? ORDER BY id", (target_date.isoformat(),)).fetchall()]
        if disc:
            wos = [w for w in wos if w["discipline"] == disc] or wos
        if not wos:
            return (f"Ik vond geen training op **{target_date.isoformat()}** om te verwijderen.", [], None)
        acts = [{"type": "delete_workout", "workout_id": wos[0]["id"]}]
        uid, msgs = execute_structured_actions(conn, acts, f"Verwijder {wos[0]['title']}")
        return (f"**✓ Verwijderd:** **{wos[0]['title']}** op **{target_date.isoformat()}** is uit je schema gehaald.", msgs, uid)

    # 8. Afvinken / voltooien
    if any(k in q for k in ["vink ", "voltooid", "afgerond", "gedaan"]):
        target_date = _resolve_target_date(q, cur_week) or date.today()
        disc = _parse_discipline(q)
        wos = [dict(r) for r in conn.execute("SELECT * FROM workouts WHERE date=? AND status!='completed' ORDER BY id", (target_date.isoformat(),)).fetchall()]
        if disc:
            wos = [w for w in wos if w["discipline"] == disc] or wos
        if not wos:
            return (f"Alle trainingen op **{target_date.isoformat()}** staan al op voltooid (of er is geen sessie).", [], None)
        acts = [{"type": "update_workout", "workout_id": w["id"], "status": "completed"} for w in wos]
        uid, msgs = execute_structured_actions(conn, acts, f"Afvinken {target_date.isoformat()}")
        return (f"**✓ Mooi gewerkt!** Ik heb {len(acts)} training(en) op **{target_date.isoformat()}** op voltooid gezet.", msgs, uid)

    # 9. Toevoegen (enkelvoudig of elke week)
    if any(k in q for k in ["voeg ", "zet ", "plan "]):
        disc = _parse_discipline(q)
        if disc:
            dur = _parse_duration_min(q)
            if any(k in q for k in ["elke week", "iedere week", "wekelijks"]):
                dow = 1
                for dname, idx in (("maandag", 0), ("dinsdag", 1), ("woensdag", 2), ("donderdag", 3), ("vrijdag", 4), ("zaterdag", 5), ("zondag", 6)):
                    if re.search(rf"\b{dname}\b", q):
                        dow = idx
                        break
                t_def = _default_workout_template(disc, dur, q)
                act = {
                    "type": "add_recurring", "start_week": cur_week, "end_week": 36,
                    "day_of_week": dow, "discipline": disc, "duration_min": t_def[1], "title": t_def[0]
                }
                uid, msgs = execute_structured_actions(conn, [act], f"Wekelijks toevoegen: {t_def[0]}")
                return (f"**✓ Wekelijkse training toegevoegd!** Ik heb **{t_def[0]}** ({t_def[1]}') ingepland van Week {cur_week} t/m Week 36.", msgs, uid)
            else:
                target_date = _resolve_target_date(q, cur_week) or date.today()
                t_def = _default_workout_template(disc, dur, q)
                act = {
                    "type": "create_workout", "date": target_date.isoformat(),
                    "discipline": disc, "duration_min": t_def[1], "title": t_def[0]
                }
                uid, msgs = execute_structured_actions(conn, [act], f"Toevoegen: {t_def[0]}")
                return (f"**✓ Toegevoegd aan je schema!** **{t_def[0]}** staat nu op **{target_date.isoformat()}**.", msgs, uid)

    return None


def answer_coach_question(conn, question: str, workout_id=None, selected_week=None):
    settings = get_all_settings(conn)
    readiness = compute_readiness(conn)
    cur_week = selected_week or get_current_week_num()
    week_row = conn.execute("SELECT * FROM weeks WHERE week_num=?", (cur_week,)).fetchone()
    wo_ctx = None
    if workout_id:
        r = conn.execute("SELECT * FROM workouts WHERE id=?", (workout_id,)).fetchone()
        wo_ctx = dict(r) if r else None

    ftp = int(float(settings.get("bike_ftp", 230)))
    css_s = int(float(settings.get("swim_css_sec", 116)))
    css_str = f"{css_s//60}:{css_s%60:02d}/100m"
    lt1 = int(float(settings.get("lt1_hr", 138)))
    lt2 = int(float(settings.get("lt2_hr", 189)))
    hrmax = int(float(settings.get("hr_max", 204)))

    # 1. Als gebruiker een Gemini API-key instelde: VOLLEDIGE AI-Coach MET LIVE SCHEMA-ACTIES!
    gem_key = (settings.get("gemini_api_key") or "").strip()
    if gem_key:
        try:
            # Geef huidige week + volgende week workouts mee met echte IDs
            wk_wos = [dict(r) for r in conn.execute(
                "SELECT id, week_num, date, discipline, title, duration_min, distance_km, status FROM workouts WHERE week_num IN (?, ?, ?) ORDER BY date, id",
                (cur_week, min(37, cur_week + 1), min(37, cur_week + 2))
            ).fetchall()]
            sys_prompt = (
                f"Je bent de persoonlijke Nederlandse IRONMAN-triatloncoach van Axel Sledz (22j, M, 189.5cm, 80kg). "
                f"Doel: IRONMAN Belgium Knokke-Heist 5 sept 2027 (A: sub-12u, B: gezond & sterk finishen). "
                f"Vandaag is {date.today().isoformat()}, geselecteerde week is W{cur_week}. "
                f"Fysiologie: HRmax {hrmax}, LT1 loop {lt1}, LT2 loop {lt2}, Bike FTP {ftp}W, Swim CSS {css_str}. "
                f"Blessure: Rechterknie ITBS + R-heup/labrum; 2x/wk Kine-Benen (glutes, hamstrings extra L, R-quad) + 2x/wk Upper Body (Chest & Back, Shoulders & Arms). "
                f"Op examendagen wil Axel wél 1-2u fietsen/zwemmen (hij kort zelf in bij slechte slaap). "
                f"Readiness: {readiness['score']}/100 ({readiness['label']}). "
                f"Trainingen W{cur_week}..W{min(37,cur_week+2)}: {json.dumps(wk_wos, ensure_ascii=False)}. "
                f"Specifieke workout context: {json.dumps(wo_ctx, ensure_ascii=False) if wo_ctx else 'geen'}.\n\n"
                f"BELANGRIJK: Je kunt het trainingsschema LIVE aanpassen! Antwoord ALTIJD als puur JSON-object met exact 2 velden:\n"
                f"{{\"reply\": \"Nederlands coach-antwoord (markdown **bold** toegestaan)\", \"actions\": [...]}}\n"
                f"Als Axel GEEN schema-aanpassing vraagt, zet \"actions\": [].\n"
                f"Ondersteunde acties in \"actions\":\n"
                f"- {{\"type\":\"create_workout\",\"date\":\"YYYY-MM-DD\",\"discipline\":\"swim|bike|run|strength|upper|rest\",\"title\":\"...\",\"duration_min\":60,\"distance_km\":0,\"zone_target\":\"...\",\"blocks\":\"...\",\"coaching_note\":\"...\"}}\n"
                f"- {{\"type\":\"add_recurring\",\"start_week\":{cur_week},\"end_week\":36,\"day_of_week\":0..6,\"discipline\":\"upper|bike|swim|run|strength\",\"title\":\"...\",\"duration_min\":45}}\n"
                f"- {{\"type\":\"update_workout\",\"workout_id\":123,\"date\":\"YYYY-MM-DD\",\"discipline\":\"...\",\"title\":\"...\",\"duration_min\":45,\"status\":\"planned|completed|adjusted|skipped\"}}\n"
                f"- {{\"type\":\"move_workout\",\"workout_id\":123,\"to_date\":\"YYYY-MM-DD\"}}\n"
                f"- {{\"type\":\"delete_workout\",\"workout_id\":123}}\n"
                f"- {{\"type\":\"apply_week_mode\",\"week_num\":{cur_week},\"mode\":\"vacation_no_bike|exam_light|knee_protect\"}}\n"
                f"- {{\"type\":\"reset_week\",\"week_num\":{cur_week}}}"
            )
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={urllib.parse.quote(gem_key)}"
            body = json.dumps({
                "contents": [{"role": "user", "parts": [{"text": f"{sys_prompt}\n\nBericht van Axel: {question}"}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            }).encode("utf-8")
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=25, context=get_ssl_context()) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                raw_txt = data["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(raw_txt)
                actions = parsed.get("actions") or []
                undo_id, applied = execute_structured_actions(conn, actions, f"Gemini Coach: {question[:45]}") if actions else (None, [])
                return {
                    "answer": parsed.get("reply") or "Klaar!",
                    "source": "gemini_live_agent",
                    "actions_applied": applied,
                    "undo_id": undo_id,
                    "plan_changed": bool(applied),
                }
        except Exception:
            pass  # Val geruisloos terug op lokale Action Engine + Coach!

    # 2. Lokale Live Schema-Action Engine (werkt 100% gratis zonder API-key!)
    local_res = _try_local_schedule_action(conn, question, selected_week=cur_week, workout_id=workout_id)
    if local_res is not None:
        ans_txt, applied, uid = local_res
        return {
            "answer": ans_txt,
            "source": "local_coach_agent",
            "actions_applied": applied,
            "undo_id": uid,
            "plan_changed": bool(applied),
        }

    # 3. Contextbewuste Lokale Coach Uitleg (geen DB-wijziging)
    q = question.lower()
    sections = []

    if wo_ctx:
        sections.append(
            f"**Over jouw geselecteerde sessie — {wo_ctx['title']} ({wo_ctx['date']}):**\n"
            f"• **Doel & waarom:** {wo_ctx['coaching_note']}\n"
            f"• **Duur & zone:** {wo_ctx['duration_min']} min | {wo_ctx['zone_target']}\n"
            f"• **Uitvoering:**\n{wo_ctx['blocks']}"
        )

    if any(k in q for k in ["knie", "itb", "pijn", "kine", "lopen", "rehab", "blessure", "lies", "hamstring", "glute"]):
        ci = readiness.get("latest_checkin")
        ci_txt = (
            f"Je laatste check-in meldde kniepijn **{ci['knee_pain_during']}/10** tijdens en **{ci['knee_pain_24h']}/10** 24u later."
            if ci else "Vul dagelijks je kniescore (0–10) in op het Dashboard zodat ik direct mee kan bewaken."
        )
        sections.append(
            f"**Knie- & ITBS-protocol (Rechterknie + R-heup voorgeschiedenis):**\n"
            f"{ci_txt}\n\n"
            f"1. **De 3/10 & 24-uurs regel:** Pijn mag tijdens kine-oefeningen of fietsen maximaal **2–3/10** zijn en moet binnen **24 uur volledig terug op baseline** zijn. Omdat je aangaf dat oefeningen nu soms tot 6–7/10 oplopen, bespreek dit zeker met je kinesist en werk vaker met **isometrische** oefeningen (Spanish squat / wall sit 3×45s).\n"
            f"2. **Waarom 0% lopen in Fase 0–1?** Eerst je aerobe motor op fiets & zwem uitbouwen terwijl glute medius, hamstrings (extra set L) en R-quad sterker worden — en jouw 2× Upper Body belast de knie 0%!\n"
            f"3. **Terug beginnen lopen (Stage 1):** Pas bij kine-akkoord + pijn <= 2/10, op vlak terrein met hoge cadans (**176–182 spm**)."
        )

    if any(k in q for k in ["upper", "chest", "back", "shoulder", "arms", "bovenlichaam", "spier", "borst"]):
        sections.append(
            f"**2×/week Upper Body + Spierbehoud (80 kg):**\n"
            f"• **Upper Body A (Chest & Back, 45'):** Bench Press, Pull-ups/Lat Pulldown (zwem-trekkracht!), Incline DB Press, Seated Rows (180 km aero-bovenrug!), Face Pulls & Core.\n"
            f"• **Upper Body B (Shoulders & Arms, 45'):** Overhead Press, Lateral & Rear Delt Raises, Biceps & Triceps (zwem-afzetkracht!) + Rotator Cuff preventie.\n"
            f"• **Slim ingepland:** Los van je 2× Kine-Benen én idealiter ná je ochtendzwem (bv. vrijdag) zodat je armen fris zijn in het water. Zorg voor **150–160 g eiwit/dag**!"
        )

    if any(k in q for k in ["fin", "paddle", "zwem", "bad", "damse", "wetsuit", "33", "materiaal"]):
        sections.append(
            f"**Zwemmen & Materiaaladvies (3,8 km Damse Vaart + 33,33m bad):**\n"
            f"• **Fins & paddles kopen (jouw vraag Q36)?**\n"
            f"  – **Korte zwemvliezen (short fins, bv. Arena Powerfin / Finis Zoomers):** *Ja, best nuttig!* Helpen bij techniekdrills en houden je heupen hoog zonder kniebelasting.\n"
            f"  – **Paddles:** *Optioneel.* Kies enkel **kleine techniekpaddles** — grote krachtpaddles kunnen schouders overbelasten naast 2× Upper Body en urenlang aero-liggen.\n"
            f"  – Je **pullbuoy** blijft tool #1 voor de Damse Vaart (simuleert wetsuit-drijfvermogen).\n"
            f"• **Huidige CSS ~{css_str}:** In een 33,33m bad zijn 3 baantjes exact 100m. Richting **1:13–1:16** op de 3,8 km!"
        )

    if any(k in q for k in ["bikefit", "aero", "fiets", "propel", "4iiii", "ftp", "watt", "polder", "wind", "zwift"]):
        z2_lo, z2_hi = int(ftp * 0.58), int(ftp * 0.74)
        im_lo, im_hi = int(ftp * 0.68), int(ftp * 0.73)
        sections.append(
            f"**Fietsen, Bikefit (eind jan) & 180 km Knokke-Heist Polders:**\n"
            f"• **Huidige FTP-schatting:** `{ftp} W` (Z2 duur: `{z2_lo}–{z2_hi} W`, IM-racezone: `{im_lo}–{im_hi} W`). Intervals.icu eFTP bevestigde al ~`226 W`!\n"
            f"• **Bikefit eind januari:** check zadelhoogte & cleat-float (R-ITBS!), clip-on aerobar reach/pad-stack (bovenrug na 3,5u), en laat je cranklengte bepalen vóór je jouw 4iiii bestelt (170–172,5 mm is vaak vriendelijker voor de R-heup!)."
        )

    if any(k in q for k in ["voed", "carb", "koolhydr", "gel", "drink", "bidon", "zout", "elektrolyt", "macro", "eiwit", "afval"]):
        sections.append(
            f"**Voeding, Gut-Training (45g → 85g/u) & Spierbehoud (80 kg):**\n"
            f"• Bouw op van `45 g/u` → `60 g/u` (mrt) → `75–85 g/u` (zomer & race) via 2:1 / 1:0,8 mix + 2×950 ml bidons + achterzadel-bidons.\n"
            f"• **Spierbehoud (80 kg, 11,5% vet) met 2× Upper Body + 2× Kine:** mik op **150–160 g eiwit/dag** (4× 35–40g) en vul verbrande duurtraining-kcal altijd volledig aan met koolhydraten!"
        )

    if any(k in q for k in ["12", "tijd", "finish", "haal", "doel", "pace", "simulator", "marathon", "zeedijk"]):
        sections.append(
            f"**Haalbaarheid Sub-12 uur in Knokke-Heist (5 sept 2027):**\n"
            f"• **Zwem 3,8 km:** ~`1:14` • **T1+T2:** ~`0:12` • **Fiets 180 km:** ~`5:30` • **Marathon 42,2 km:** ~`4:30` (evt. slimme 9'/1' Run/Walk) = **`~11:26`** — ruim onder de 12 uur!"
        )

    if any(k in q for k in ["hrv", "slaap", "herstel", "rhr", "body battery", "readiness", "vermoeid", " moe ", "moe?", "examen", "blok", "gemist", "verschuiv"]):
        sigs = "\n".join(f"  • {s}" for s in readiness["signals"])
        ad = readiness["adaptations"][0] if readiness["adaptations"] else {"title": "", "detail": ""}
        sections.append(
            f"**Jouw Live Readiness & Examendagen:**\n"
            f"• **Huidige status:** **{readiness['score']}/100 ({readiness['label']})**\n{sigs}\n"
            f"• **Advies voor vandaag:** *{ad['title']}* — {ad['detail']}\n"
            f"• **Tip op examendagen:** Je hebt nu op elke examendag een 1–1,5u ontladingsrit of zwem staan. Heb je slecht geslapen? Typ hier gewoon: *\"Kort mijn training van vandaag in naar 45 min\"* en ik pas het direct aan!"
        )

    if any(k in q for k in ["vandaag", "waarom", "schema", "zone", "labo", "lt1", "drempel"]):
        tw = readiness.get("today_workouts") or []
        tw_str = ", ".join(f"{w['title']} ({w['duration_min']}')" for w in tw) if tw else "geen geplande training / rustdag"
        sections.append(
            f"**Week {cur_week} — {week_row['title'] if week_row else ''}:**\n"
            f"• **Vandaag:** {tw_str}.\n"
            f"• **Rode draad:** LT1-vetdrempel (`{lt1} bpm`) verbreden via 80% Z2, R-knie beschermen via Stage 0→4, 2× Upper Body + 2× Kine-Benen voor kracht & spierbehoud, en 1–2u ontlading op examendagen."
        )

    if not sections:
        sections.append(
            f"**Coach-assistent voor Axel (Week {cur_week}/37 • Readiness {readiness['score']}/100):**\n"
            f"Ik kan je zowel **uitleg geven** als **je trainingsschema direct live aanpassen**! Probeer bijvoorbeeld:\n"
            f"• *\"Kort mijn training van vandaag in naar 45 min\"*\n"
            f"• *\"Verplaats mijn zwemtraining van donderdag naar vrijdag\"*\n"
            f"• *\"Vervang de training van morgen door 90 min fietsen\"*\n"
            f"• *\"Voeg zaterdag een upper body workout van 45 min toe\"*\n"
            f"• *\"Zet week 31 op vakantie zonder fiets\"* of *\"Reset week 1\"*\n\n"
            f"💡 **Wil je nóg vrijere AI-aanpassingen over meerdere weken?** Voeg onder **⚙️ Instellingen & Sync** een gratis **Gemini API-key** (van Google AI Studio) toe — dan denkt Gemini Live mee over complexe verzoeken en voert ze met 1-klik Undo voor je uit!"
        )

    return {"answer": "\n\n".join(sections), "source": "local_coach_engine", "actions_applied": [], "undo_id": None, "plan_changed": False}


# ---------------------------------------------------------------------------
# HTTP Server & API Routing
# ---------------------------------------------------------------------------
class IronmanHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Rustige terminal output

    def _send_json(self, obj, status=200):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length == 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw) if raw.strip() else {}

    def _serve_static(self, rel_path):
        if rel_path in ("", "/"):
            rel_path = "index.html"
        rel_path = rel_path.lstrip("/")
        safe = os.path.normpath(os.path.join(STATIC_DIR, rel_path))
        if not safe.startswith(STATIC_DIR) or not os.path.isfile(safe):
            self.send_error(404, "Not Found")
            return
        ctype, _ = mimetypes.guess_type(safe)
        if safe.endswith(".json"):
            ctype = "application/json; charset=utf-8"
        elif safe.endswith(".js"):
            ctype = "application/javascript; charset=utf-8"
        elif safe.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        elif safe.endswith(".html"):
            ctype = "text/html; charset=utf-8"
        with open(safe, "rb") as f:
            content = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        # Privé-login verplicht zodra IRONMAN_PASSWORD env var is gezet (online deploy)
        if APP_PASSWORD and path not in ("/login", "/icon.svg", "/manifest.json"):
            if not _verify_session(self.headers.get("Cookie")):
                if path.startswith("/api/"):
                    return self._send_json({"error": "Niet ingelogd"}, 401)
                raw = LOGIN_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

        if not path.startswith("/api/"):
            return self._serve_static(path)

        conn = get_db()
        try:
            if path == "/api/bootstrap":
                settings = get_all_settings(conn)
                # Mask secret keys in response
                safe_settings = dict(settings)
                safe_settings["has_intervals_key"] = bool((settings.get("intervals_api_key") or "").strip())
                safe_settings["has_gemini_key"] = bool((settings.get("gemini_api_key") or "").strip())
                safe_settings["intervals_api_key"] = ""
                safe_settings["gemini_api_key"] = ""

                weeks = []
                for w in conn.execute("SELECT * FROM weeks ORDER BY week_num").fetchall():
                    wd = dict(w)
                    stats = conn.execute(
                        """SELECT
                             SUM(CASE WHEN discipline!='rest' THEN duration_min ELSE 0 END) as plan_min,
                             SUM(CASE WHEN discipline='swim' THEN duration_min ELSE 0 END) as swim_min,
                             SUM(CASE WHEN discipline='bike' THEN duration_min ELSE 0 END) as bike_min,
                             SUM(CASE WHEN discipline='run' THEN duration_min ELSE 0 END) as run_min,
                             SUM(CASE WHEN discipline='strength' THEN duration_min ELSE 0 END) as str_min,
                             SUM(CASE WHEN discipline='upper' THEN duration_min ELSE 0 END) as upper_min,
                             COUNT(*) as sess_cnt
                           FROM workouts WHERE week_num=?""",
                        (wd["week_num"],)
                    ).fetchone()
                    act_done = conn.execute(
                        """SELECT COALESCE(SUM(duration_min), 0) as done_min
                           FROM activities
                           WHERE date >= ? AND date <= ?
                             AND discipline IN ('swim','bike','run','strength','upper')""",
                        (wd["start_date"], wd["end_date"])
                    ).fetchone()
                    act_done_min = float(act_done["done_min"] or 0)
                    wd["planned_hours"] = round((stats["plan_min"] or 0) / 60.0, 1)
                    wd["completed_minutes"] = round(act_done_min, 1)
                    wd["completed_hours"] = round(act_done_min / 60.0, 1)
                    wd["swim_hours"] = round((stats["swim_min"] or 0) / 60.0, 1)
                    wd["bike_hours"] = round((stats["bike_min"] or 0) / 60.0, 1)
                    wd["run_hours"] = round((stats["run_min"] or 0) / 60.0, 1)
                    wd["strength_hours"] = round(((stats["str_min"] or 0) + (stats["upper_min"] or 0)) / 60.0, 1)
                    wd["upper_hours"] = round((stats["upper_min"] or 0) / 60.0, 1)
                    wd["session_count"] = stats["sess_cnt"]
                    weeks.append(wd)

                rehab_row = conn.execute("SELECT data_json FROM rehab_progress WHERE id='main'").fetchone()
                rehab = json.loads(rehab_row["data_json"]) if rehab_row else {}
                readiness = compute_readiness(conn)
                cur_week = get_current_week_num()
                days_to_race = (RACE_DATE - date.today()).days

                self._send_json({
                    "today": date.today().isoformat(),
                    "current_week": cur_week,
                    "days_to_race": days_to_race,
                    "weeks_to_race": max(0, days_to_race // 7),
                    "lan_url": f"http://{get_lan_ip()}:{PORT}",
                    "bonjour_url": f"http://{get_bonjour_host()}:{PORT}",
                    "settings": safe_settings,
                    "weeks": weeks,
                    "milestones": MILESTONES,
                    "rehab": rehab,
                    "readiness": readiness,
                    "storage": get_storage_status(conn),
                })

            elif path.startswith("/api/week/"):
                w_num = int(path.split("/")[3])
                wk = conn.execute("SELECT * FROM weeks WHERE week_num=?", (w_num,)).fetchone()
                if not wk:
                    return self._send_json({"error": "Week niet gevonden"}, 404)
                wk_d = dict(wk)
                workouts = [
                    dict(r) for r in conn.execute(
                        "SELECT * FROM workouts WHERE week_num=? ORDER BY date, id", (w_num,)
                    ).fetchall()
                ]
                activities = [
                    dict(r) for r in conn.execute(
                        "SELECT * FROM activities WHERE date >= ? AND date <= ? ORDER BY date, start_time",
                        (wk_d["start_date"], wk_d["end_date"])
                    ).fetchall()
                ]
                checkins = [
                    dict(r) for r in conn.execute(
                        "SELECT * FROM checkins WHERE date >= ? AND date <= ? ORDER BY date",
                        (wk_d["start_date"], wk_d["end_date"])
                    ).fetchall()
                ]
                wellness = [
                    dict(r) for r in conn.execute(
                        "SELECT * FROM wellness WHERE date >= ? AND date <= ? ORDER BY date",
                        (wk_d["start_date"], wk_d["end_date"])
                    ).fetchall()
                ]
                self._send_json({
                    "week": wk_d,
                    "workouts": workouts,
                    "activities": activities,
                    "checkins": checkins,
                    "wellness": wellness,
                })

            elif path == "/api/trends":
                # 1. Gepland vs Uitgevoerd per trainingsweek (W1-W37)
                weekly_plan = []
                for w in conn.execute("SELECT week_num, start_date, end_date, phase, title FROM weeks ORDER BY week_num").fetchall():
                    wd = dict(w)
                    p = conn.execute(
                        """SELECT
                             SUM(CASE WHEN discipline='swim' THEN duration_min ELSE 0 END) as swim,
                             SUM(CASE WHEN discipline='bike' THEN duration_min ELSE 0 END) as bike,
                             SUM(CASE WHEN discipline='run' THEN duration_min ELSE 0 END) as run,
                             SUM(CASE WHEN discipline IN ('strength','upper') THEN duration_min ELSE 0 END) as strength
                           FROM workouts WHERE week_num=?""",
                        (wd["week_num"],)
                    ).fetchone()
                    a = conn.execute(
                        """SELECT
                             SUM(CASE WHEN discipline='swim' THEN duration_min ELSE 0 END) as swim,
                             SUM(CASE WHEN discipline='bike' THEN duration_min ELSE 0 END) as bike,
                             SUM(CASE WHEN discipline='run' THEN duration_min ELSE 0 END) as run,
                             SUM(CASE WHEN discipline IN ('strength','upper') THEN duration_min ELSE 0 END) as strength
                           FROM activities WHERE date >= ? AND date <= ?""",
                        (wd["start_date"], wd["end_date"])
                    ).fetchone()
                    # Effectief gepresteerde uren: uitsluitend de echt gesyncte activiteiten (nooit geplande duur!)
                    act_swim = float(a["swim"] or 0)
                    act_bike = float(a["bike"] or 0)
                    act_run = float(a["run"] or 0)
                    act_str = float(a["strength"] or 0)
                    act_total_min = act_swim + act_bike + act_run + act_str
                    weekly_plan.append({
                        "week_num": wd["week_num"],
                        "start_date": wd["start_date"],
                        "phase": wd["phase"],
                        "planned": {
                            "swim": round((p["swim"] or 0) / 60.0, 2),
                            "bike": round((p["bike"] or 0) / 60.0, 2),
                            "run": round((p["run"] or 0) / 60.0, 2),
                            "strength": round((p["strength"] or 0) / 60.0, 2),
                        },
                        "actual": {
                            "swim": round(act_swim / 60.0, 2),
                            "bike": round(act_bike / 60.0, 2),
                            "run": round(act_run / 60.0, 2),
                            "strength": round(act_str / 60.0, 2),
                        },
                        "actual_minutes": round(act_total_min, 1),
                    })

                # 2. Historische 2026 maandelijkse baseline (uit CSV + Intervals)
                monthly_hist = []
                for row in conn.execute(
                    """SELECT substr(date, 1, 7) as ym,
                              ROUND(SUM(CASE WHEN discipline='swim' THEN duration_min ELSE 0 END)/60.0, 1) as swim,
                              ROUND(SUM(CASE WHEN discipline='bike' THEN duration_min ELSE 0 END)/60.0, 1) as bike,
                              ROUND(SUM(CASE WHEN discipline='run' THEN duration_min ELSE 0 END)/60.0, 1) as run,
                              ROUND(SUM(CASE WHEN discipline IN ('strength','upper') THEN duration_min ELSE 0 END)/60.0, 1) as strength,
                              ROUND(SUM(duration_min)/60.0, 1) as total,
                              COUNT(*) as cnt
                       FROM activities
                       WHERE date >= '2025-12-01'
                       GROUP BY ym ORDER BY ym"""
                ).fetchall():
                    monthly_hist.append(dict(row))

                # 3. Wellness & PMC (laatste 90 dagen)
                wellness = [
                    dict(r) for r in conn.execute(
                        "SELECT date, hrv, resting_hr, sleep_secs, sleep_score, body_battery_max, body_battery_min, ctl, atl, tsb, weight FROM wellness ORDER BY date DESC LIMIT 90"
                    ).fetchall()
                ][::-1]

                # 4. Check-ins & Knie-trend
                checkins = [
                    dict(r) for r in conn.execute(
                        "SELECT * FROM checkins ORDER BY date DESC LIMIT 60"
                    ).fetchall()
                ][::-1]

                # 5. Recente activiteiten (laatste 25)
                recent_acts = [
                    dict(r) for r in conn.execute(
                        "SELECT * FROM activities ORDER BY date DESC, start_time DESC LIMIT 25"
                    ).fetchall()
                ]

                self._send_json({
                    "weekly_plan": weekly_plan,
                    "monthly_history": monthly_hist,
                    "wellness": wellness,
                    "checkins": checkins,
                    "recent_activities": recent_acts,
                })

            elif path == "/api/checkin":
                qs = urllib.parse.parse_qs(parsed.query)
                raw_dt = (qs.get("date", [""])[0] or "").strip()
                dt_obj = date.today()
                if raw_dt:
                    try:
                        dt_obj = date.fromisoformat(raw_dt)
                    except ValueError:
                        pass
                dt_str = dt_obj.isoformat()
                w_num = get_current_week_num(dt_obj)
                ci_row = conn.execute("SELECT * FROM checkins WHERE date=?", (dt_str,)).fetchone()
                ci_dict = dict(ci_row) if ci_row else None
                week_wos = [
                    dict(r) for r in conn.execute(
                        """SELECT id, week_num, date, day_of_week, discipline, title,
                                  duration_min, status, rpe, knee_pain, session_notes
                           FROM workouts
                           WHERE week_num=? AND discipline != 'rest'
                           ORDER BY date, id""",
                        (w_num,)
                    ).fetchall()
                ]
                self._send_json({
                    "date": dt_str,
                    "week_num": w_num,
                    "checkin": ci_dict,
                    "week_workouts": week_wos,
                })

            elif path == "/api/export/backup":
                qs = urllib.parse.parse_qs(parsed.query)
                raw_cd = (qs.get("client_date", [""])[0] or "").strip()
                export_date = date.today().isoformat()
                if raw_cd:
                    try:
                        export_date = date.fromisoformat(raw_cd).isoformat()
                    except ValueError:
                        pass
                export_at = datetime.now().strftime("%Y-%m-%d %H:%M")
                conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('last_export_date', ?)", (export_date,))
                conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('last_export_at', ?)", (export_at,))
                conn.commit()
                payload = build_backup_payload(conn)
                raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
                fname = f"ironman_backup_{export_date}.json"
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)

            elif path == "/api/export/kine-report":
                checkins = [
                    dict(r) for r in conn.execute(
                        "SELECT * FROM checkins ORDER BY date DESC LIMIT 30"
                    ).fetchall()
                ]
                rehab_row = conn.execute("SELECT data_json FROM rehab_progress WHERE id='main'").fetchone()
                rehab = json.loads(rehab_row["data_json"]) if rehab_row else {}
                recent_load = conn.execute(
                    """SELECT discipline, COUNT(*) as cnt, ROUND(SUM(duration_min)/60.0, 1) as hrs
                       FROM activities WHERE date >= date('now', '-28 days')
                       GROUP BY discipline"""
                ).fetchall()
                self._send_json({
                    "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "athlete": "Axel Sledz (06/02/2004)",
                    "diagnosis": "Rechterknie ITBS (lopersknie sinds maart 2026) + voorgeschiedenis R-adductoren/labrum",
                    "kine_focus": "Glutes versterken, hamstrings versterken (extra accent L), R-quad versterken",
                    "rehab": rehab,
                    "checkins_last_30d": checkins,
                    "load_last_28d": [dict(r) for r in recent_load],
                })

            else:
                self._send_json({"error": "Endpoint niet gevonden"}, 404)
        except Exception as e:
            self._send_json({"error": str(e)}, 500)
        finally:
            conn.close()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/auth/login":
            body = self._read_json()
            pw = (body.get("password") or "").strip()
            if not APP_PASSWORD or hmac.compare_digest(pw, APP_PASSWORD):
                raw = json.dumps({"ok": True}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Set-Cookie", f"im_session={_sign_session('axel_auth')}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            else:
                self._send_json({"error": "Onjuist wachtwoord"}, 401)
            return

        if path == "/api/auth/logout":
            raw = json.dumps({"ok": True}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", "im_session=; Path=/; HttpOnly; Max-Age=0")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if APP_PASSWORD and not _verify_session(self.headers.get("Cookie")):
            return self._send_json({"error": "Niet ingelogd"}, 401)

        conn = get_db()
        try:
            body = self._read_json()

            if path == "/api/workouts":
                dt_str = body["date"]
                dt_obj = date.fromisoformat(dt_str)
                w_num = max(1, min(37, ((dt_obj - START_MONDAY).days // 7) + 1))
                dow = dt_obj.weekday()
                ext_id = f"im2027_custom_{int(datetime.now().timestamp())}"
                cur = conn.execute(
                    """INSERT INTO workouts
                       (external_id, week_num, date, day_of_week, discipline, title, duration_min,
                        distance_km, zone_target, blocks, coaching_note, intervals_desc,
                        is_key, knee_flag, carbs_g_hr, status)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned')""",
                    (
                        ext_id, w_num, dt_str, dow, body.get("discipline", "bike"),
                        body.get("title", "Nieuwe training"), int(body.get("duration_min", 60)),
                        float(body.get("distance_km", 0)), body.get("zone_target", "Z2"),
                        body.get("blocks", ""), body.get("coaching_note", ""),
                        body.get("intervals_desc", ""), int(body.get("is_key", 0)),
                        int(body.get("knee_flag", 0)), int(body.get("carbs_g_hr", 0))
                    )
                )
                conn.commit()
                created = dict(conn.execute("SELECT * FROM workouts WHERE id=?", (cur.lastrowid,)).fetchone())
                self._send_json({"ok": True, "workout": created}, 201)

            elif path == "/api/checkin":
                dt_str = body.get("date") or date.today().isoformat()
                rpe_val = int(body.get("rpe", 5))
                feel_val = int(body.get("feel", 4))
                knee_during_val = int(body.get("knee_pain_during", 0))
                knee_24h_val = int(body.get("knee_pain_24h", 0))
                sleep_feel_val = int(body.get("sleep_feel", 4))
                exam_stress_val = int(body.get("exam_stress", 2))
                notes_val = (body.get("notes") or "").strip()

                raw_wo_id = body.get("workout_id")
                wo_id = None
                if raw_wo_id not in (None, "", "null"):
                    try:
                        cand_id = int(raw_wo_id)
                        exists = conn.execute("SELECT id FROM workouts WHERE id=?", (cand_id,)).fetchone()
                        if exists:
                            wo_id = cand_id
                    except (TypeError, ValueError):
                        wo_id = None

                conn.execute(
                    """INSERT INTO checkins
                       (date, rpe, feel, knee_pain_during, knee_pain_24h, sleep_feel, exam_stress, notes, updated_at, workout_id)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(date) DO UPDATE SET
                         rpe=excluded.rpe, feel=excluded.feel,
                         knee_pain_during=excluded.knee_pain_during,
                         knee_pain_24h=excluded.knee_pain_24h,
                         sleep_feel=excluded.sleep_feel,
                         exam_stress=excluded.exam_stress,
                         notes=excluded.notes,
                         updated_at=excluded.updated_at,
                         workout_id=excluded.workout_id""",
                    (
                        dt_str, rpe_val, feel_val, knee_during_val, knee_24h_val,
                        sleep_feel_val, exam_stress_val, notes_val,
                        datetime.now().isoformat(), wo_id,
                    )
                )

                linked_wo = None
                if wo_id is not None:
                    cur_wo = conn.execute("SELECT session_notes FROM workouts WHERE id=?", (wo_id,)).fetchone()
                    next_session_notes = notes_val if notes_val else (cur_wo["session_notes"] if cur_wo else "")
                    conn.execute(
                        """UPDATE workouts
                           SET rpe=?, knee_pain=?, session_notes=?
                           WHERE id=?""",
                        (rpe_val, knee_during_val, next_session_notes, wo_id)
                    )
                    wo_row = conn.execute("SELECT * FROM workouts WHERE id=?", (wo_id,)).fetchone()
                    linked_wo = dict(wo_row) if wo_row else None

                conn.commit()
                readiness = compute_readiness(conn)
                self._send_json({"ok": True, "readiness": readiness, "linked_workout": linked_wo})

            elif path == "/api/readiness/apply-adaptation":
                action = body.get("action", "reduce_intensity")
                today = date.today().isoformat()
                rows = conn.execute("SELECT * FROM workouts WHERE date=? AND discipline!='rest'", (today,)).fetchall()
                modified = 0
                for r in rows:
                    wo = dict(r)
                    if action == "knee_offload" and wo["discipline"] in ("run", "strength"):
                        conn.execute(
                            """UPDATE workouts SET discipline='bike', title='Aangepast (Knie-bescherming): 45m Z1 Cadans / Zwem',
                               duration_min=45, distance_km=20.0, zone_target='125-140W • 90+ rpm • Pijn <= 2/10',
                               blocks='• Automatisch aangepast o.b.v. kniepijn > 3/10.\n• 45 min superlicht Z1 fietsen (hoge cadans, nul kracht) OF 1.500m loszwemmen met pullbuoy.',
                               status='adjusted' WHERE id=?""",
                            (wo["id"],)
                        )
                        modified += 1
                    elif action == "recovery_swap":
                        conn.execute(
                            """UPDATE workouts SET title=?, duration_min=?, zone_target='Z1 Herstel • HR < 130',
                               blocks='• Aangepast door Readiness-engine (verhoogde vermoeidheid/HRV laag).\n• Rustig losbewegen op zeer lage intensiteit of volledige rust.',
                               status='adjusted' WHERE id=?""",
                            (f"Herstel-aanpassing: {wo['title']}", min(45, max(30, int(wo["duration_min"] * 0.6))), wo["id"])
                        )
                        modified += 1
                    elif action == "reduce_intensity":
                        new_dur = max(25, int(round(wo["duration_min"] * 0.8)))
                        conn.execute(
                            """UPDATE workouts SET duration_min=?, status='adjusted',
                               coaching_note=? WHERE id=?""",
                            (new_dur, f"[Aangepast -20% o.b.v. readiness] {wo['coaching_note']}", wo["id"])
                        )
                        modified += 1
                conn.commit()
                self._send_json({"ok": True, "modified": modified, "readiness": compute_readiness(conn)})

            elif path.startswith("/api/week/") and path.endswith("/reset"):
                w_num = int(path.split("/")[3])
                restored = reset_week_to_original(conn, w_num)
                self._send_json({
                    "ok": True,
                    "restored": restored,
                    "message": f"Week {w_num} teruggezet naar de originele {restored} trainingen!",
                })

            elif path.startswith("/api/week/") and path.endswith("/apply-mode"):
                w_num = int(path.split("/")[3])
                mode = body.get("mode", "")
                changed, msg = apply_smart_week_mode(conn, w_num, mode)
                self._send_json({"ok": True, "changed": changed, "message": msg})

            elif path == "/api/intervals/test":
                settings = get_all_settings(conn)
                aid = body.get("athlete_id") or settings.get("intervals_athlete_id", "i857384")
                key = body.get("api_key") or settings.get("intervals_api_key", "")
                prof = intervals_request("GET", "", aid, key)
                self._send_json({
                    "ok": True,
                    "athlete_id": prof.get("id") or aid,
                    "name": prof.get("name"),
                    "weight": prof.get("icu_weight"),
                    "resting_hr": prof.get("icu_resting_hr"),
                    "message": f"Verbonden met Intervals.icu als {prof.get('name', aid)}!",
                })

            elif path == "/api/intervals/sync":
                res = sync_from_intervals(conn)
                res["readiness"] = compute_readiness(conn)
                self._send_json(res)

            elif path.startswith("/api/intervals/push-week/"):
                w_num = int(path.split("/")[4])
                rows = [
                    dict(r) for r in conn.execute(
                        "SELECT * FROM workouts WHERE week_num=? AND discipline IN ('swim','bike','run','strength','upper') ORDER BY date",
                        (w_num,)
                    ).fetchall()
                ]
                res = push_workouts_to_intervals(conn, rows)
                self._send_json(res)

            elif path.startswith("/api/intervals/push-workout/"):
                wo_id = int(path.split("/")[4])
                r = conn.execute("SELECT * FROM workouts WHERE id=?", (wo_id,)).fetchone()
                if not r:
                    return self._send_json({"error": "Training niet gevonden"}, 404)
                res = push_workouts_to_intervals(conn, [dict(r)])
                self._send_json(res)

            elif path == "/api/export/import":
                counts = restore_backup_payload(conn, body)
                self._send_json({
                    "ok": True,
                    "restored": counts,
                    "message": (
                        f"Backup hersteld: {counts['checkins']} check-ins, "
                        f"{counts['workouts']} trainingen, {counts['activities']} activiteiten."
                    ),
                })

            elif path == "/api/coach/ask":
                q = (body.get("question") or "").strip()
                wo_id = body.get("workout_id")
                sel_wk = body.get("selected_week")
                if not q:
                    return self._send_json({"error": "Stel eerst een vraag of aanpassingsopdracht."}, 400)
                res = answer_coach_question(conn, q, workout_id=wo_id, selected_week=sel_wk)
                self._send_json(res)

            elif path.startswith("/api/coach/undo/"):
                uid = int(path.split("/")[4])
                res = undo_coach_change(conn, uid)
                self._send_json(res)

            else:
                self._send_json({"error": "Endpoint niet gevonden"}, 404)
        except Exception as e:
            self._send_json({"error": str(e)}, 500)
        finally:
            conn.close()

    def do_PUT(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if APP_PASSWORD and not _verify_session(self.headers.get("Cookie")):
            return self._send_json({"error": "Niet ingelogd"}, 401)
        conn = get_db()
        try:
            body = self._read_json()

            if path.startswith("/api/activities/"):
                act_id = urllib.parse.unquote(path.split("/", 3)[3])
                row = conn.execute("SELECT * FROM activities WHERE id=?", (act_id,)).fetchone()
                if not row:
                    return self._send_json({"error": "Activiteit niet gevonden"}, 404)
                st = str(body.get("strength_type", "") or "").strip()
                if st not in ("", "legs_core", "upper"):
                    return self._send_json({"error": "Ongeldig type krachttraining"}, 400)
                new_disc = "upper" if st == "upper" else "strength"
                conn.execute(
                    "UPDATE activities SET discipline=?, strength_type=?, manual_discipline=1 WHERE id=?",
                    (new_disc, st, act_id)
                )
                if st in ("legs_core", "upper") and row["date"] >= START_MONDAY.isoformat():
                    target_disc = "upper" if st == "upper" else "strength"
                    match = conn.execute(
                        "SELECT id FROM workouts WHERE date=? AND discipline=? AND status='planned' ORDER BY id LIMIT 1",
                        (row["date"], target_disc)
                    ).fetchone()
                    if match:
                        conn.execute(
                            "UPDATE workouts SET status='completed', actual_duration_min=?, actual_distance_km=? WHERE id=?",
                            (int(round(row["duration_min"] or 0)), round(row["distance_km"] or 0, 2), match["id"])
                        )
                conn.commit()
                updated = dict(conn.execute("SELECT * FROM activities WHERE id=?", (act_id,)).fetchone())
                self._send_json({"ok": True, "activity": updated})

            elif path.startswith("/api/workouts/"):
                wo_id = int(path.split("/")[3])
                row = conn.execute("SELECT * FROM workouts WHERE id=?", (wo_id,)).fetchone()
                if not row:
                    return self._send_json({"error": "Training niet gevonden"}, 404)
                cur_wo = dict(row)

                new_date = body.get("date", cur_wo["date"])
                dt_obj = date.fromisoformat(new_date)
                new_week = max(1, min(37, ((dt_obj - START_MONDAY).days // 7) + 1))
                new_dow = dt_obj.weekday()

                conn.execute(
                    """UPDATE workouts SET
                         week_num=?, date=?, day_of_week=?, discipline=?, title=?,
                         duration_min=?, distance_km=?, zone_target=?, blocks=?,
                         coaching_note=?, intervals_desc=?, is_key=?, knee_flag=?,
                         carbs_g_hr=?, status=?, actual_duration_min=?, actual_distance_km=?,
                         rpe=?, knee_pain=?, session_notes=?
                       WHERE id=?""",
                    (
                        new_week, new_date, new_dow,
                        body.get("discipline", cur_wo["discipline"]),
                        body.get("title", cur_wo["title"]),
                        int(body.get("duration_min", cur_wo["duration_min"])),
                        float(body.get("distance_km", cur_wo["distance_km"])),
                        body.get("zone_target", cur_wo["zone_target"]),
                        body.get("blocks", cur_wo["blocks"]),
                        body.get("coaching_note", cur_wo["coaching_note"]),
                        body.get("intervals_desc", cur_wo["intervals_desc"]),
                        int(body.get("is_key", cur_wo["is_key"])),
                        int(body.get("knee_flag", cur_wo["knee_flag"])),
                        int(body.get("carbs_g_hr", cur_wo["carbs_g_hr"])),
                        body.get("status", cur_wo["status"]),
                        body.get("actual_duration_min", cur_wo["actual_duration_min"]),
                        body.get("actual_distance_km", cur_wo["actual_distance_km"]),
                        body.get("rpe", cur_wo["rpe"]),
                        body.get("knee_pain", cur_wo["knee_pain"]),
                        body.get("session_notes", cur_wo["session_notes"]),
                        wo_id,
                    )
                )
                conn.commit()
                updated = dict(conn.execute("SELECT * FROM workouts WHERE id=?", (wo_id,)).fetchone())
                self._send_json({"ok": True, "workout": updated})

            elif path == "/api/settings":
                allowed = {
                    "athlete_name", "goal_a", "goal_b", "weight_kg", "height_cm",
                    "hr_max", "rhr_baseline", "lt1_hr", "lt2_hr", "bike_ftp",
                    "swim_css_sec", "run_easy_pace_sec", "r2r_current_stage",
                    "intervals_athlete_id", "intervals_api_key", "gemini_api_key", "pool_length_m"
                }
                for k, v in body.items():
                    if k in allowed:
                        # Lege API-key overschrijft bestaande key niet tenzij expliciet gewist
                        if k in ("intervals_api_key", "gemini_api_key") and (v is None or str(v).strip() == ""):
                            continue
                        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (k, str(v).strip()))
                conn.commit()
                self._send_json({"ok": True, "message": "Instellingen opgeslagen!"})

            elif path == "/api/rehab":
                conn.execute(
                    "INSERT OR REPLACE INTO rehab_progress (id, data_json, updated_at) VALUES ('main', ?, ?)",
                    (json.dumps(body), datetime.now().isoformat())
                )
                if "stage" in body:
                    conn.execute(
                        "INSERT OR REPLACE INTO settings (key, value) VALUES ('r2r_current_stage', ?)",
                        (str(body["stage"]),)
                    )
                conn.commit()
                self._send_json({"ok": True})

            else:
                self._send_json({"error": "Endpoint niet gevonden"}, 404)
        except Exception as e:
            self._send_json({"error": str(e)}, 500)
        finally:
            conn.close()

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if APP_PASSWORD and not _verify_session(self.headers.get("Cookie")):
            return self._send_json({"error": "Niet ingelogd"}, 401)
        conn = get_db()
        try:
            if path.startswith("/api/workouts/"):
                wo_id = int(path.split("/")[3])
                conn.execute("DELETE FROM workouts WHERE id=?", (wo_id,))
                conn.commit()
                self._send_json({"ok": True})
            else:
                self._send_json({"error": "Endpoint niet gevonden"}, 404)
        except Exception as e:
            self._send_json({"error": str(e)}, 500)
        finally:
            conn.close()


def run_server():
    init_db(reset_plan=False)
    conn = get_db()
    try:
        st = get_storage_status(conn)
    finally:
        conn.close()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), IronmanHandler)
    lan = get_lan_ip()
    bonjour = get_bonjour_host()
    mount_txt = "JA (persistent volume)" if st["db_dir_is_mount"] else ("NEE (TIJDELIJKE opslag! Koppel Railway Volume op /data!)" if st["is_cloud"] else "lokaal (Mac)")
    print(f"=======================================================")
    print(f"  IRONMAN Knokke-Heist 2027 — Axel's Training Hub")
    print(f"  Database:         {st['db_path']} ({st['db_size_kb']} KB)")
    print(f"  Volume mount:     {mount_txt}")
    print(f"  Data geladen:     {st['checkins_count']} check-ins • {st['workouts_count']} trainingen • {st['activities_count']} activiteiten")
    print(f"  Laatste export:   {st['last_export_at'] or 'nog nooit'}")
    print(f"  Mac:              http://localhost:{PORT}")
    print(f"  iPhone (vast!):   http://{bonjour}:{PORT}")
    print(f"  iPhone (Wi-Fi):   http://{lan}:{PORT}")
    print(f"=======================================================")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer gestopt.")


if __name__ == "__main__":
    run_server()
