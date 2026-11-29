# Deployment guide

Goal: put the project on **GitHub**, then host it **free** on **Hugging Face Spaces**.

## Why Hugging Face Spaces (and not Render / Vercel / Netlify)?

Your backend loads PyTorch + a YOLO model, which needs roughly 1 GB+ of RAM.

| Platform (free tier) | Verdict |
| --- | --- |
| **Hugging Face Spaces (Docker, CPU basic)** | **Use this.** 2 vCPU and 16 GB RAM free, built for ML apps, runs your Dockerfile as-is. |
| Render free web service | 512 MB RAM: PyTorch + YOLO will very likely run out of memory. |
| Vercel / Netlify | Static or serverless only: cannot run Flask + PyTorch. |

**Limitations to know about (free tier):**
- The Space goes to sleep after ~48 hours without visitors and wakes up on the next visit (about a minute).
- The disk is **not permanent**. On every restart or redeploy the app returns to the data stored in the repo
  (the 8 demo reports, the demo users, 5 starter workers). Reports/workers created while the site is
  running are lost on restart. That is fine for a project demonstration. For permanent data you would
  need paid persistent storage or an external database.

---

## Part 1 - Push the project to GitHub

Do this once on your computer (PowerShell, inside the project folder that contains `backend`, `frontend` and `Dockerfile`).

### 1. Install Git and Git LFS
Install Git for Windows from https://git-scm.com (Git LFS is included), then:
```powershell
git --version
git lfs install
```

### 2. Create an empty repository on GitHub
1. Sign in at https://github.com → **+** (top right) → **New repository**.
2. Name: `ai-road-health-monitoring`. Keep it **Public** (or Private). 
3. Do **not** tick "Add README / .gitignore / license". Click **Create repository**.

### 3. Commit and push
```powershell
git init -b main
git config user.name "Your Name"
git config user.email "you@example.com"
git add .
git status          # check: no .venv, node_modules, .env files are listed
git commit -m "AI Road Health Monitoring: full-stack app"
git remote add origin https://github.com/<your-github-username>/ai-road-health-monitoring.git
git push -u origin main
```
When asked to log in, use your GitHub account (a browser window opens) or a Personal Access Token as the password.
Refresh the GitHub page: your code is online. (`best.pt` shows as an LFS file, which is expected.)

> Never commit a real `.env` file. `.gitignore` already blocks it.

---

## Part 2 - Deploy on Hugging Face Spaces (free)

### 1. Create the account, token and Space
1. Sign up at https://huggingface.co.
2. Create an access token: **Settings → Access Tokens → Create new token → type "Write"**. Copy it (you only see it once).
3. Go to https://huggingface.co/new-space and fill in:
   - **Space name:** `ai-road-health` 
   - **SDK:** **Docker** → **Blank**
   - **Hardware:** **CPU basic · 2 vCPU · 16 GB · FREE**
   - **Visibility:** Public
   - Click **Create Space**.

### 2. Push the same code to the Space
```powershell
git remote add space https://huggingface.co/spaces/<your-hf-username>/ai-road-health
git push space main --force
```
Username = your Hugging Face username; password = the **write token** from step 1.

### 3. Set the secret key (important)
In the Space: **Settings → Variables and secrets → New secret**
- Name: `FLASK_SECRET_KEY`
- Value: a long random text. Generate one with: `python -c "import secrets; print(secrets.token_hex(32))"`

The Space restarts automatically.

### 4. Wait for the build, then open the site
Open the **App** tab / **Logs**. The first build takes about 5-10 minutes (it installs PyTorch). When the status shows **Running**,
open the **direct URL**:

```
https://<your-hf-username>-ai-road-health.hf.space
```
Use this direct link rather than the preview on the huggingface.co page: login cookies are blocked inside embedded frames.

Sign in with `supervisor` / `Supervisor@123`, upload a road image from `backend/sample_images/`, and check Dashboard, Reports, Analytics, Map and Workers.

---

## Part 3 (optional) - Auto-deploy whenever you push to GitHub

1. GitHub repo → **Settings → Secrets and variables → Actions**
   - **Secrets** tab → New repository secret: `HF_TOKEN` = your Hugging Face write token.
   - **Variables** tab → New repository variable: `HF_USERNAME` = your HF username, and `HF_SPACE` = `ai-road-health`.
2. From now on `git push origin main` updates GitHub and redeploys the Space automatically
   (workflow: `.github/workflows/sync-to-hf.yml`, visible in the **Actions** tab).

---

## Updating the site later
```powershell
git add .
git commit -m "Describe the change"
git push origin main      # GitHub (and the Space, if Part 3 is set up)
git push space main       # only if you did NOT set up Part 3
```

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Push to Hugging Face rejected: "binary files" / "file larger than 10 MB" | Run `git lfs install`, then `git lfs migrate import --include="*.pt,*.jpg,*.jpeg,*.png,*.db" --everything` and push again with `--force`. |
| Build fails while installing packages | Open the Space **Logs** tab, read the last red lines, fix `backend/requirements.txt`, push again. |
| Login works then you are logged out immediately | You are using the embedded preview. Use the direct `*.hf.space` link. Also make sure `FLASK_SECRET_KEY` is set. |
| First upload is slow | The Space was asleep or is running on CPU; the first YOLO call can take 10-30 s. |
| Data disappeared | Expected on the free tier after a restart (see limitations above). |
| Place search says "temporarily unavailable" | The free OpenStreetMap Nominatim service is rate-limited; wait a moment and retry. |
