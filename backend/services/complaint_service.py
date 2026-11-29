"""Complaint life-cycle: status changes, notifications and SLA escalation.

Status flow:  Received -> Verified -> Assigned -> In Progress -> Resolved
              (Rejected when a supervisor marks a complaint fake)

Every status change writes a history row and notifies *all* reporters linked to
the complaint (merged duplicates included).
"""

import json
import os
from datetime import datetime, timedelta

from database.database import get_connection
from services.verification_service import change_trust

ESCALATION_DAYS = float(os.environ.get("ESCALATION_DAYS", 7))
OPEN_STATUSES = ("Received", "Verified", "Assigned", "In Progress")
STATUS_ORDER = ["Received", "Verified", "Assigned", "In Progress", "Resolved"]


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def code(report_id):
    return f"RD-{1000 + int(report_id)}"


# ------------------------------------------------------------ notifications
def deliver(channel, username, message):
    """Single exit point for outgoing messages.

    Today it stores the message (shown in the app and in the SMS-style outbox).
    To send real SMS or WhatsApp, call Twilio / WhatsApp Business here using the
    user's phone number; nothing else in the project needs to change.
    """
    print(f"[{channel}] -> {username}: {message}")


def notify(username, report_id, message, channel="SMS"):
    conn = get_connection()
    conn.execute(
        "INSERT INTO notifications (username, report_id, message, channel, is_read, created_at) VALUES (?, ?, ?, ?, 0, ?)",
        (username, report_id, message, channel, now_iso()),
    )
    conn.commit()
    conn.close()
    deliver(channel, username, message)


def reporters_of(report_id):
    conn = get_connection()
    rows = conn.execute("SELECT DISTINCT username FROM report_reporters WHERE report_id = ?", (report_id,)).fetchall()
    owner = conn.execute("SELECT owner_username FROM road_reports WHERE id = ?", (report_id,)).fetchone()
    conn.close()
    names = {r["username"] for r in rows}
    if owner and owner["owner_username"]:
        names.add(owner["owner_username"])
    return sorted(names)


def notify_reporters(report_id, message):
    for username in reporters_of(report_id):
        notify(username, report_id, message)


def notify_staff(report_id, message):
    conn = get_connection()
    staff = conn.execute(
        "SELECT username FROM app_users WHERE role IN ('Maintenance Supervisor', 'Admin')"
    ).fetchall()
    conn.close()
    for row in staff:
        notify(row["username"], report_id, message, channel="Alert")


def list_notifications(username, limit=50):
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, report_id, message, channel, is_read, created_at FROM notifications "
        "WHERE username = ? ORDER BY id DESC LIMIT ?",
        (username, limit),
    ).fetchall()
    unread = conn.execute(
        "SELECT COUNT(*) FROM notifications WHERE username = ? AND is_read = 0", (username,)
    ).fetchone()[0]
    conn.close()
    items = [dict(r) for r in rows]
    for item in items:
        item["complaint_code"] = code(item["report_id"]) if item["report_id"] else None
    return items, unread


def mark_read(username, ids=None):
    conn = get_connection()
    if ids:
        marks = ",".join("?" for _ in ids)
        conn.execute(f"UPDATE notifications SET is_read = 1 WHERE username = ? AND id IN ({marks})", [username, *ids])
    else:
        conn.execute("UPDATE notifications SET is_read = 1 WHERE username = ?", (username,))
    conn.commit()
    conn.close()


# ------------------------------------------------------------ registration
def register_reporter(report_id, username):
    conn = get_connection()
    conn.execute(
        "INSERT INTO report_reporters (report_id, username, created_at) VALUES (?, ?, ?)",
        (report_id, username, now_iso()),
    )
    conn.commit()
    conn.close()


def add_history(report_id, status, note="", actor=""):
    conn = get_connection()
    conn.execute(
        "INSERT INTO status_history (report_id, status, note, actor, created_at) VALUES (?, ?, ?, ?, ?)",
        (report_id, status, note, actor, now_iso()),
    )
    conn.commit()
    conn.close()


def history_for(report_ids):
    if not report_ids:
        return {}
    marks = ",".join("?" for _ in report_ids)
    conn = get_connection()
    rows = conn.execute(
        f"SELECT report_id, status, note, actor, created_at FROM status_history WHERE report_id IN ({marks}) ORDER BY id",
        list(report_ids),
    ).fetchall()
    conn.close()
    grouped = {}
    for row in rows:
        grouped.setdefault(row["report_id"], []).append(dict(row))
    return grouped


