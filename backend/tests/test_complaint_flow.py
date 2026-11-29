"""End-to-end test of the complaint workflow. YOLO is stubbed so no GPU/torch is needed.

Run:  cd backend && python tests/test_complaint_flow.py
"""
import io, os, sys, tempfile, types, random

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
tmp = tempfile.mkdtemp()
os.environ.update(ROAD_HEALTH_DB=os.path.join(tmp, "t.db"), COMPLAINT_COOLDOWN_SECONDS="0",
                  BLUR_THRESHOLD="0", FLASK_SECRET_KEY="test")

# ---- stub the YOLO service (the real one needs torch + best.pt) ----
FAKE = {"count": 2}
stub = types.ModuleType("services.detection_service")
def detect_potholes(path):
    out = "detected_" + os.path.basename(path)
    os.makedirs("results", exist_ok=True)
    open(os.path.join("results", out), "wb").write(b"x")
    n = FAKE["count"]
    return {"count": n, "score": 90 if n else 100, "condition": "Good", "severity": "Low", "confidence": 72.5,
            "recommendation": "ok", "analysis_time": "now", "result_image": out}
stub.detect_potholes = detect_potholes
sys.modules["services.detection_service"] = stub

from PIL import Image, ImageDraw
import app as appmod
c1, c2, c3 = (appmod.app.test_client() for _ in range(3))

def photo(seed):
    r = random.Random(seed)
    img = Image.new("RGB", (160, 120), (90, 90, 90)); d = ImageDraw.Draw(img)
    for _ in range(25):
        x, y = r.randint(0, 150), r.randint(0, 110)
        d.rectangle([x, y, x + r.randint(5, 40), y + r.randint(5, 40)], fill=tuple(r.randint(0, 255) for _ in range(3)))
    b = io.BytesIO(); img.save(b, "JPEG"); b.seek(0); return b

def login(c, u, p, role):
    r = c.post("/api/auth/login", json={"username": u, "password": p, "role": role}); assert r.status_code == 200, r.json

def upload(c, seed, lat, lon, name="Test Road"):
    return c.post("/api/upload", data={"image": (photo(seed), "p.jpg"), "roadName": name, "area": "Powai",
                                       "latitude": str(lat), "longitude": str(lon)}, content_type="multipart/form-data")

def notes(c): return [n["message"] for n in c.get("/api/notifications").json["notifications"]]
ok = lambda cond, msg: (print(("PASS " if cond else "FAIL ") + msg), cond or sys.exit(1))

login(c1, "reporter", "Reporter@123", "Reporter")
login(c2, "supervisor", "Supervisor@123", "Maintenance Supervisor")
login(c3, "admin", "Admin@123", "Admin")

# 1 new trusted complaint -> auto-verified + 2 messages
r = upload(c1, 1, 19.1176, 72.9060); j = r.json
ok(r.status_code == 200 and j["decision"] == "Merged" or j["decision"] in ("Auto-Verified", "Manual Review"), f"first complaint decision={j.get('decision')}")
code = j["complaint_code"]; rid = j["complaint_id"]
ok(any("registered successfully" in m and code in m for m in notes(c1)), "citizen got 'registered successfully' message")
ok(j["status"] == "Verified", "trusted reporter is auto-verified")

# 2 same photo again (location far enough) -> duplicate rejected, warning only
r = upload(c1, 1, 19.20, 72.99); j = r.json
ok(r.status_code == 422 and "already submitted" in j["message"], "same photo by same user is rejected")
ok("warning" in j, "first rejection is a warning")

# 3 zero potholes -> rejected
FAKE["count"] = 0
r = upload(c1, 2, 19.30, 73.0); ok(r.status_code == 422 and "no road damage" in r.json["message"].lower(), "no damage found -> rejected")
FAKE["count"] = 2

# 4 other citizen, different photo, ~10 m away -> merged
login(c3, "admin", "Admin@123", "Admin")
conn_user = appmod.app.test_client()
from database.database import get_connection
from werkzeug.security import generate_password_hash
c = get_connection(); c.execute("INSERT INTO app_users (username,display_name,role,password_hash,created_at) VALUES ('citizen2','Citizen Two','Reporter',?, 'now')", (generate_password_hash("Pass@1234"),)); c.commit(); c.close()
login(conn_user, "citizen2", "Pass@1234", "Reporter")
r = upload(conn_user, 3, 19.11765, 72.90605); j = r.json
ok(j["decision"] == "Merged" and j["complaint_code"] == code and j["report_count"] == 2, "second citizen's report merged into same complaint")

