# AI Meeting Tracker

Upload or paste meeting notes and the AI (Groq) generates a summary, decisions and action items.
Stack: React (Vite) + Flask + MongoDB.

## Requirements
- Python 3.12 or 3.13 (3.14+ is not supported by some dependencies)
- Node.js 18+
- A MongoDB database (Atlas or local) and a Groq API key

## Backend
```bash
cd backend
cp .env.example .env        # then fill in your values
python3.13 -m venv venv
source venv/bin/activate    # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py               # http://localhost:5000
```
On macOS, port 5000 may be used by AirPlay Receiver. Either turn it off
(System Settings > General > AirDrop & Handoff > AirPlay Receiver) or run
`PORT=5001 python app.py` and set `VITE_API_BASE_URL` accordingly.

Environment variables (`backend/.env`):

| Name | Description |
|---|---|
| `MONGO_URI` | MongoDB connection string |
| `GROQ_API_KEY` | Groq API key |
| `JWT_SECRET` | Long random string used to sign login tokens |
| `GROQ_MODEL` | Optional. Defaults to `openai/gpt-oss-20b` |
| `FRONTEND_URL` | Optional. Public frontend URL used to build invite links (default `http://localhost:5173`) |
| `CORS_ORIGINS` | Allowed frontend origin(s). If unset only `localhost:5173` is allowed |
| `TRUST_PROXY` | Set to `1` behind a proxy (Render) so rate limiting sees real client IPs |
| `GROQ_STT_MODEL` | Optional. Speech-to-text model for audio notes (default `whisper-large-v3-turbo`) |
| `AUDIO_SECONDS_PER_DAY_WORKSPACE`, `AUDIO_SECONDS_PER_DAY_TOTAL` | Optional. Daily audio allowance per workspace (default 2 hours) and for the whole app (default 6 hours), to stay inside Groq's free tier |
| `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | Optional. With `GOOGLE_CLIENT_ID` they turn on automatic Google Meet links (see below). Keep the secret out of git and chat |
| `GOOGLE_CLIENT_ID` | Optional. Turns on "Sign in with Google" (see below). Leave unset to switch it off |
| `DATA_ENCRYPTION_KEY` | Optional. A long random string that encrypts two-step-verification secrets in the database. Set it once and never change it (if unset it is derived from `JWT_SECRET`). `render.yaml` generates one |
| `REQUIRE_EMAIL_VERIFICATION` | Optional, default on. New accounts must confirm their email before the app emails them (only applies when email is configured). Set `0` to turn off |

## Tests
```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest -q     # uses an in-memory database, no keys needed
```

## Frontend
```bash
cd frontend
cp .env.example .env        # VITE_API_BASE_URL must point to the backend
npm install
npm run dev                 # http://localhost:5173
```
Production build: `npm run build` (output in `frontend/dist`).

## Usage
1. Create an account and sign in.
2. Open **New Meeting**, paste your notes or upload a `.txt` file, and create the meeting.
3. Or press **Record**, or upload an audio file (mp3, m4a, wav, webm, ogg, flac; up to 25 MB), and the speech is turned into text you can fix before it is analysed.
4. Review the summary and decisions under **Meeting History**.
5. Track tasks under **Action Items** (edit owner and deadline, change status).

Each workspace is private. Roles (Owner, Admin, Manager, Member) decide who can invite people, create
meetings, assign tasks and change task status; see **Team** in the app. Invites are links you copy and send.

## Google sign-in (optional, free)
Without this the app works with email and password only. To add the "Continue with Google" button you create a free
OAuth client in Google Cloud (about 10 minutes). Menu names change now and then, so follow the idea if a label differs.

1. Open https://console.cloud.google.com/ and create a project (any name).
2. **OAuth consent screen** (newer console: *Google Auth Platform*): choose **External**, enter an app name and your email.
   Keep the default scopes (email, profile, openid): you do not need to add any.
3. While the app is in **Testing**, only the Gmail addresses listed under **Test users** can sign in: add yours. To let anyone
   sign in, press **Publish app** (basic sign-in scopes should not need Google's review, but check Google's current rules).
4. **Credentials > Create credentials > OAuth client ID > Web application**. Under **Authorized JavaScript origins** add
   `http://localhost:5173` and your Vercel URL (no trailing slash). No redirect URI is needed. Copy the **Client ID**.
5. Put the same Client ID in two places and restart: `GOOGLE_CLIENT_ID=...` in `backend/.env` and `VITE_GOOGLE_CLIENT_ID=...` in
   `frontend/.env`. On Render add `GOOGLE_CLIENT_ID`; on Vercel add `VITE_GOOGLE_CLIENT_ID` and redeploy.

