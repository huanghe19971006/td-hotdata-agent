import base64
import hashlib
import os
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

ENCRYPTOR_PASSWORD = os.getenv("ENCRYPTOR_PASSWORD", "").strip()
_JASYPT_PREFIX = "ENC("
_JASYPT_SUFFIX = ")"
_JASYPT_SALT_LENGTH = 16
_JASYPT_IV_LENGTH = 16
_JASYPT_DKLEN = 32
_JASYPT_ITERATIONS = 1000


def is_encrypted_value(value: str | None) -> bool:
    return bool(value) and value.startswith(_JASYPT_PREFIX) and value.endswith(_JASYPT_SUFFIX)


def _extract_encrypted_payload(value: str) -> str:
    return value[len(_JASYPT_PREFIX) : -len(_JASYPT_SUFFIX)]


@lru_cache(maxsize=128)
def _decrypt_jasypt_payload(payload: str, password: str) -> str:
    raw = base64.b64decode(payload)
    minimum_length = _JASYPT_SALT_LENGTH + _JASYPT_IV_LENGTH + 1
    if len(raw) < minimum_length:
        raise ValueError("encrypted payload is too short")

    salt = raw[:_JASYPT_SALT_LENGTH]
    iv = raw[_JASYPT_SALT_LENGTH : _JASYPT_SALT_LENGTH + _JASYPT_IV_LENGTH]
    ciphertext = raw[_JASYPT_SALT_LENGTH + _JASYPT_IV_LENGTH :]
    key = hashlib.pbkdf2_hmac(
        "sha512",
        password.encode("utf-8"),
        salt,
        _JASYPT_ITERATIONS,
        dklen=_JASYPT_DKLEN,
    )

    decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()
    padding_length = padded[-1]
    if padding_length < 1 or padding_length > 16:
        raise ValueError("invalid padding length")
    if not padded.endswith(bytes([padding_length]) * padding_length):
        raise ValueError("invalid padding bytes")
    return padded[:-padding_length].decode("utf-8")


def resolve_secret_value(value: str | None, *, variable_name: str) -> str:
    raw_value = (value or "").strip()
    if not is_encrypted_value(raw_value):
        return raw_value
    if not ENCRYPTOR_PASSWORD:
        raise ValueError(
            f"{variable_name} uses ENC(...) but ENCRYPTOR_PASSWORD is not configured."
        )
    try:
        return _decrypt_jasypt_payload(
            _extract_encrypted_payload(raw_value),
            ENCRYPTOR_PASSWORD,
        )
    except Exception as exc:
        raise ValueError(f"Failed to decrypt {variable_name}: {exc}") from exc


def _default_hot_social_python() -> str:
    venv_python = BASE_DIR / ".venv" / "bin" / "python"
    if venv_python.exists():
        return str(venv_python)
    return sys.executable or "python3"


class VertexConfig:
    SERVICE_ACCOUNT_PATH = os.getenv(
        "GOOGLE_SERVICE_ACCOUNT_PATH",
        str(BASE_DIR / "amberstar-gemini-tf-8f17538b0c44.json"),
    )
    VERTEX_AI_REGION = os.getenv("VERTEX_AI_REGION", "us-central1")
    CURRENT_MODEL = os.getenv("VERTEX_AI_MODEL", "gemini-2.5-flash")


class ApiConfig:
    HOST = os.getenv("API_HOST", "0.0.0.0")
    PORT = int(os.getenv("API_PORT", "8101"))
    RELOAD = os.getenv("API_RELOAD", "false").strip().lower() in {"1", "true", "yes", "on"}