# 5 EXIF too far / fake location
img = Image.new("RGB", (160, 120), (120, 40, 40)); ImageDraw.Draw(img).rectangle([10, 10, 90, 60], fill=(1, 200, 9))
ex = Image.Exif(); gps = ex.get_ifd(0x8825)
gps[1], gps[2], gps[3], gps[4] = "N", (28.0, 36.0, 0.0), "E", (77.0, 12.0, 0.0)   # Delhi
b = io.BytesIO(); img.save(b, "JPEG", exif=ex); b.seek(0)
r = conn_user.post("/api/upload", data={"image": (b, "d.jpg"), "roadName": "X", "area": "Y", "latitude": "19.5", "longitude": "72.5"}, content_type="multipart/form-data")
ok(r.status_code == 422 and "km from the submitted location" in r.json["message"], "photo GPS in Delhi vs Mumbai location is rejected")

# 6 supervisor flow with notifications
sup = c2
ok(sup.post(f"/api/reports/{rid}/status", json={"action": "start"}).status_code == 409, "cannot start before assign")
wid = sup.get("/api/workers/").json[0]["id"]
ok(sup.post(f"/api/reports/{rid}/status", json={"action": "assign", "worker_id": wid}).status_code == 200, "assign worker")
ok(sup.post(f"/api/reports/{rid}/status", json={"action": "start"}).status_code == 200, "start work")
m1 = notes(c1); m2 = notes(conn_user)
ok(any("taking action on your complaint" in m for m in m1), "reporter 1 told 'authority is taking action'")
ok(any("taking action on your complaint" in m for m in m2), "merged reporter 2 told as well")
# resolve with after photo that still shows potholes -> needs override
FAKE["count"] = 2
r = sup.post(f"/api/reports/{rid}/resolve", data={"image": (photo(9), "a.jpg")}, content_type="multipart/form-data")
ok(r.status_code == 409 and r.json.get("needs_override"), "after photo still shows potholes -> blocked")
FAKE["count"] = 0
r = sup.post(f"/api/reports/{rid}/resolve", data={"image": (photo(10), "a.jpg")}, content_type="multipart/form-data")
ok(r.status_code == 200 and r.json["ai_checked"] and r.json["after"] == 0, "after photo clean -> resolved by AI check")
ok(any("has been resolved" in m for m in notes(c1)), "citizen told road repaired")
# citizen says not fixed -> reopened
ok(c1.post(f"/api/reports/{rid}/feedback", json={"fixed": False}).status_code == 200, "citizen reopens")
st = [r for r in c1.get("/api/reports").json["reports"] if r["id"] == rid][0]
ok(st["status"] == "Verified" and len(st["history"]) >= 6, "status back to Verified, history kept")

# 7 fake marking lowers trust
FAKE["count"] = 3
j = upload(c1, 20, 19.4, 72.8).json
fid = j["complaint_id"]
before = c1.get("/api/me/trust").json["trust"]
ok(sup.post(f"/api/reports/{fid}/status", json={"action": "fake"}).status_code == 200, "supervisor marks fake")
ok(c1.get("/api/me/trust").json["trust"] == before - 25, "trust score reduced by 25")
ok(any("could not be verified" in m for m in notes(c1)), "citizen told complaint not verified")

# 8 escalation after +8 days
ok(c3.post("/api/demo/simulate-days", json={"days": 8}).status_code == 200, "admin simulates +8 days")
rep = [r for r in sup.get("/api/reports").json["reports"] if r["id"] == rid][0]
ok(rep["escalated"], "pending complaint escalated")
ok(any("ESCALATION" in m for m in notes(sup)), "supervisor got escalation alert")

# 9 roles
ok(c1.post(f"/api/reports/{rid}/status", json={"action": "verify"}).status_code == 403, "reporter cannot change status")
print("\nALL CHECKS PASSED")
