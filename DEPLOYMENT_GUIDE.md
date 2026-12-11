# AI CLIP STUDIO — Lifetime Free Live Deployment Guide
## (GitHub Pages + Render Free + Neon PostgreSQL + Cloudflare R2)

This setup costs **\$0/month** permanently (within free-tier limits).

---

### Step 1: Create Free Neon PostgreSQL Database (Lifetime Free)
1. Sign up at [https://neon.tech](https://neon.tech) (Free plan, no expiry).
2. Create a project named `ai-clip-studio`.
3. Copy the **Connection String** (looks like `postgresql://neondb_owner:...@ep-....neon.tech/neondb?sslmode=require`).

---

### Step 2: Create Free Cloudflare R2 Bucket (Recommended for Permanent Clips)
*(Render Free does not keep local disk files across restarts/sleeps. Connecting Cloudflare R2 gives 10 GB/month free permanent MP4 storage.)*
1. In Cloudflare Dashboard → **R2 Object Storage** → Create Bucket (`ai-clip-studio`).
2. Under **Manage R2 API Tokens**, create an API token with **Object Read & Write** permissions and note:
   - `S3_ENDPOINT_URL`: `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`
   - `S3_BUCKET`: `ai-clip-studio`
   - `S3_ACCESS_KEY_ID` & `S3_SECRET_ACCESS_KEY`

---

### Step 3: Push Code to GitHub
```powershell
cd C:\Users\HP\.gemini\antigravity\scratch\ai-clip-studio
git init -b main
git config user.name "Your Name"
git config user.email "you@example.com"
git add .
git commit -m "AI CLIP STUDIO ready for free cloud deployment"
git remote add origin https://github.com/<your-username>/ai-clip-studio.git
git push -u origin main
```

---

### Step 4: Deploy Free Backend on Render (`render.yaml`)
1. Go to [https://dashboard.render.com](https://dashboard.render.com) → **New + → Blueprint**.
2. Select your `ai-clip-studio` GitHub repository (`render.yaml` uses `plan: free` automatically).
3. Fill in the prompted environment variables:
   - `DATABASE_URL`: your Neon PostgreSQL connection string
   - `ADMIN_PASSWORD`: choose a strong administrator password
   - `CORS_ORIGINS`: `https://<your-github-username>.github.io`
   - `FRONTEND_URL`: `https://<your-github-username>.github.io/ai-clip-studio`
   - `BACKEND_URL`: your Render service URL (after creation, e.g., `https://aiclip-backend.onrender.com`)
   - `YOUTUBE_API_KEY`: optional YouTube Data API v3 key
   - If using Cloudflare R2: set `STORAGE_BACKEND=s3` and enter `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`.

---

### Step 5: Deploy Free Frontend on GitHub Pages
1. In your GitHub repo → **Settings → Secrets and variables → Actions → Variables** → **New repository variable**:
   - Name: `BACKEND_API_URL`
   - Value: `https://<your-render-service>.onrender.com`
2. Go to **Settings → Pages → Build and deployment → Source** → select **GitHub Actions**.
3. Go to **Actions → Deploy Frontend to GitHub Pages → Run workflow** (or push any commit to `main`).
4. Your live site is now permanently online at:
   `https://<your-github-username>.github.io/ai-clip-studio/`

> **Free-Tier Notes:**
> - Render Free sleeps after 15 minutes of inactivity (first request wakes it in ~30–50s).
> - Render Free has 512 MB RAM, so keep uploads concise (under ~150–250 MB, 720p recommended).
> - Set `STORAGE_BACKEND=s3` (Cloudflare R2) so clips are never lost when Render Free sleeps or restarts.
