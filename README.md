---
title: AI Road Health Monitoring
emoji: 🛣️
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---

# AI Road Health Monitoring System

Full-stack web app that detects potholes in road photos with a trained **YOLO** model, converts the
count into a road-health score / condition / severity / recommendation, stores everything in
**SQLite**, and shows it on a dashboard, reports list, analytics charts and a Leaflet map.

| Layer | Tech |
| --- | --- |
| Frontend | React 19, Vite, Tailwind CSS, Chart.js, Leaflet |
| Backend | Flask 3 (REST API, sessions, role-based access), Ultralytics YOLO, OpenCV, Pillow |
| Database | SQLite (`backend/database/road_health.db`) |
| Deployment | Single Docker container (Flask serves the API **and** the built React app) |

## How the pieces connect

```
Browser (React)  ──/api/*──►  Flask (gunicorn)  ──►  YOLO model (best.pt)
      ▲                              │
      └── same domain: React files ◄─┤──►  SQLite file  +  uploads/ results/ images
```

In production there is only **one** server and one URL, so there are no CORS problems and the login
cookie just works. In development, Vite (port 5173) proxies `/api/*` to Flask (port 5000).

## Demo accounts

| Role | Username | Password |
| --- | --- | --- |
| Reporter | `reporter` | `Reporter@123` |
| Maintenance Supervisor | `supervisor` | `Supervisor@123` |
| Admin | `admin` | `Admin@123` |

Demo credentials only. See "Before sharing publicly" below.

## Run locally (Windows PowerShell)

Requirements: Python 3.10+, Node.js 20.19+ (or 22), Git.

```powershell
# 1) Backend
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install torch torchvision          # CPU is fine
pip install -r requirements.txt
Copy-Item .env.example .env            # then set FLASK_SECRET_KEY inside .env
py app.py                              # http://127.0.0.1:5000

# 2) Frontend (second terminal)
cd frontend
npm ci
npm run dev                            # http://localhost:5173
```

Open **http://localhost:5173** and sign in. Everything (login, upload + YOLO detection, reports,
analytics, map, workers, admin activity log) is live against the SQLite database.

### Run the production build locally (same as the deployed version)

```powershell
cd frontend; npm ci; npm run build; cd ..
Copy-Item -Recurse -Force frontend\dist backend\static_dist
cd backend; $env:APP_ENV="production"; $env:SESSION_COOKIE_SECURE="false"; py app.py
# open http://127.0.0.1:5000  (React + API from one server)
```

Or with Docker: `docker build -t road-health .` then `docker run -p 7860:7860 -e FLASK_SECRET_KEY=change-me -e SESSION_COOKIE_SECURE=false road-health` and open http://localhost:7860.

## Complaint workflow, messages and fake-complaint detection (v2)

A Reporter's upload is now a **complaint** that moves through
`Received -> Verified -> Assigned -> In Progress -> Resolved` (or `Rejected`).
Every step sends the reporter a message (bell icon + **Messages** page, SMS-style).

| Moment | Message |
| --- | --- |
| Complaint submitted | "Complaint registered successfully. Complaint ID: RD-1009" |
| Verified | "Your complaint RD-1009 is verified." |
| Supervisor starts work | "Authority is taking action on your complaint RD-1009." |
| Resolved | "Your complaint RD-1009 has been resolved. The road has been repaired." |

**Four verification layers run on every Reporter upload** (`backend/services/verification_service.py`):

1. **Photo AI** - your YOLO model must find potholes; blurry or low-confidence photos go to review.
2. **Location** - photo GPS (EXIF) must be within 500 m of the submitted point; photos older than 24 h are flagged, older than 7 days rejected. No EXIF GPS is only a note, because browsers and chat apps strip it.
3. **Duplicate / crowd** - perceptual hash catches re-used photos; reports within 30 m of an open complaint are **merged** and every reporter is notified.
4. **Trust + spam** - trust score (starts at 70), 5 complaints/day, 60 s cooldown.

Decision: any fail -> **Rejected** (first time is a warning only) - any warning or trust < 70 -> **Manual Review**
- otherwise **Auto-Verified**. A supervisor can mark a complaint fake (trust -25) or genuine (trust +8).
Trust below 30 pauses submissions for 24 hours. Open complaints older than 7 days are **escalated** and staff are alerted.
When resolving, the supervisor can upload an *after* photo; the YOLO model re-counts potholes and warns if they are still there.

New API routes: `GET /notifications`, `POST /notifications/read`, `GET /me/trust`, `POST /reports/<id>/status`
(`verify | fake | assign | start`), `POST /reports/<id>/resolve`, `POST /reports/<id>/feedback`, `POST /demo/simulate-days` (Admin).
Tunable with env vars: `DEFAULT_TRUST`, `COMPLAINT_DAILY_LIMIT`, `COMPLAINT_COOLDOWN_SECONDS`, `MERGE_RADIUS_M`,
`EXIF_MAX_DISTANCE_M`, `BLUR_THRESHOLD`, `ESCALATION_DAYS`.

**Messages are stored and shown in the app.** To send real SMS/WhatsApp, add the provider call in `deliver()` in
`backend/services/complaint_service.py`. Run the workflow test (no GPU needed): `cd backend && python tests/test_complaint_flow.py`.

**Demo script:** sign in as `reporter` -> submit a pothole photo -> see the messages -> sign in as `supervisor` -> assign,
start, resolve -> the reporter gets each message. Mark one complaint fake to watch the trust score drop to 45, so the next
complaint goes to Manual Review. As `admin`, press "simulate +8 days" on Reports to show escalation.

## Roles

- **Reporter** – submit road reports, see only their own reports and images.
- **Maintenance Supervisor** – dashboard, all reports, map, analytics, workers.
- **Admin** – everything above plus login & activity history.

## Environment variables

| Variable | Purpose | Default |
| --- | --- | --- |
| `FLASK_SECRET_KEY` | Signs login sessions. **Set a long random value in production.** | random per start |
| `APP_ENV` | `production` turns off debug and enables secure cookies | `development` |
| `SESSION_COOKIE_SECURE` | `true` only works over https | `true` in production |
| `ALLOWED_ORIGINS` | Extra origins allowed to call the API (only if frontend is hosted elsewhere) | none |
| `ROAD_HEALTH_DB` | Path of the SQLite file | `backend/database/road_health.db` |
| `PORT` | Port to listen on | `5000` (Docker: `7860`) |

## Deploy

See **[DEPLOYMENT.md](DEPLOYMENT.md)** for the GitHub push and the free Hugging Face Spaces deployment.

## Before sharing publicly

- The login page prints the demo passwords so evaluators can sign in. If the site will be public for
  a long time, change those passwords (or remove the "Demo access details" block in `frontend/src/pages/Login.jsx`).
- Detection results are estimates from a model and fixed rules (pothole count only); they must be
  verified on site. The model's accuracy has not been formally measured.
- Uploaded photos may contain people or number plates; only upload images you may share.

## Project structure

```
backend/   app.py  auth.py  security.py  routes/  services/  utils/  database/  weights/best.pt
frontend/  src/pages  src/components  src/context  src/routes  vite.config.js
Dockerfile  DEPLOYMENT.md  .github/workflows/sync-to-hf.yml
```
