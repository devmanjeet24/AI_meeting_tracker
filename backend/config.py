import os
from dotenv import load_dotenv

load_dotenv()


class Config:

    GROQ_API_KEY = os.getenv("GROQ_API_KEY")
    MONGO_URI = os.getenv("MONGO_URI")
    JWT_SECRET = os.getenv("JWT_SECRET")

    MAX_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB
    MAX_NOTES_CHARS = 120_000           # keeps one AI request a sane size

    # ---- Audio to notes (Groq speech-to-text) ----
    MAX_AUDIO_BYTES = 25 * 1024 * 1024  # Groq's free-tier file limit
    STT_MODEL = os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo")     # the cheaper, faster one
    AUDIO_UPLOADS_PER_HOUR = 6          # per person
    # The Groq free tier is shared by the whole app (one API key) and has audio-seconds-per-day limits that I
    # could not read exactly, so we stop well below the figures seen in docs (28,800 s/day).
    AUDIO_SECONDS_PER_DAY_WORKSPACE = int(os.getenv("AUDIO_SECONDS_PER_DAY_WORKSPACE", "7200"))     # 2 h
    AUDIO_SECONDS_PER_DAY_TOTAL = int(os.getenv("AUDIO_SECONDS_PER_DAY_TOTAL", "21600"))            # 6 h

    # Used to build invite links shown to the owner (copy and send).
    FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
    INVITE_TTL_DAYS = 7

    # ---- Email (all optional; with nothing set the app works and just skips emails) ----
    # Option A, local/dev: Gmail SMTP with an App Password.
    SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER")
    SMTP_APP_PASSWORD = os.getenv("SMTP_APP_PASSWORD")
    # Option B, deployed on Render free (SMTP ports are blocked there): Brevo HTTP API.
    BREVO_API_KEY = os.getenv("BREVO_API_KEY")
    MAIL_FROM = os.getenv("MAIL_FROM") or os.getenv("SMTP_USER")
    MAIL_FROM_NAME = os.getenv("MAIL_FROM_NAME", "AI Meeting Tracker")

    # Shared secret for POST /jobs/reminders (called by a free external cron). Unset = endpoint disabled.
    CRON_SECRET = os.getenv("CRON_SECRET")

    PASSWORD_RESET_TTL_MINUTES = 60

    # New accounts must confirm their email before the app emails them (only enforced when email is
    # actually configured, or DEV_LOG_EMAILS is on). Accounts that already exist count as verified.
    REQUIRE_EMAIL_VERIFICATION = os.getenv("REQUIRE_EMAIL_VERIFICATION", "1") != "0"
    EMAIL_VERIFY_TTL_HOURS = 24

    # Key that encrypts secrets stored in the database (two-factor secrets). Set your own long random
    # string in production; if unset a key is derived from JWT_SECRET (then changing JWT_SECRET would make
    # stored 2FA secrets unreadable).
    DATA_ENCRYPTION_KEY = os.getenv("DATA_ENCRYPTION_KEY")
    # Google sign-in. Leave GOOGLE_CLIENT_ID unset to switch the whole feature off.
    GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
    # Google Meet links made automatically (needs the client SECRET too: the server exchanges the code).
    GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")
    # Must be listed under "Authorized redirect URIs" of the OAuth client in Google Cloud, exactly as written.
    GOOGLE_REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:5001/google/oauth/callback")
    # Test-only: a JWKS file that replaces Google's public keys. It is honoured ONLY when MONGO_URI=mock
    # (the throw-away in-memory database), so it can never weaken a real deployment.
    GOOGLE_TEST_JWKS_FILE = os.getenv("GOOGLE_TEST_JWKS_FILE")
    TWOFA_CHALLENGE_MINUTES = 5
    TWOFA_MAX_ATTEMPTS_PER_CHALLENGE = 5
    TWOFA_MAX_FAILURES_PER_15_MIN = 10
    # Dev only: when email is NOT configured, print outgoing mail (incl. reset links) to the server log.
    DEV_LOG_EMAILS = os.getenv("DEV_LOG_EMAILS") == "1"
    MAX_REQUEST_BYTES = 3 * 1024 * 1024

    # In-memory rate limiting (set RATE_LIMIT_ENABLED=0 to switch off, e.g. in tests).
    RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "1") != "0"


for _name in ("MONGO_URI", "GROQ_API_KEY", "JWT_SECRET"):
    if not getattr(Config, _name):
        raise RuntimeError(f"Missing {_name} in backend/.env (see .env.example)")