def finalize_new_report(report_id, *, status, image_hash, verification, username):
    """Store verification output on a freshly saved report and tell the citizen."""
    conn = get_connection()
    conn.execute(
        """UPDATE road_reports SET status = ?, image_hash = ?, authenticity_score = ?, decision = ?,
           verification_json = ?, report_count = 1, created_at = ?, status_updated_at = ? WHERE id = ?""",
        (status, image_hash, verification["score"], verification["decision"],
         json.dumps(verification["layers"]), now_iso(), now_iso(), report_id),
    )
    conn.commit()
    conn.close()
    register_reporter(report_id, username)
    add_history(report_id, "Received", "Complaint registered", username)
    notify(username, report_id, f"Complaint registered successfully. Complaint ID: {code(report_id)}")
    if status == "Verified":
        add_history(report_id, "Verified", f"Auto-verified (authenticity {verification['score']}/100)", "system")
        notify(username, report_id, f"Your complaint {code(report_id)} is verified.")


def finalize_staff_report(report_id, image_hash):
    """Reports uploaded by supervisors/admins are analysis records: verified at once, no citizen to notify."""
    conn = get_connection()
    conn.execute(
        "UPDATE road_reports SET status = 'Verified', image_hash = ?, decision = 'Staff upload', report_count = 1, "
        "created_at = ?, status_updated_at = ? WHERE id = ?",
        (image_hash, now_iso(), now_iso(), report_id),
    )
    conn.commit()
    conn.close()
    add_history(report_id, "Verified", "Recorded by staff", "staff")


def merge_into(report_id, username, new_hash=None):
    conn = get_connection()
    conn.execute("UPDATE road_reports SET report_count = COALESCE(report_count, 1) + 1 WHERE id = ?", (report_id,))
    conn.commit()
    count = conn.execute("SELECT report_count FROM road_reports WHERE id = ?", (report_id,)).fetchone()[0]
    conn.close()
    register_reporter(report_id, username)
    add_history(report_id, "Merged", f"Another citizen reported the same issue ({count} reports)", username)
    notify(username, report_id,
           f"Complaint registered successfully. It matches {code(report_id)}, which now has {count} reports.")
    return count


# ---------------------------------------------------------------- workflow
def _get(report_id):
    conn = get_connection()
    row = conn.execute("SELECT * FROM road_reports WHERE id = ?", (report_id,)).fetchone()
    conn.close()
    return row


def _set_status(report_id, status, actor, note="", **extra):
    columns = {"status": status, "status_updated_at": now_iso(), **extra}
    assignments = ", ".join(f"{name} = ?" for name in columns)
    conn = get_connection()
    conn.execute(f"UPDATE road_reports SET {assignments} WHERE id = ?", [*columns.values(), report_id])
    conn.commit()
    conn.close()
    add_history(report_id, status, note, actor)


def apply_action(report_id, action, actor, *, worker_id=None, team=None):
    """Supervisor / admin actions. Returns (ok, message)."""
    report = _get(report_id)
    if report is None:
        return False, "Report not found."
    status = report["status"] or "Verified"
    label = code(report_id)

    if action == "verify":
        if status != "Received":
            return False, "Only complaints waiting for review can be verified."
        _set_status(report_id, "Verified", actor, "Verified genuine by supervisor")
        if report["owner_username"]:
            change_trust(report["owner_username"], delta=8)
        notify_reporters(report_id, f"Your complaint {label} is verified.")
        return True, f"{label} verified."

    if action == "fake":
        if status not in ("Received", "Verified"):
            return False, "Work has already started, so this complaint cannot be marked fake."
        _set_status(report_id, "Rejected", actor, "Marked fake after review", reject_reason="Marked fake by supervisor")
        owner = report["owner_username"]
        if owner:
            trust = change_trust(owner, delta=-25, warn=1)
            if trust["trust"] < 30:
                change_trust(owner, block_hours=24)
        notify_reporters(report_id, f"Complaint {label} could not be verified. Please retake a clear photo of the road.")
        return True, f"{label} marked as fake. Reporter trust score reduced."

    if action == "assign":
        if status != "Verified":
            return False, "Only verified complaints can be assigned."
        name, wid = (team or "").strip(), None
        if worker_id:
            conn = get_connection()
            worker = conn.execute("SELECT * FROM workers WHERE id = ?", (worker_id,)).fetchone()
            if worker:
                name, wid = worker["name"], worker["id"]
                conn.execute("UPDATE workers SET status = 'Assigned', task = ? WHERE id = ?",
                             (f"Repair {label}", worker["id"]))
                conn.commit()
            conn.close()
        if not name:
            return False, "Choose a worker or enter a team name."
        _set_status(report_id, "Assigned", actor, f"Assigned to {name}", assigned_team=name, assigned_worker_id=wid)
        notify_reporters(report_id, f"Work for {label} has been assigned to {name}.")
        return True, f"{label} assigned to {name}."

    if action == "start":
        if status != "Assigned":
            return False, "Assign the work before starting it."
        _set_status(report_id, "In Progress", actor, "Repair work started")
        notify_reporters(report_id, f"Authority is taking action on your complaint {label}.")
        return True, f"Work started on {label}."

    return False, "Unknown action."


