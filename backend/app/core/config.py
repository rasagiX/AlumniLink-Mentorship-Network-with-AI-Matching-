from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "AlumniLink API"
    API_V1_PREFIX: str = "/api/v1"

    SECRET_KEY: str = "dev-only-insecure-secret-change-me-before-deploying"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days

    DATABASE_URL: str = "postgresql+psycopg2://alumnilink:alumnilink_dev_pw@localhost:5432/alumnilink"

    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    UPLOAD_DIR: str = "uploads"

    # ── College email restriction ──────────────────────────────────────────
    # Only students registering with this domain are allowed.
    # Set to "" to disable the restriction (e.g. for testing).
    COLLEGE_EMAIL_DOMAIN: str = "medhaviskillsuniversity.edu.in"

    # ── Cloudflare R2 ─────────────────────────────────────────────────────
    R2_ACCOUNT_ID: str = ""
    R2_ACCESS_KEY_ID: str = ""
    R2_SECRET_ACCESS_KEY: str = ""
    R2_BUCKET_NAME: str = ""
    R2_PUBLIC_BASE_URL: str = ""

    # ── Supabase Storage (free, no billing required) ───────────────────────
    # Get these from: Supabase dashboard → Project Settings → API
    #   SUPABASE_URL  = https://<project-ref>.supabase.co
    #   SUPABASE_SERVICE_KEY = your service_role secret key
    # Create a bucket named "alumnilink" in Supabase → Storage first.
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_KEY: str = ""
    SUPABASE_BUCKET: str = "alumnilink"

    # ── WebRTC video classes ───────────────────────────────────────────────
    VIDEO_TICKET_TTL_SECONDS: int = 3600  # 1 hour — long enough for full class
    # STUN is enough for local testing. Production NEEDS a TURN server too —
    # without it, users behind strict NATs / campus firewalls cannot connect.
    # List-valued settings are JSON in .env:
    #   STUN_URLS=["stun:stun.l.google.com:19302"]
    #   TURN_URLS=["turn:turn.example.com:3478"]
    STUN_URLS: list[str] = ["stun:stun.l.google.com:19302"]
    TURN_URLS: list[str] = []
    # Option A: static username + credential
    TURN_USERNAME: str = ""
    TURN_CREDENTIAL: str = ""
    # Option B (preferred — coturn `use-auth-secret`): HMAC-SHA1 short-lived
    # credentials derived per user. Takes priority over option A.
    TURN_SHARED_SECRET: str = ""
    TURN_CREDENTIAL_TTL_SECONDS: int = 6 * 60 * 60   # 6 hours

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def r2_enabled(self) -> bool:
        return bool(
            self.R2_ACCOUNT_ID
            and self.R2_ACCESS_KEY_ID
            and self.R2_SECRET_ACCESS_KEY
            and self.R2_BUCKET_NAME
        )

    @property
    def r2_endpoint_url(self) -> str:
        return f"https://{self.R2_ACCOUNT_ID}.r2.cloudflarestorage.com"

    @property
    def supabase_storage_enabled(self) -> bool:
        return bool(self.SUPABASE_URL and self.SUPABASE_SERVICE_KEY and self.SUPABASE_BUCKET)

    # ── Email notifications (smtplib — works like nodemailer) ─────────────
    # Add these in Render → Environment after generating a Gmail App Password.
    # Leave blank to disable email sending (app won't crash).
    SMTP_HOST:     str = "smtp.gmail.com"
    SMTP_PORT:     int = 587
    SMTP_USER:     str = ""   # your-gmail@gmail.com
    SMTP_PASSWORD: str = ""   # 16-char Gmail App Password
    FROM_EMAIL:    str = ""   # AlumniLink <your-gmail@gmail.com>

    @property
    def email_enabled(self) -> bool:
        return bool(self.SMTP_USER and self.SMTP_PASSWORD)
    # Groq free tier — get key at https://console.groq.com (no billing needed)
    GROQ_API_KEY: str = ""
    # LLM model for re-ranking (free on Groq)
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    # Candidates fetched via vector search before LLM re-ranks them
    AI_MATCH_CANDIDATES: int = 10
    # Final recommendations returned to the student
    AI_MATCH_TOP_K: int = 5
    # HuggingFace token — if set, uses HF Inference API for embeddings
    # (avoids loading 90MB model in RAM on small servers like Render free tier)
    # Get free token at https://huggingface.co/settings/tokens
    HF_TOKEN: str = ""


settings = Settings()