How accounts are matched: a person who already has an account with the same email gets it linked (their password stays
and, if they turned on two-step verification, the app still asks for the code). A Google-only account has no password until
the person creates one under Profile (needed for two-step verification and account deletion).

## Google Meet links made automatically (optional, free)
Managers can tick **Create a Google Meet link for me** while scheduling. It needs the same Google Cloud project as Google
sign-in, plus a few extra settings (menu names change now and then):

1. **APIs & Services > Library**: search **Google Calendar API** and press **Enable**.
2. **Google Auth Platform > Data Access > Add or remove scopes**: add `https://www.googleapis.com/auth/calendar.events` and save.
3. **Clients >** your web client **> Authorized redirect URIs**: add `http://localhost:5001/google/oauth/callback`
   (and, when deployed, `https://<your-api>.onrender.com/google/oauth/callback`). It must match `GOOGLE_REDIRECT_URI` exactly.
4. Copy the **Client secret** into `backend/.env` as a proper line: `GOOGLE_CLIENT_SECRET=...` (never paste it in a chat or commit it).
5. Restart the backend. **Profile > Google Calendar > Connect** (managers and above). While the app is in Google's "Testing"
   state you will see "Google hasn't verified this app": choose Advanced > Continue (only your listed test users can).

How it behaves: the Meet link is created on the organiser's own calendar, with no guests and no emails from Google (the app's own
invitations still go out). Rescheduling or cancelling by the organiser updates or deletes that event. If Google is down or the
permission expired, the meeting is still scheduled without a link and you are told why. A repeating series shares one link.
Google's testing mode can expire the permission after about 7 days **[verify]**; the card then shows "Reconnect needed".

## Deployment (Render + Vercel, all free tiers)

Do these in order. Nothing here costs money, but free tiers have limits (see the end).

**1. Database.** MongoDB Atlas free cluster. Network Access: allow `0.0.0.0/0` (Render has no fixed IP).

**2. Backend on Render** (Web Service, free). Connect the repo; `render.yaml` already holds the settings
(root `backend`, `pip install -r requirements.txt`, `gunicorn app:app --bind 0.0.0.0:$PORT --timeout 120 --workers 2`).
Set these environment variables:

| Variable | Value |
|---|---|
| `MONGO_URI` | your Atlas connection string |
| `GROQ_API_KEY` | your Groq key |
| `CORS_ORIGINS` | your Vercel URL, e.g. `https://my-app.vercel.app` (no trailing slash) |
| `FRONTEND_URL` | the same Vercel URL (used in invite and password-reset links) |
| `JWT_SECRET`, `CRON_SECRET`, `TRUST_PROXY` | filled in automatically by `render.yaml` |
| `BREVO_API_KEY`, `MAIL_FROM` | optional, for email (see below) |

**3. Frontend on Vercel.** Root directory `frontend`, framework preset Vite. Set `VITE_API_BASE_URL` to the Render URL
(no trailing slash). `vercel.json` already rewrites all routes to the app.

**4. Check it.** Open the Vercel URL, register (you become the Owner of your workspace), then visit
`https://<your-api>.onrender.com/` and confirm it answers `{"message": "AI Meeting Tracker API Running..."}`.

**5. Email (optional).** The app works without email: invites show a copy-link and password reset needs email, so set it up
if you want "Forgot password". Render's free web services block outbound SMTP ports, so Gmail SMTP only works on your own
computer. For the deployed app use Brevo's HTTP API: create a free Brevo account, verify a sender address, create an API key,
then set `BREVO_API_KEY` and `MAIL_FROM` (the verified sender) on Render. Check Brevo's current free limits first. This path
has not been tested against the real service.

**6. Reminders (optional).** Task and meeting reminders need something to call `POST /jobs/reminders`, because a sleeping
free server cannot run timers. `.github/workflows/reminders.yml` does it every 30 minutes for free. In your GitHub repo add two
secrets (Settings > Secrets and variables > Actions): `BACKEND_URL` (the Render URL) and `CRON_SECRET` (copy it from Render's
environment tab). GitHub may delay scheduled runs and can pause them on repositories with no activity.

**Weekly summary email (optional).** `.github/workflows/digest.yml` calls `POST /jobs/digest` every Monday using the same two GitHub secrets. It only emails people who have open tasks, upcoming meetings or finished tasks, never twice within 6 days, and each person can switch it off on their Profile page. It needs email to be configured (see step 5).

**CI.** `.github/workflows/tests.yml` runs the backend tests and a frontend build on every push and pull request.

**Free-tier limits to know about**
- Render free web services sleep after a period of inactivity; the first request after that takes up to about a minute.
- Groq's free tier is rate limited; the app shows a clear error instead of crashing when the AI is unavailable.
- Atlas free clusters have a small storage quota.
- Check each provider's current terms; they change.