def mark_resolved(report_id, actor, note="Road repaired", after_image=None):
    report = _get(report_id)
    if report is None:
        return False, "Report not found."
    if report["status"] != "In Progress":
        return False, "Only complaints that are in progress can be resolved."
    _set_status(report_id, "Resolved", actor, note, after_image=after_image, escalated=0)
    if report["assigned_worker_id"]:
        conn = get_connection()
        conn.execute("UPDATE workers SET status = 'Available' WHERE id = ?", (report["assigned_worker_id"],))
        conn.commit()
        conn.close()
    label = code(report_id)
    notify_reporters(report_id, f"Your complaint {label} has been resolved. The road has been repaired.")
    return True, f"{label} resolved."


def citizen_feedback(report_id, username, fixed):
    report = _get(report_id)
    if report is None or report["status"] != "Resolved":
        return False, "Feedback is only possible after a complaint is resolved."
    if username not in reporters_of(report_id):
        return False, "You did not report this issue."
    label = code(report_id)
    if fixed:
        add_history(report_id, "Resolved", f"{username} confirmed the repair", username)
        return True, "Thanks for confirming the repair."
    _set_status(report_id, "Verified", username, "Citizen says the road is not fixed. Reopened.", escalated=0)
    notify_staff(report_id, f"{label} was reopened: a citizen says the road is not fixed.")
    return True, "Complaint reopened for the authority."


# -------------------------------------------------------------- escalation
def created_at_of(row):
    for value, fmt in ((row["created_at"], None), (row["analysis_time"], "%d-%m-%Y %H:%M:%S")):
        if not value:
            continue
        try:
            return datetime.fromisoformat(value) if fmt is None else datetime.strptime(value, fmt)
        except ValueError:
            continue
    return datetime.now()


def age_days(row):
    return max(0.0, (datetime.now() - created_at_of(row)).total_seconds() / 86400)


def run_escalations():
    """Flag open complaints older than ESCALATION_DAYS (once) and alert staff.

    Records from before the complaint workflow existed (no created_at) are analysis history, not complaints, so they are skipped."""
    conn = get_connection()
    rows = conn.execute(
        f"SELECT * FROM road_reports WHERE status IN ({','.join('?' for _ in OPEN_STATUSES)}) AND COALESCE(escalated, 0) = 0 AND created_at IS NOT NULL",
        OPEN_STATUSES,
    ).fetchall()
    conn.close()
    count = 0
    for row in rows:
        days = age_days(row)
        if days > ESCALATION_DAYS:
            conn = get_connection()
            conn.execute("UPDATE road_reports SET escalated = 1 WHERE id = ?", (row["id"],))
            conn.commit()
            conn.close()
            add_history(row["id"], "Escalated", f"Pending for {days:.0f} days", "system")
            notify_staff(row["id"], f"ESCALATION: {code(row['id'])} has been pending for {days:.0f} days.")
            notify_reporters(row["id"], f"Your complaint {code(row['id'])} was escalated to a senior officer.")
            count += 1
    return count


def simulate_days(days):
    """Demo helper: pretend open complaints are `days` older so escalation can be shown live."""
    conn = get_connection()
    rows = conn.execute(
        f"SELECT * FROM road_reports WHERE created_at IS NOT NULL AND status IN ({','.join('?' for _ in OPEN_STATUSES)})", OPEN_STATUSES
    ).fetchall()
    for row in rows:
        shifted = created_at_of(row) - timedelta(days=days)
        conn.execute("UPDATE road_reports SET created_at = ? WHERE id = ?",
                     (shifted.isoformat(timespec="seconds"), row["id"]))
    conn.commit()
    conn.close()
    return len(rows)
