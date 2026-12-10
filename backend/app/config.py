import os
from dataclasses import dataclass
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent
BACKEND_ROOT = APP_ROOT.parent
PROJECT_ROOT = BACKEND_ROOT.parent
IS_VERCEL = os.getenv("VERCEL") == "1"
DEFAULT_RUNTIME_ROOT = Path("/tmp/bpf-tracker") if IS_VERCEL else BACKEND_ROOT


def _load_dotenv_file(env_path: Path) -> None:
    """Populate os.environ from project .env without overriding non-empty host/CI secrets."""
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
                val = val[1:-1]
            if key and not os.environ.get(key):
                os.environ[key] = val
    except Exception:
        pass


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


_load_dotenv_file(PROJECT_ROOT / ".env")


@dataclass
class Settings:
    port: int = _env_int("PORT", 4000)
    node_env: str = os.getenv("NODE_ENV", "development").strip()
    db_path: str = os.getenv("DB_PATH", str(DEFAULT_RUNTIME_ROOT / "data" / "tracker.sqlite"))
    upload_dir: str = os.getenv("UPLOAD_DIR", str(DEFAULT_RUNTIME_ROOT / "uploads"))
    backup_dir: str = os.getenv("BACKUP_DIR", str(DEFAULT_RUNTIME_ROOT / "backups"))
    client_dist_dir: str = str(PROJECT_ROOT / "client" / "dist")
    allowed_email_domain: str = os.getenv(
        "ALLOWED_EMAIL_DOMAIN",
        os.getenv("ALLOWED_EMAIL_DOMAINS", "@bipolarfactory.com,@gmail.com"),
    )
    otp_ttl_minutes: int = _env_int("OTP_TTL_MINUTES", 10)
    session_ttl_hours: int = _env_int("SESSION_TTL_HOURS", 24)
    expose_dev_otp: bool = os.getenv("EXPOSE_DEV_OTP", "false").strip().lower() == "true"
    auth_secret: str = os.getenv("AUTH_SECRET", "").strip()

    # Mistral AI OCR & Structured Extraction Agent
    mistral_api_key: str = os.getenv("MISTRAL_API_KEY", "").strip()
    mistral_api_base_url: str = os.getenv("MISTRAL_API_BASE_URL", "https://api.mistral.ai").strip()
    mistral_ocr_model: str = os.getenv("MISTRAL_OCR_MODEL", "mistral-ocr-latest").strip()
    mistral_extract_model: str = os.getenv("MISTRAL_EXTRACT_MODEL", "mistral-small-latest").strip()
    mistral_timeout_seconds: float = _env_float("MISTRAL_TIMEOUT_SECONDS", 60.0)

    # Gmail / SMTP & Notification Providers
    email_provider: str = os.getenv("EMAIL_PROVIDER", "smtp").strip().lower()
    smtp_host: str = os.getenv("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    smtp_port: int = _env_int("SMTP_PORT", 587)
    smtp_security: str = os.getenv("SMTP_SECURITY", "auto").strip().lower() or "auto"
    smtp_user: str = os.getenv("SMTP_USER", "").strip() or os.getenv("SMTP_USERNAME", "").strip()
    smtp_app_password: str = os.getenv("SMTP_APP_PASSWORD", "").strip() or os.getenv("SMTP_PASSWORD", "").strip()
    gmail_sender_address: str = os.getenv("GMAIL_SENDER_ADDRESS", "").strip() or os.getenv("EMAIL_FROM", "").strip()
    sms_provider: str = os.getenv("SMS_PROVIDER", "console").strip().lower()
    gmail_client_id: str = os.getenv("GMAIL_CLIENT_ID", "").strip()
    gmail_client_secret: str = os.getenv("GMAIL_CLIENT_SECRET", "").strip()
    gmail_refresh_token: str = os.getenv("GMAIL_REFRESH_TOKEN", "").strip()

    @property
    def allowed_email_domains(self) -> tuple[str, ...]:
        domains: list[str] = []
        for raw in self.allowed_email_domain.split(","):
            item = raw.strip().lower()
            if not item:
                continue
            if not item.startswith("@"):
                item = f"@{item}"
            if item not in domains:
                domains.append(item)
        return tuple(domains) or ("@bipolarfactory.com", "@gmail.com")

    # Read-only Zoho Books OAuth
    zoho_client_id: str = os.getenv("ZOHO_CLIENT_ID", "")
    zoho_client_secret: str = os.getenv("ZOHO_CLIENT_SECRET", "")
    zoho_refresh_token: str = os.getenv("ZOHO_REFRESH_TOKEN", "")
    zoho_org_id: str = os.getenv("ZOHO_ORG_ID", "")
    zoho_domain: str = os.getenv("ZOHO_DOMAIN", "https://www.zohoapis.in")
    zoho_accounts_domain: str = os.getenv("ZOHO_ACCOUNTS_DOMAIN", "https://accounts.zoho.in")
    zoho_sync_interval_seconds: int = int(os.getenv("ZOHO_SYNC_INTERVAL_SECONDS", str(15 * 60)))

    # External Skills & Scripts
    claude_read_api_key: str = os.getenv("CLAUDE_READ_API_KEY", "bpf-claude-readonly-dev-key")
    po_extractor_script: str = os.getenv("PO_EXTRACTOR_SCRIPT", "")


settings = Settings()
