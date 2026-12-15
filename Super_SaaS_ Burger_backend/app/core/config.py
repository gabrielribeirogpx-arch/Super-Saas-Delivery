import os
import re
from dotenv import load_dotenv

from app.core.domains import get_platform_base_domains

# Carrega o .env da raiz do projeto
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./super_saas.db")
ENV = os.getenv("ENV", "dev")
ENV_NORMALIZED = ENV.lower()
IS_DEV = ENV_NORMALIZED in {"dev", "development", "local"}
IS_STAGE = ENV_NORMALIZED in {"stage", "staging", "homolog"}
IS_PROD = ENV_NORMALIZED in {"prod", "production"}
PUBLIC_BASE_DOMAIN = os.getenv(
    "PUBLIC_BASE_DOMAIN", os.getenv("BASE_DOMAIN", "fomizero.com.br")
).strip().lower()
PLATFORM_BASE_DOMAINS = get_platform_base_domains()
DEV_BOOTSTRAP_ALLOW = os.getenv("DEV_BOOTSTRAP_ALLOW", "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
ONBOARDING_API_TOKEN = os.getenv("ONBOARDING_API_TOKEN", "").strip()


# Keep installed delivery clients compatible until their transport is confirmed.
DRIVER_WS_ALLOW_QUERY_TOKEN = os.getenv("DRIVER_WS_ALLOW_QUERY_TOKEN", "1").strip().lower() in {
    "1", "true", "yes", "on",
}

FEATURE_LEGACY_ADMIN = os.getenv("FEATURE_LEGACY_ADMIN", "1").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

# The Wazza MCP integration is fail-closed. Merely deploying its code must not
# expose tools or change the existing WhatsApp/checkout paths.
WAZZA_MCP_ENABLED = os.getenv("WAZZA_MCP_ENABLED", "0").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

WAZZA_MCP_ORDER_CONFIRM_ENABLED = os.getenv("WAZZA_MCP_ORDER_CONFIRM_ENABLED", "0").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

WAZZA_MCP_ORDER_MUTATION_ENABLED = os.getenv("WAZZA_MCP_ORDER_MUTATION_ENABLED", "0").strip().lower() in {
    "1", "true", "yes", "on",
}

META_WA_ACCESS_TOKEN = os.getenv("META_WA_ACCESS_TOKEN", "")
META_WA_PHONE_NUMBER_ID = os.getenv("META_WA_PHONE_NUMBER_ID", "")
META_WA_VERIFY_TOKEN = os.getenv("META_WA_VERIFY_TOKEN", "")
META_API_VERSION = os.getenv("META_API_VERSION", "v19.0")

# CORS
def _normalize_origin(origin: str) -> str:
    normalized = origin.strip().strip("\"'").rstrip("/")
    return normalized


_cors_env = os.getenv("ORIGENS_CORS", os.getenv("CORS_ORIGINS", ""))
CORS_ORIGINS = [
    _normalize_origin(origin)
    for origin in _cors_env.split(",")
    if _normalize_origin(origin) and _normalize_origin(origin) != "*"
]

# Always allow first-party platform domains explicitly.
_default_platform_origins = {
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    *(f"https://{domain}" for domain in PLATFORM_BASE_DOMAINS),
}
CORS_ORIGINS = sorted({_normalize_origin(origin) for origin in {*CORS_ORIGINS, *_default_platform_origins}})

if not CORS_ORIGINS and IS_DEV:
    CORS_ORIGINS = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

_cors_origin_regex_env = os.getenv("CORS_ALLOW_ORIGIN_REGEX", "").strip()
_cors_regex_parts = [
    r"^https://([a-z0-9-]+\.)*railway\.app$",
]
for base_domain in PLATFORM_BASE_DOMAINS:
    escaped_base_domain = re.escape(base_domain)
    _cors_regex_parts.append(rf"^https://([a-z0-9-]+\.)*{escaped_base_domain}$")
if _cors_origin_regex_env:
    _cors_regex_parts.append(_cors_origin_regex_env)
CORS_ALLOW_ORIGIN_REGEX = "|".join(dict.fromkeys(_cors_regex_parts)) if _cors_regex_parts else None

# Staging must have an explicit allowlist; the production compatibility policy
# above deliberately remains unchanged for every other environment.
if IS_STAGE:
    CORS_ORIGINS = sorted({
        _normalize_origin(origin) for origin in _cors_env.split(",")
        if _normalize_origin(origin) and _normalize_origin(origin) != "*"
    })
    CORS_ALLOW_ORIGIN_REGEX = _cors_origin_regex_env or None

# Auth (JWT)
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "60"))

ADMIN_SESSION_SECRET = os.getenv("ADMIN_SESSION_SECRET", "")
ADMIN_SESSION_MAX_AGE_SECONDS = int(os.getenv("ADMIN_SESSION_MAX_AGE_SECONDS", "604800"))
ADMIN_SESSION_COOKIE_SECURE = os.getenv(
    "ADMIN_SESSION_COOKIE_SECURE",
    "0" if IS_DEV else "1",
).strip().lower() in {"1", "true", "yes", "on"}
ADMIN_SESSION_COOKIE_HTTPONLY = os.getenv(
    "ADMIN_SESSION_COOKIE_HTTPONLY",
    "1",
).strip().lower() in {"1", "true", "yes", "on"}
ADMIN_SESSION_COOKIE_SAMESITE = os.getenv(
    "ADMIN_SESSION_COOKIE_SAMESITE",
    "lax" if IS_DEV else "none",
).strip().lower()
if ADMIN_SESSION_COOKIE_SAMESITE not in {"lax", "strict", "none"}:
    ADMIN_SESSION_COOKIE_SAMESITE = "lax" if IS_DEV else "none"

_cookie_domain_env = os.getenv("ADMIN_SESSION_COOKIE_DOMAIN", "").strip() or os.getenv(
    "COOKIE_DOMAIN", ""
).strip()
ADMIN_SESSION_COOKIE_DOMAIN_SOURCE = "none"
ADMIN_SESSION_COOKIE_DOMAIN = _cookie_domain_env or None
if ADMIN_SESSION_COOKIE_DOMAIN:
    ADMIN_SESSION_COOKIE_DOMAIN_SOURCE = "env"

# Compat
COOKIE_DOMAIN = ADMIN_SESSION_COOKIE_DOMAIN
