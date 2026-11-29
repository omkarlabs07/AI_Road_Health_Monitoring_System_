"""Notifications, complaint status updates, repair verification and demo helpers."""

import os
import uuid

from flask import Blueprint, jsonify, request, session
from PIL import Image

from auth import require_roles
from database.database import get_connection
from services import complaint_service as cs
from services.detection_service import detect_potholes
from services.verification_service import get_trust

complaint_bp = Blueprint("complaints", __name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
STAFF = ("Maintenance Supervisor", "Admin")


def fail(message, status=400, **extra):
    return jsonify({"success": False, "message": message, **extra}), status


# ------------------------------------------------------------ notifications
@complaint_bp.route("/notifications", methods=["GET"])
@require_roles("Reporter", "Maintenance Supervisor", "Admin")
def get_notifications():
    limit = max(1, min(int(request.args.get("limit", 50) or 50), 100))
    items, unread = cs.list_notifications(session["username"], limit)
    return jsonify({"success": True, "notifications": items, "unread": unread})


@complaint_bp.route("/notifications/read", methods=["POST"])
@require_roles("Reporter", "Maintenance Supervisor", "Admin")
def read_notifications():
    data = request.get_json(silent=True) or {}
    ids = [int(i) for i in data.get("ids", []) if str(i).isdigit()]
    cs.mark_read(session["username"], ids or None)
    return jsonify({"success": True})


@complaint_bp.route("/me/trust", methods=["GET"])
@require_roles("Reporter")
def my_trust():
    trust = get_trust(session["username"])
    return jsonify({"success": True, "trust": trust["trust"], "warnings": trust["warnings"],
                    "blocked_until": trust["blocked_until"]})


# ---------------------------------------------------------- status updates
@complaint_bp.route("/reports/<int:report_id>/status", methods=["POST"])
@require_roles(*STAFF)
def update_status(report_id):
    data = request.get_json(silent=True) or {}
    worker_id = data.get("worker_id")
    ok, message = cs.apply_action(
        report_id,
        str(data.get("action", "")),
        session["username"],
        worker_id=int(worker_id) if str(worker_id or "").isdigit() else None,
        team=str(data.get("team", ""))[:80],
    )
    return (jsonify({"success": True, "message": message}) if ok else fail(message, 409))


@complaint_bp.route("/reports/<int:report_id>/resolve", methods=["POST"])
@require_roles(*STAFF)
def resolve_report(report_id):
    """Resolve a complaint. An 'after' photo is checked by the same YOLO model."""
    conn = get_connection()
    report = conn.execute("SELECT * FROM road_reports WHERE id = ?", (report_id,)).fetchone()
    conn.close()
    if report is None:
        return fail("Report not found.", 404)
    if report["status"] != "In Progress":
        return fail("Only complaints that are in progress can be resolved.", 409)

    force = request.form.get("force") == "true"
    after_file = request.files.get("image")
    after_result, note = None, "Road repaired"
    before = report["potholes"] or 0

    if after_file and after_file.filename:
        try:
            img = Image.open(after_file).convert("RGB")
        except Exception:
            return fail("Unable to read the after photo. Please upload a valid image.")
        path = os.path.join(UPLOAD_FOLDER, f"after_{uuid.uuid4().hex[:8]}.jpg")
        img.save(path, "JPEG", quality=92)
        try:
            after_result = detect_potholes(path)
        except Exception:
            return fail("Unable to analyze the after photo. Try another image.", 500)
        after = after_result["count"]
        if before and after >= before and not force:
            return fail(
                f"The AI still sees {after} pothole(s) in the after photo (before: {before}). "
                "The road may not be repaired yet.",
                409, needs_override=True, before=before, after=after,
            )
        note = f"AI repair check: potholes {before} -> {after}"

    ok, message = cs.mark_resolved(
        report_id, session["username"], note,
        after_image=after_result["result_image"] if after_result else None,
    )
    if not ok:
        return fail(message, 409)
    return jsonify({
        "success": True, "message": message,
        "ai_checked": bool(after_result),
        "before": before, "after": after_result["count"] if after_result else None,
    })


@complaint_bp.route("/reports/<int:report_id>/feedback", methods=["POST"])
@require_roles("Reporter")
def report_feedback(report_id):
    data = request.get_json(silent=True) or {}
    ok, message = cs.citizen_feedback(report_id, session["username"], bool(data.get("fixed")))
    return (jsonify({"success": True, "message": message}) if ok else fail(message, 409))


# --------------------------------------------------------------- demo tool
@complaint_bp.route("/demo/simulate-days", methods=["POST"])
@require_roles("Admin")
def simulate_days():
    """Demo only: make open complaints look N days older to show SLA escalation live."""
    data = request.get_json(silent=True) or {}
    days = max(1, min(int(data.get("days", 8) or 8), 60))
    moved = cs.simulate_days(days)
    escalated = cs.run_escalations()
    return jsonify({"success": True, "message": f"Aged {moved} open complaint(s) by {days} days. {escalated} escalated."})
