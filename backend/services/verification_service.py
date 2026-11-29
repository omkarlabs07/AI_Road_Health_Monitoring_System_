"""Fake-complaint detection for citizen road reports.

Every Reporter upload goes through four independent layers. A layer returns
``pass``, ``warn`` or ``fail``:

  1. Photo AI        - the trained YOLO model must see road damage; blurry photos are flagged.
  2. Location        - photo EXIF GPS must match the submitted point, photo must be recent.
  3. Duplicate/crowd - perceptual hash catches re-used photos; reports within 30 m are merged.
  4. Trust + spam    - per-user trust score, daily limit and a cooldown between submissions.

Decision:  any ``fail`` -> Rejected | any ``warn`` or low trust -> Manual Review |
           otherwise -> Auto-Verified (or Merged when it matches an open complaint).
No automatic check is perfect, so borderline cases go to a human (Manual Review)
instead of being rejected, and a first rejection is only a warning.
"""

import math
import os
from datetime import datetime, timedelta

from PIL import Image, ImageFilter, ImageStat

from database.database import get_connection

MERGE_RADIUS_M = float(os.environ.get("MERGE_RADIUS_M", 30))
EXIF_MAX_DISTANCE_M = float(os.environ.get("EXIF_MAX_DISTANCE_M", 500))
HASH_DUPLICATE_DISTANCE = int(os.environ.get("HASH_DUPLICATE_DISTANCE", 5))
DAILY_LIMIT = int(os.environ.get("COMPLAINT_DAILY_LIMIT", 5))
COOLDOWN_SECONDS = int(os.environ.get("COMPLAINT_COOLDOWN_SECONDS", 60))
DEFAULT_TRUST = int(os.environ.get("DEFAULT_TRUST", 70))
TRUSTED_AT = 70
BLOCKED_BELOW = 30
BLUR_THRESHOLD = float(os.environ.get("BLUR_THRESHOLD", 25))
OPEN_STATUSES = ("Received", "Verified", "Assigned", "In Progress")


def layer(name, status, detail):
    return {"name": name, "status": status, "detail": detail}


