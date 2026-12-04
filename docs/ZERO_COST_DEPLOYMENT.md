# BloodConnect — Zero-Cost Cloud Deployment Guide

## Target Architecture (`$0` Budget)
- **Frontend:** Vercel Hobby (`frontend/`, Vite React SPA)
- **Backend:** Render Free (`backend/`, FastAPI + Uvicorn single worker)
- **Database:** TiDB Starter (`$0` spending limit, TLS v1.3 required)
- **Email OTP:** Brevo Free API (HTTPS `v3/smtp/email`, 300 emails/day)

Localhost MySQL (`localhost:3306`) and Gmail SMTP (`smtp.gmail.com:587`) remain the default when `DB_SSL_ENABLED=false` and `EMAIL_PROVIDER=smtp`.

---

## 1. Database (TiDB Starter)
- **URL Normalization:** `normalize_database_url()` converts `mysql://` → `mysql+pymysql://` and strips unsupported `ssl-mode` query params in both SQLAlchemy (`database.py`) and Alembic (`alembic/env.py`).
- **TLS:** Set `DB_SSL_ENABLED=true` (enforces `ssl.CERT_REQUIRED` + `check_hostname=True`). On macOS local CLI use `DB_SSL_CA=/etc/ssl/cert.pem`; on Linux/Render leave `DB_SSL_CA` empty to use the system CA bundle.
- **Pooling:** `DB_POOL_RECYCLE=280` with `pool_pre_ping=True`.
- **Schema:** Tested & migrated to Alembic head `a1b2c3d4e5f6` (15 tables).

## 2. Backend (Render Free via `render.yaml`)
- **Root Directory:** `backend`
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`
- **Health Check:** `/api/health`
- **Required Render Env Vars:**
  - `DATABASE_URL` (`mysql+pymysql://<user>:<pass>@<host>:4000/blood_donor_db`)
  - `DB_SSL_ENABLED=true`, `DB_POOL_RECYCLE=280`
  - `SECRET_KEY` (strong random 32+ char secret)
  - `CORS_ORIGINS` & `APP_URL` (your Vercel production URL)
  - `TRUSTED_PROXY_IPS=127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10`
  - `EMAIL_PROVIDER=brevo`, `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`

## 3. Frontend (Vercel Hobby)
- **Root Directory:** `frontend`
- **SPA Routing:** Configured in `frontend/vercel.json` (`/(.*) -> /index.html`).
- **Required Vercel Env Vars (Build-Time):**
  - `VITE_API_BASE_URL=https://<your-render-service>.onrender.com/api`
  - `VITE_APP_URL=https://<your-vercel-app>.vercel.app`