class LoggingConfig:
    LEVEL = os.getenv("LOG_LEVEL", "CRITICAL").strip().upper()
    AI_IO_ENABLED = os.getenv("LOG_AI_IO_ENABLED", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    AI_IO_MAX_CHARS = int(os.getenv("LOG_AI_IO_MAX_CHARS", "20000"))
    LAST30DAYS_IO_ENABLED = os.getenv("LOG_LAST30DAYS_IO_ENABLED", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    FACEBOOK_GEMINI_IO_ENABLED = os.getenv("LOG_FACEBOOK_GEMINI_IO_ENABLED", "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


class FeatureConfig:
    AI_FEATURES_ENABLED = os.getenv("AI_FEATURES_ENABLED", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    DEMO_DATA_ENABLED = os.getenv("DEMO_DATA_ENABLED", "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


class FrontendConfig:
    CORS_ALLOW_ORIGINS = tuple(
        item.strip()
        for item in os.getenv(
            "CORS_ALLOW_ORIGINS",
            "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:4173,http://localhost:4173",
        ).split(",")
        if item.strip()
    )
    CORS_ALLOW_ORIGIN_REGEX = os.getenv(
        "CORS_ALLOW_ORIGIN_REGEX",
        r"^https?://(localhost|127\.0\.0\.1|0\.0\.0\.0)(:\d+)?$",
    ).strip() or None


@dataclass(frozen=True)
class DatabaseProfile:
    name: str
    host: str
    port: int
    database: str
    user: str
    password: str
    charset: str
    connect_timeout_seconds: int

    @property
    def masked_dsn(self) -> str:
        masked_user = self.user if not is_encrypted_value(self.user) else "<encrypted>"
        return (
            f"mysql://{masked_user}:***@{self.host}:{self.port}/{self.database}"
            f"?charset={self.charset}"
        )

    def validate(self) -> None:
        required_fields = {
            "host": self.host,
            "database": self.database,
            "user": self.user,
        }
        missing_fields = [
            field_name for field_name, value in required_fields.items() if not (value or "").strip()
        ]
        if missing_fields:
            joined = ", ".join(missing_fields)
            raise ValueError(
                f"Database profile '{self.name}' is missing required settings: {joined}"
            )


class DatabaseConfig:
    ACTIVE_PROFILE = os.getenv("DB_ACTIVE_PROFILE", "local").strip().lower() or "local"
    AUTO_CREATE_TABLES = os.getenv("DB_AUTO_CREATE_TABLES", "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    DEFAULT_CHARSET = os.getenv("DB_CHARSET", "utf8mb4")
    DEFAULT_CONNECT_TIMEOUT_SECONDS = int(os.getenv("DB_CONNECT_TIMEOUT_SECONDS", "10"))

    LOCAL = DatabaseProfile(
        name="local",
        host=os.getenv("DB_LOCAL_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_LOCAL_PORT", "3306")),
        database=os.getenv("DB_LOCAL_DATABASE", "adasset"),
        user=os.getenv("DB_LOCAL_USER", "root"),
        password=os.getenv("DB_LOCAL_PASSWORD", ""),
        charset=os.getenv("DB_LOCAL_CHARSET", DEFAULT_CHARSET),
        connect_timeout_seconds=int(
            os.getenv(
                "DB_LOCAL_CONNECT_TIMEOUT_SECONDS",
                str(DEFAULT_CONNECT_TIMEOUT_SECONDS),
            )
        ),
    )

    TEST = DatabaseProfile(
        name="test",
        host=os.getenv("DB_TEST_HOST", ""),
        port=int(os.getenv("DB_TEST_PORT", "3306")),
        database=os.getenv("DB_TEST_DATABASE", ""),
        user=os.getenv("DB_TEST_USER", ""),
        password=os.getenv("DB_TEST_PASSWORD", ""),
        charset=os.getenv("DB_TEST_CHARSET", DEFAULT_CHARSET),
        connect_timeout_seconds=int(
            os.getenv(
                "DB_TEST_CONNECT_TIMEOUT_SECONDS",
                str(DEFAULT_CONNECT_TIMEOUT_SECONDS),
            )
        ),
    )

    PROD = DatabaseProfile(
        name="prod",
        host=os.getenv("DB_PROD_HOST", ""),
        port=int(os.getenv("DB_PROD_PORT", "3306")),
        database=os.getenv("DB_PROD_DATABASE", ""),
        user=os.getenv("DB_PROD_USER", ""),
        password=os.getenv("DB_PROD_PASSWORD", ""),
        charset=os.getenv("DB_PROD_CHARSET", DEFAULT_CHARSET),
        connect_timeout_seconds=int(
            os.getenv(
                "DB_PROD_CONNECT_TIMEOUT_SECONDS",
                str(DEFAULT_CONNECT_TIMEOUT_SECONDS),
            )
        ),
    )

    @classmethod
    def profiles(cls) -> dict[str, DatabaseProfile]:
        return {
            cls.LOCAL.name: cls.LOCAL,
            cls.TEST.name: cls.TEST,
            cls.PROD.name: cls.PROD,
        }

    @classmethod
    def get_profile(cls, profile_name: str | None = None) -> DatabaseProfile:
        name = (profile_name or cls.ACTIVE_PROFILE).strip().lower()
        try:
            profile = cls.profiles()[name]
        except KeyError as exc:
            supported = ", ".join(sorted(cls.profiles()))
            raise ValueError(f"Unsupported DB profile: {name}. Supported: {supported}") from exc
        profile.validate()
        return profile


class WorkflowConfig:
    DEFAULT_PLATFORM = os.getenv("DEFAULT_PLATFORM", "facebook")
    DEFAULT_MARKET = os.getenv("DEFAULT_MARKET", "ph")
    DEFAULT_ASSET_TYPE = os.getenv("DEFAULT_ASSET_TYPE", "image")


class HotNewsConfig:
    DEFAULT_LOOKBACK_DAYS = int(os.getenv("HOT_NEWS_DEFAULT_LOOKBACK_DAYS", "1"))
    DEFAULT_LIMIT = int(os.getenv("HOT_NEWS_DEFAULT_LIMIT", "10"))
    DEFAULT_CATEGORIES = tuple(
        item.strip()
        for item in os.getenv(
            "HOT_NEWS_DEFAULT_CATEGORIES",
            "finance,consumption,entertainment,technology",
        ).split(",")
        if item.strip()
    )
    GOOGLE_NEWS_BASE_URL = os.getenv(
        "HOT_NEWS_GOOGLE_NEWS_BASE_URL",
        "https://news.google.com/rss/search",
    )
    GOOGLE_NEWS_LOCALE = os.getenv("HOT_NEWS_GOOGLE_NEWS_LOCALE", "en-PH")
    GOOGLE_NEWS_REGION = os.getenv("HOT_NEWS_GOOGLE_NEWS_REGION", "PH")
    GOOGLE_NEWS_CEID = os.getenv("HOT_NEWS_GOOGLE_NEWS_CEID", "PH:en")
    REQUEST_TIMEOUT_SECONDS = int(os.getenv("HOT_NEWS_REQUEST_TIMEOUT_SECONDS", "20"))
    GOOGLE_TRENDS_BROWSER_CHANNEL = os.getenv("GOOGLE_TRENDS_BROWSER_CHANNEL", "").strip() or None
    OUTPUT_DIR = os.getenv("HOT_NEWS_OUTPUT_DIR", "data/processed/hot_news")
    SOURCE_PRIORITY = tuple(
        item.strip().lower()
        for item in os.getenv(
            "HOT_NEWS_SOURCE_PRIORITY",
            (
                "businessworld,philstar,inquirer,rappler,gma,abs-cbn,"
                "manila bulletin,bloomberg,cnn philippines,tech in asia"
            ),
        ).split(",")
        if item.strip()
    )
    SOURCE_EXCLUDE = tuple(
        item.strip().lower()
        for item in os.getenv(
            "HOT_NEWS_SOURCE_EXCLUDE",
            "facebook.com,x.com,twitter.com,youtube.com,reddit.com",
        ).split(",")
        if item.strip()
    )


class HotSocialConfig:
    DEFAULT_LOOKBACK_DAYS = int(os.getenv("HOT_SOCIAL_DEFAULT_LOOKBACK_DAYS", "1"))
    DEFAULT_LIMIT = int(os.getenv("HOT_SOCIAL_DEFAULT_LIMIT", "10"))
    DEFAULT_TOPIC = os.getenv(
        "HOT_SOCIAL_DEFAULT_TOPIC",
        (
            "Philippines inflation fuel GCash Maya entertainment technology trends "
            "for credit loan advertising inspiration"
        ),
    )
    DEFAULT_SOURCES = tuple(
        item.strip().lower()
        for item in os.getenv(
            "HOT_SOCIAL_DEFAULT_SOURCES",
            "tiktok",
        ).split(",")
        if item.strip()
    )
    LAST30DAYS_SCRIPT_PATH = os.getenv(
        "HOT_SOCIAL_LAST30DAYS_SCRIPT_PATH",
        "",
    )
    LAST30DAYS_PYTHON = os.getenv("HOT_SOCIAL_LAST30DAYS_PYTHON", _default_hot_social_python())
    LAST30DAYS_SAVE_DIR = os.getenv(
        "HOT_SOCIAL_LAST30DAYS_SAVE_DIR",
        "data/processed/last30days",
    )
    OUTPUT_DIR = os.getenv("HOT_SOCIAL_OUTPUT_DIR", "data/processed/hot_social")
    RUN_TIMEOUT_SECONDS = int(os.getenv("HOT_SOCIAL_RUN_TIMEOUT_SECONDS", "300"))
    QUICK_MODE = os.getenv("HOT_SOCIAL_QUICK_MODE", "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


class AiPublicTrendsConfig:
    ENABLED = os.getenv("AI_PUBLIC_TRENDS_ENABLED", "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    MODEL = os.getenv("AI_PUBLIC_TRENDS_MODEL", VertexConfig.CURRENT_MODEL)
    DEFAULT_LOOKBACK_DAYS = int(os.getenv("AI_PUBLIC_TRENDS_DEFAULT_LOOKBACK_DAYS", "14"))
    FACEBOOK_CANDIDATE_LIMIT = int(os.getenv("AI_PUBLIC_TRENDS_FACEBOOK_CANDIDATE_LIMIT", "100"))
    FACEBOOK_EVIDENCE_BATCH_SIZE = int(os.getenv("AI_PUBLIC_TRENDS_FACEBOOK_EVIDENCE_BATCH_SIZE", "8"))
    DEFAULT_PLATFORMS = tuple(
        item.strip().lower()
        for item in os.getenv(
            "AI_PUBLIC_TRENDS_DEFAULT_PLATFORMS",
            "google,x,facebook",
        ).split(",")
        if item.strip()
    )
    REQUEST_TIMEOUT_SECONDS = int(os.getenv("AI_PUBLIC_TRENDS_REQUEST_TIMEOUT_SECONDS", "120"))
    MAX_OUTPUT_TOKENS = int(os.getenv("AI_PUBLIC_TRENDS_MAX_OUTPUT_TOKENS", "8192"))
    MIN_CONFIDENCE = float(os.getenv("AI_PUBLIC_TRENDS_MIN_CONFIDENCE", "0.55"))
    REQUIRE_SOURCE_URL = os.getenv("AI_PUBLIC_TRENDS_REQUIRE_SOURCE_URL", "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    STRICT_OFFICIAL_SOURCES = os.getenv(
        "AI_PUBLIC_TRENDS_STRICT_OFFICIAL_SOURCES",
        "false",
    ).strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    REPAIR_INCOMPLETE_ITEMS = os.getenv(
        "AI_PUBLIC_TRENDS_REPAIR_INCOMPLETE_ITEMS",
        "true",
    ).strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


class CombinedHotdataConfig:
    OUTPUT_DIR = os.getenv("HOT_COMBINED_OUTPUT_DIR", "data/processed/hot_combined")


class RetentionConfig:
    HOTDATA_RETENTION_DAYS = max(1, int(os.getenv("HOTDATA_RETENTION_DAYS", "30")))
    HOTDATA_RETENTION_CLEANUP_TIME = os.getenv("HOTDATA_RETENTION_CLEANUP_TIME", "03:30").strip() or "03:30"


class ProviderConfig:
    IMAGE_STORAGE_MODE = os.getenv("IMAGE_STORAGE_MODE", "database").strip().lower()
    OPENAI_IMAGE_MODEL = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-2")
    GEMINI_IMAGE_MODEL = os.getenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image-preview")
    DEFAULT_IMAGE_PROVIDER = os.getenv("DEFAULT_IMAGE_PROVIDER", GEMINI_IMAGE_MODEL)
    DEFAULT_SUPPORTED_IMAGE_PROVIDERS = ",".join(
        (
            OPENAI_IMAGE_MODEL,
            "openai",
            "openai_images",
            "jimeng",
            GEMINI_IMAGE_MODEL,
            "vertex_gemini",
            "vertex_gemini_images",
        )
    )

    SUPPORTED_IMAGE_PROVIDERS = tuple(
        item.strip()
        for item in os.getenv(
            "SUPPORTED_IMAGE_PROVIDERS",
            DEFAULT_SUPPORTED_IMAGE_PROVIDERS,
        ).split(",")
        if item.strip()
    )
    OPENAI_IMAGE_API_KEY = os.getenv("OPENAI_IMAGE_API_KEY", "")
    OPENAI_IMAGE_BASE_URL = os.getenv("OPENAI_IMAGE_BASE_URL", "https://api.openai.com/v1")
    OPENAI_IMAGE_FILE_EXTENSION = os.getenv("OPENAI_IMAGE_FILE_EXTENSION", "png")
    OPENAI_IMAGE_OUTPUT_FORMAT = os.getenv("OPENAI_IMAGE_OUTPUT_FORMAT", "png")
    OPENAI_IMAGE_QUALITY = os.getenv("OPENAI_IMAGE_QUALITY", "medium")
    OPENAI_IMAGE_BACKGROUND = os.getenv("OPENAI_IMAGE_BACKGROUND", "opaque")
    OPENAI_IMAGE_MODERATION = os.getenv("OPENAI_IMAGE_MODERATION", "auto")
    OPENAI_IMAGE_OUTPUT_COMPRESSION = os.getenv("OPENAI_IMAGE_OUTPUT_COMPRESSION", "")
    OPENAI_IMAGE_SIZE_SPECS = os.getenv(
        "OPENAI_IMAGE_SIZE_SPECS",
        "1_1:1080x1080,1.91_1:1200x628,9_16:1080x1920",
    )
    OPENAI_IMAGE_REQUEST_TIMEOUT_SECONDS = int(
        os.getenv("OPENAI_IMAGE_REQUEST_TIMEOUT_SECONDS", "180")
    )
    OPENAI_IMAGE_LOGO_PATH = os.getenv("OPENAI_IMAGE_LOGO_PATH", "logo.png")
    JIMENG_GENERATE_URL = os.getenv("JIMENG_GENERATE_URL", "https://visual.volcengineapi.com")
    JIMENG_REQ_KEY = os.getenv("JIMENG_REQ_KEY", "")
    JIMENG_ACCESS_KEY_ID = os.getenv("JIMENG_ACCESS_KEY_ID", "")
    JIMENG_SECRET_ACCESS_KEY = os.getenv("JIMENG_SECRET_ACCESS_KEY", "")
    JIMENG_SECURITY_TOKEN = os.getenv("JIMENG_SECURITY_TOKEN", "")
    JIMENG_REGION = os.getenv("JIMENG_REGION", "cn-north-1")
    JIMENG_SERVICE = os.getenv("JIMENG_SERVICE", "cv")
    JIMENG_VERSION = os.getenv("JIMENG_VERSION", "2022-08-31")
    JIMENG_SUBMIT_ACTION = os.getenv("JIMENG_SUBMIT_ACTION", "CVSync2AsyncSubmitTask")
    JIMENG_RESULT_ACTION = os.getenv("JIMENG_RESULT_ACTION", "CVSync2AsyncGetResult")
    JIMENG_PROMPT_FIELD = os.getenv("JIMENG_PROMPT_FIELD", "prompt")
    JIMENG_TASK_ID_PATH = os.getenv("JIMENG_TASK_ID_PATH", "data.task_id")
    JIMENG_STATUS_PATH = os.getenv("JIMENG_STATUS_PATH", "data.status")
    JIMENG_DONE_STATUS = os.getenv("JIMENG_DONE_STATUS", "done")
    JIMENG_IMAGE_URLS_PATH = os.getenv("JIMENG_IMAGE_URLS_PATH", "data.image_urls")
    JIMENG_POLL_INTERVAL_SECONDS = float(os.getenv("JIMENG_POLL_INTERVAL_SECONDS", "2"))
    JIMENG_MAX_POLL_ATTEMPTS = int(os.getenv("JIMENG_MAX_POLL_ATTEMPTS", "60"))
    JIMENG_REQUEST_TIMEOUT_SECONDS = int(os.getenv("JIMENG_REQUEST_TIMEOUT_SECONDS", "120"))
    JIMENG_RESULT_RETRY_ATTEMPTS = int(os.getenv("JIMENG_RESULT_RETRY_ATTEMPTS", "3"))
    JIMENG_RESULT_RETRY_DELAY_SECONDS = float(os.getenv("JIMENG_RESULT_RETRY_DELAY_SECONDS", "2"))
    JIMENG_FILE_EXTENSION = os.getenv("JIMENG_FILE_EXTENSION", "png")
    JIMENG_SUBMIT_EXTRA_PAYLOAD = os.getenv("JIMENG_SUBMIT_EXTRA_PAYLOAD", "{}")
    JIMENG_RESULT_EXTRA_PAYLOAD = os.getenv("JIMENG_RESULT_EXTRA_PAYLOAD", "{}")
    JIMENG_DEFAULT_IMAGE_URLS = os.getenv("JIMENG_DEFAULT_IMAGE_URLS", "")
    JIMENG_APP_PREVIEW_IMAGE_URLS = os.getenv("JIMENG_APP_PREVIEW_IMAGE_URLS", "")
    JIMENG_APP_PREVIEW_IMAGE_PATHS = os.getenv("JIMENG_APP_PREVIEW_IMAGE_PATHS", "")
    JIMENG_SUPER_RESOLUTION_ENABLED = os.getenv(
        "JIMENG_SUPER_RESOLUTION_ENABLED", "false"
    ).strip().lower() in {"1", "true", "yes", "on"}
    JIMENG_SUPER_RESOLUTION_REQ_KEY = os.getenv(
        "JIMENG_SUPER_RESOLUTION_REQ_KEY",
        "jimeng_i2i_seed3_tilesr_cvtob",
    )
    JIMENG_SUPER_RESOLUTION_SUBMIT_ACTION = os.getenv(
        "JIMENG_SUPER_RESOLUTION_SUBMIT_ACTION",
        "CVSync2AsyncSubmitTask",
    )
    JIMENG_SUPER_RESOLUTION_RESULT_ACTION = os.getenv(
        "JIMENG_SUPER_RESOLUTION_RESULT_ACTION",
        "CVSync2AsyncGetResult",
    )
    JIMENG_SUPER_RESOLUTION_RESOLUTION = os.getenv(
        "JIMENG_SUPER_RESOLUTION_RESOLUTION", "8k"
    )
    JIMENG_SUPER_RESOLUTION_SCALE = int(os.getenv("JIMENG_SUPER_RESOLUTION_SCALE", "100"))
    JIMENG_SUPER_RESOLUTION_POLL_INTERVAL_SECONDS = float(
        os.getenv("JIMENG_SUPER_RESOLUTION_POLL_INTERVAL_SECONDS", "3")
    )
    JIMENG_SUPER_RESOLUTION_MAX_POLL_ATTEMPTS = int(
        os.getenv("JIMENG_SUPER_RESOLUTION_MAX_POLL_ATTEMPTS", "180")
    )
    JIMENG_SUPER_RESOLUTION_RESULT_EXTRA_PAYLOAD = os.getenv(
        "JIMENG_SUPER_RESOLUTION_RESULT_EXTRA_PAYLOAD",
        '{"req_json":{"return_url":true}}',
    )
    JIMENG_SIZE_SPECS = os.getenv(
        "JIMENG_SIZE_SPECS",
        "1_1:1080x1080,1.91_1:1200x628,9_16:1080x1920",
    )

    GEMINI_IMAGE_SERVICE_ACCOUNT_PATH = os.getenv(
        "GEMINI_IMAGE_SERVICE_ACCOUNT_PATH",
        VertexConfig.SERVICE_ACCOUNT_PATH,
    )
    GEMINI_IMAGE_REGION = os.getenv("GEMINI_IMAGE_REGION", "global")
    GEMINI_IMAGE_FILE_EXTENSION = os.getenv("GEMINI_IMAGE_FILE_EXTENSION", "png")
    GEMINI_IMAGE_SIZE_SPECS = os.getenv(
        "GEMINI_IMAGE_SIZE_SPECS",
        "1_1:1080x1080,1.91_1:1200x628,9_16:1080x1920",
    )
    GEMINI_IMAGE_REQUEST_TIMEOUT_SECONDS = int(
        os.getenv("GEMINI_IMAGE_REQUEST_TIMEOUT_SECONDS", "180")
    )
    GEMINI_IMAGE_DEFAULT_IMAGE_URLS = os.getenv(
        "GEMINI_IMAGE_DEFAULT_IMAGE_URLS",
        JIMENG_DEFAULT_IMAGE_URLS,
    )
    GEMINI_IMAGE_APP_PREVIEW_IMAGE_URLS = os.getenv(
        "GEMINI_IMAGE_APP_PREVIEW_IMAGE_URLS",
        JIMENG_APP_PREVIEW_IMAGE_URLS,
    )
    GEMINI_IMAGE_LOGO_PATH = os.getenv("GEMINI_IMAGE_LOGO_PATH", "logo.png")
    GEMINI_IMAGE_APP_PREVIEW_IMAGE_PATHS = os.getenv(
        "GEMINI_IMAGE_APP_PREVIEW_IMAGE_PATHS",
        "",
    )
    JIMENG_IMAGE_LOGO_PATH = os.getenv("JIMENG_IMAGE_LOGO_PATH", "logo.png")