# ---------------------------------------------------------------- helpers
def haversine_m(lat1, lon1, lat2, lon2):
    radius = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    d_lat, d_lon = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(d_lat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(d_lon / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def dhash(image_path, size=8):
    """64-bit difference hash. Similar photos give hashes a few bits apart."""
    with Image.open(image_path) as img:
        small = img.convert("L").resize((size + 1, size), Image.LANCZOS)
    pixels = list(small.getdata())
    bits = []
    for row in range(size):
        for col in range(size):
            left = pixels[row * (size + 1) + col]
            right = pixels[row * (size + 1) + col + 1]
            bits.append("1" if left > right else "0")
    return f"{int(''.join(bits), 2):016x}"


def hamming(hash_a, hash_b):
    if not hash_a or not hash_b:
        return 64
    return bin(int(hash_a, 16) ^ int(hash_b, 16)).count("1")


def sharpness(image_path):
    """Variance of an edge-filtered copy: low value means a blurry photo."""
    with Image.open(image_path) as img:
        gray = img.convert("L")
        gray.thumbnail((640, 640))
        return ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).var[0]


def _to_degrees(value):
    d, m, s = (float(x) for x in value)
    return d + m / 60.0 + s / 3600.0


def read_exif(file_obj):
    """Return {'lat','lon','taken'} from a photo's metadata (any part may be None)."""
    info = {"lat": None, "lon": None, "taken": None}
    try:
        file_obj.seek(0)
        with Image.open(file_obj) as img:
            exif = img.getexif()
            gps = exif.get_ifd(0x8825)
            if gps and 2 in gps and 4 in gps:
                lat = _to_degrees(gps[2]) * (-1 if gps.get(1) == "S" else 1)
                lon = _to_degrees(gps[4]) * (-1 if gps.get(3) == "W" else 1)
                info["lat"], info["lon"] = lat, lon
            stamp = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
            if stamp:
                info["taken"] = datetime.strptime(str(stamp)[:19], "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass
    finally:
        try:
            file_obj.seek(0)
        except Exception:
            pass
    return info


# ------------------------------------------------------------ trust score
def get_trust(username):
    conn = get_connection()
    row = conn.execute("SELECT * FROM user_trust WHERE username = ?", (username,)).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO user_trust (username, trust, warnings, updated_at) VALUES (?, ?, 0, ?)",
            (username, DEFAULT_TRUST, datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM user_trust WHERE username = ?", (username,)).fetchone()
    conn.close()
    return dict(row)


def change_trust(username, delta=0, warn=0, block_hours=0):
    current = get_trust(username)
    trust = max(0, min(100, current["trust"] + delta))
    warnings = current["warnings"] + warn
    blocked_until = current["blocked_until"]
    if block_hours:
        blocked_until = (datetime.now() + timedelta(hours=block_hours)).isoformat(timespec="seconds")
    conn = get_connection()
    conn.execute(
        "UPDATE user_trust SET trust = ?, warnings = ?, blocked_until = ?, updated_at = ? WHERE username = ?",
        (trust, warnings, blocked_until, datetime.now().isoformat(timespec="seconds"), username),
    )
    conn.commit()
    conn.close()
    return get_trust(username)


def _is_blocked(trust_row):
    until = trust_row.get("blocked_until")
    return bool(until) and datetime.fromisoformat(until) > datetime.now()


# --------------------------------------------------------------- pipeline
def verify_complaint(*, username, image_path, detection, lat, lon, exif, now=None):
    """Run all layers. Returns a dict the upload route turns into a response."""
    now = now or datetime.now()
    layers, penalty = [], 0

    # ---- Layer 1: photo AI -------------------------------------------------
    count = detection["count"]
    if count == 0:
        layers.append(layer("Photo AI check", "fail", "The model found no road damage in this photo."))
    else:
        problems = []
        if sharpness(image_path) < BLUR_THRESHOLD:
            problems.append("photo looks blurry")
        if detection["confidence"] < 35:
            problems.append(f"low model confidence ({detection['confidence']}%)")
        if problems:
            layers.append(layer("Photo AI check", "warn", f"{count} pothole(s) found, but " + " and ".join(problems) + "."))
        else:
            layers.append(layer("Photo AI check", "pass", f"{count} pothole(s) detected at {detection['confidence']}% confidence."))

    # ---- Layer 2: location + photo time -----------------------------------
    if (lat, lon) == (0.0, 0.0):
        layers.append(layer("Location check", "fail", "Coordinates 0,0 are not a real road location."))
    else:
        notes, status = [], "pass"
        if exif.get("lat") is not None:
            gap = haversine_m(lat, lon, exif["lat"], exif["lon"])
            if gap > EXIF_MAX_DISTANCE_M:
                status = "fail"
                notes.append(f"photo was taken {gap / 1000:.1f} km from the submitted location")
            else:
                notes.append(f"photo GPS matches ({gap:.0f} m apart)")
        else:
            # Browsers and chat apps often strip GPS from photos, so this is only a note.
            notes.append("photo has no GPS metadata, so the device location was used")
        if exif.get("taken") is not None:
            age = now - exif["taken"]
            if age > timedelta(days=7):
                status = "fail"
                notes.append(f"photo is {age.days} days old")
            elif age > timedelta(hours=24):
                if status == "pass":
                    status = "warn"
                notes.append("photo is more than 24 hours old")
        layers.append(layer("Location check", status, "; ".join(notes).capitalize() + "."))

    # ---- Layer 3: duplicates and crowd merge -------------------------------
    image_hash = dhash(image_path)
    conn = get_connection()
    merged_into, dup_status, dup_note = None, "pass", "New photo, new issue."
    rows = conn.execute(
        "SELECT id, image_hash, latitude, longitude, owner_username, status FROM road_reports"
    ).fetchall()
    own_ids = {r["report_id"] for r in conn.execute(
        "SELECT report_id FROM report_reporters WHERE username = ?", (username,)).fetchall()}
    for row in rows:
        if hamming(image_hash, row["image_hash"]) <= HASH_DUPLICATE_DISTANCE:
            if row["owner_username"] == username or row["id"] in own_ids:
                dup_status, dup_note = "fail", "You already submitted this photo."
                break
            dup_status, dup_note = "warn", "This photo matches one from another reporter."
    if dup_status != "fail":
        for row in rows:
            if row["status"] in OPEN_STATUSES and row["latitude"] and row["longitude"]:
                if haversine_m(lat, lon, float(row["latitude"]), float(row["longitude"])) <= MERGE_RADIUS_M:
                    merged_into = row["id"]
                    dup_status = "pass" if dup_status == "pass" else dup_status
                    dup_note = f"Same issue as complaint #{row['id']} (within {int(MERGE_RADIUS_M)} m). Merged instead of creating a duplicate."
                    break
    layers.append(layer("Duplicate and crowd check", dup_status, dup_note))

    # ---- Layer 4: trust score + anti-spam ----------------------------------
    trust = get_trust(username)
    day_ago = (now - timedelta(days=1)).isoformat(timespec="seconds")
    recent = conn.execute(
        "SELECT created_at FROM report_reporters WHERE username = ? AND created_at >= ? ORDER BY created_at DESC",
        (username, day_ago),
    ).fetchall()
    conn.close()
    if _is_blocked(trust) or trust["trust"] < BLOCKED_BELOW:
        layers.append(layer("Trust and spam check", "fail", f"Trust score {trust['trust']} is too low. Submissions are paused for 24 hours."))
    elif len(recent) >= DAILY_LIMIT:
        layers.append(layer("Trust and spam check", "fail", f"Daily limit of {DAILY_LIMIT} complaints reached."))
    elif recent and (now - datetime.fromisoformat(recent[0]["created_at"])).total_seconds() < COOLDOWN_SECONDS:
        layers.append(layer("Trust and spam check", "fail", f"Please wait {COOLDOWN_SECONDS} seconds between complaints."))
    elif trust["trust"] < TRUSTED_AT:
        layers.append(layer("Trust and spam check", "warn", f"Trust score {trust['trust']}. A supervisor will review this complaint."))
    else:
        layers.append(layer("Trust and spam check", "pass", f"Trust score {trust['trust']}. Trusted reporter."))

    # ---- decision -----------------------------------------------------------
    statuses = [item["status"] for item in layers]
    for status in statuses:
        penalty += {"fail": 40, "warn": 15}.get(status, 0)
    score = max(0, 100 - penalty)
    if "fail" in statuses:
        decision = "Rejected"
    elif merged_into:
        decision = "Merged"
    elif "warn" in statuses:
        decision = "Manual Review"
    else:
        decision = "Auto-Verified"
    first_fail = next((item for item in layers if item["status"] == "fail"), None)
    return {
        "layers": layers,
        "score": score,
        "decision": decision,
        "merged_into": merged_into,
        "image_hash": image_hash,
        "reason": first_fail["detail"] if first_fail else "",
    }
