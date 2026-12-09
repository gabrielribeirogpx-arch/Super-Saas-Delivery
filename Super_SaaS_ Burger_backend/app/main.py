import logging
import os
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import _IncludedRouter
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

from app.routers.management_push import router as management_push_router
from app.core.config import CORS_ALLOW_ORIGIN_REGEX, CORS_ORIGINS, DATABASE_URL, ENV, FEATURE_LEGACY_ADMIN
from app.core.database import Base, SessionLocal, engine
from app.core.logging_setup import configure_logging
from app.core.startup_checks import ensure_migrations_applied, validate_database_environment
from app.core.kiwify_config import kiwify_settings
from app.core.hotmart_config import hotmart_settings
from app.routers.hotmart_billing import router as hotmart_billing_router
from app.routers.stripe_billing import router as stripe_billing_router
from app.integrations.redis_client import validate_redis_connection
from app.realtime.subscriber import run_tenant_events_subscriber
from app.realtime.delivery_subscriber import run_delivery_subscriber
from app.services.menu_health_probe import menu_probe_slug, run_menu_probe
from app.services.order_outbox_worker import run_loop as run_order_outbox, embedded_enabled
from app.middleware.observability import ObservabilityMiddleware
from app.middleware.admin_session import AdminSessionMiddleware
from app.middleware.tenant_rate_limit import TenantRateLimitMiddleware
from app.middleware.tenant_context import TenantContextMiddleware
from app.middleware.delivery_redirect import DeliveryRedirectMiddleware
import app.models  # garante que os models são importados antes do create_all
import app.services.event_handlers  # registra handlers do event bus

from app.models.admin_user import AdminUser
from app.services.passwords import hash_password
from app.routers.simulator import router as simulator_router
from app.routers.admin_food99_connection import router as food99_connection_router
from app.routers.food99_production import router as food99_production_router
from app.routers.food99_webhooks import router as food99_webhook_router
from app.routers.kiwify_billing import router as kiwify_billing_router
from app.routers.admin_billing_reviews import router as admin_billing_reviews_router
from app.routers.platform_operations import router as platform_operations_router
from app.routers.platform_owner_access import router as platform_owner_access_router
from app.routers.platform_team import router as platform_team_router
from app.routers.platform_overview import router as platform_overview_router
from app.routers.platform_support_cases import router as platform_support_cases_router
from app.routers.merchant_support import router as merchant_support_router
from app.routers.orders import router as orders_router
from app.routers.admin_ifood_orders import router as admin_ifood_orders_router
from app.routers.kds import router as kds_router
from app.routers.food99_kds import router as food99_kds_router
from app.routers.delivery import router as delivery_router
from app.routers.settings import router as settings_router
from app.routers.auth import router as auth_router
from app.routers.menu import router as menu_router
from app.routers.menu_categories import router as menu_categories_router
from app.routers.modifiers import router as modifiers_router
from app.routers.admin_auth import router as admin_auth_router
from app.routers.admin_users import router as admin_users_router
from app.routers.admin_delivery_users import router as admin_delivery_users_router
from app.routers.admin_audit import router as admin_audit_router
from app.routers.admin_ai import router as admin_ai_router
from app.routers.admin_whatsapp import router as admin_whatsapp_router
from app.routers.admin_menu import legacy_router as admin_menu_legacy_router, router as admin_menu_router
from app.routers.admin_tenant import router as admin_tenant_router
from app.routers.admin_fiscal import router as admin_fiscal_router
from app.routers.admin_focus import router as admin_focus_router
from app.routers import fiscal_delegation
from app.routers.admin_store import router as admin_store_router
from app.routers.admin import router as admin_router
from app.routers.payments import router as payments_router
from app.routers.finance import router as finance_router
from app.routers.dashboard import router as dashboard_router
from app.routers.inventory import router as inventory_router
from app.routers.reports import router as reports_router
from app.routers.public_menu import router as public_menu_router
from app.routers import store
from app.routers.tickets import router as tickets_router
from app.routers.admin_bootstrap import router as admin_bootstrap_router
from app.routers.onboarding import router as onboarding_router
from app.routers.internal_metrics import router as internal_metrics_router
from app.api.routes.appearance import router as appearance_router
from app.routers.storefront_upload import router as storefront_upload_router
from app.routers.admin_product_config import router as admin_product_config_router
from app.routers.admin_customers import router as admin_customers_router
from app.routers.admin_marketing import router as admin_marketing_router
from app.routers.delivery_api import router as delivery_api_router
from app.routers.admin_ifood_on_demand import router as ifood_on_demand_router
from app.routers.admin_99entrega import router as entrega99_router
from app.routers.admin_delmatch_enrollment import router as delmatch_enrollment_router
from app.routers.admin_delmatch_preview import router as delmatch_preview_router
from app.routers.admin_food99_entrega import router as food99_entrega_router
from app.routers.driver_api import router as driver_api_router
from app.routers.internal_test_route import router as internal_test_route_router
from app.routers.delivery_ws import router as delivery_ws_router
from app.routers.public_tracking import router as public_tracking_router
from app.routers.public_pwa import router as public_pwa_router
from app.routers.customer_auth import router as customer_auth_router
from app.api.sse import router as sse_router
from app.modules.tracking import router as tracking_router
from app.routers.wazza_order_reviews import router as wazza_order_reviews_router
from app.routers.wazza_mcp import router as wazza_mcp_router

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
configure_logging()

logger = logging.getLogger(__name__)
BOOTSTRAP_PREFIX = "[ADMIN_BOOTSTRAP]"
DEFAULT_ADMIN_EMAIL = "admin@teste.com"
DEFAULT_ADMIN_TENANT_ID = 1
DEFAULT_ADMIN_NAME = "Admin"
DEFAULT_ADMIN_ROLE = "owner"
ENVIRONMENT = os.getenv("ENVIRONMENT", ENV).strip().lower()
RESET_ADMIN_PASSWORD = os.getenv("RESET_ADMIN_PASSWORD", "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
REPO_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_CONFIG_PATH = Path(
    os.getenv("ALEMBIC_CONFIG", str(REPO_ROOT / "alembic.ini"))
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    _startup_tasks()
    use_embedded_outbox = embedded_enabled()
    stop_event = asyncio.Event()
    subscriber_task = asyncio.create_task(run_tenant_events_subscriber(stop_event))
    delivery_subscriber_task = asyncio.create_task(run_delivery_subscriber(stop_event))
    outbox_task = asyncio.create_task(run_order_outbox(SessionLocal, stop_event)) if use_embedded_outbox else None
    probe_slug = menu_probe_slug()
    probe_port = os.getenv("PORT", "8000")
    probe_task = None
    if probe_slug and probe_port.isascii() and probe_port.isdecimal() and len(probe_port) <= 5:
        port = int(probe_port)
        if 1 <= port <= 65535:
            probe_task = asyncio.create_task(run_menu_probe(probe_slug, port))
    for route_path in _registered_route_paths():
        logger.info("registered_route path=%s", route_path)
    try:
        yield
    finally:
        stop_event.set()
        subscriber_task.cancel()
        delivery_subscriber_task.cancel()
        if outbox_task:
            outbox_task.cancel()
        if probe_task:
            probe_task.cancel()
            try:
                await probe_task
            except asyncio.CancelledError:
                pass
        try:
            await subscriber_task
        except asyncio.CancelledError:
            pass

        if outbox_task:
            try:
                await outbox_task
            except asyncio.CancelledError:
                pass
        try:
            await delivery_subscriber_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="Service Delivery API",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)


def _registered_route_paths() -> list[str]:
    paths: list[str] = []
    for route in app.router.routes:
        if isinstance(route, _IncludedRouter):
            paths.extend(context.path for context in route.effective_route_contexts())
        else:
            paths.append(route.path)
    return paths

app.add_middleware(ObservabilityMiddleware)
app.add_middleware(AdminSessionMiddleware)
app.add_middleware(DeliveryRedirectMiddleware)
app.add_middleware(TenantContextMiddleware)
app.add_middleware(TenantRateLimitMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=CORS_ALLOW_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Onboarding-Token",
        "X-Onboarding-Invite",
        "X-Billing-Action",
        "X-Email-Action",
        "X-Billing-Review",
        "X-Platform-Support",
        "X-Requested-With",
        "X-Tenant-ID",
        "Idempotency-Key",
        "If-Match",
        "X-Tenant-Slug",
    ],
)

print("CORS CONFIG ACTIVE")

app.include_router(sse_router)
app.include_router(tracking_router)

UPLOADS_DIR = Path("uploads")
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(UPLOADS_DIR)), name="uploads")


def _password_looks_hashed(password: str) -> bool:
    return password.startswith(("pbkdf2$", "$2a$", "$2b$", "$2y$"))


def _resolve_admin_password_hash(password: str) -> str:
    if _password_looks_hashed(password):
        logger.info("%s password already hashed; storing as-is", BOOTSTRAP_PREFIX)
        return password
    return hash_password(password)


def _ensure_admin_tables_exist() -> None:
    inspector = inspect(engine)
    required_tables = {"admin_users", "admin_login_attempts", "admin_audit_log"}
    missing = [table for table in required_tables if not inspector.has_table(table)]
    if missing:
        logger.error(
            "%s tables missing / migrations not applied missing=%s",
            BOOTSTRAP_PREFIX,
            ",".join(sorted(missing)),
        )
        raise RuntimeError("tables missing / migrations not applied")


def _warn_missing_modifier_active_for_sqlite() -> None:
    if not DATABASE_URL.startswith("sqlite"):
        return
    try:
        inspector = inspect(engine)
        if not inspector.has_table("whatsapp_config") or not inspector.has_table("whatsapp_message_log"):
            logger.warning("Run manual migration: migrations/manual_sqlite.sql")
            return
        if not inspector.has_table("modifiers"):
            return
        columns = {column["name"] for column in inspector.get_columns("modifiers")}
        if "active" not in columns:
            logger.warning("Run manual migration: migrations/manual_sqlite.sql")
    except SQLAlchemyError:
        logger.warning("Run manual migration: migrations/manual_sqlite.sql")


def _bootstrap_initial_admin() -> None:
    dev_admin_password = os.getenv("DEV_ADMIN_PASSWORD", "").strip()
    if not dev_admin_password:
        logger.warning("%s skipped: configure DEV_ADMIN_PASSWORD.", BOOTSTRAP_PREFIX)
        return

    dev_admin_email = os.getenv("DEV_ADMIN_EMAIL", DEFAULT_ADMIN_EMAIL).strip() or DEFAULT_ADMIN_EMAIL
    dev_admin_name = os.getenv("DEV_ADMIN_NAME", DEFAULT_ADMIN_NAME).strip() or DEFAULT_ADMIN_NAME
    tenant_id_raw = os.getenv("DEV_ADMIN_TENANT_ID", str(DEFAULT_ADMIN_TENANT_ID)).strip()
    try:
        dev_admin_tenant_id = int(tenant_id_raw)
    except ValueError as exc:
        raise RuntimeError(f"Invalid DEV_ADMIN_TENANT_ID: {tenant_id_raw}") from exc

    logger.info(
        "%s start tenant_id=%s email=%s",
        BOOTSTRAP_PREFIX,
        dev_admin_tenant_id,
        dev_admin_email,
    )

    db = SessionLocal()
    try:
        admin_count = db.query(AdminUser).count()
        logger.info("%s found_admin_count=%s", BOOTSTRAP_PREFIX, admin_count)

        existing_admin = (
            db.query(AdminUser)
            .filter(
                AdminUser.tenant_id == dev_admin_tenant_id,
                AdminUser.email == dev_admin_email,
            )
            .first()
        )
        if existing_admin:
            logger.info(
                "%s exists id=%s tenant_id=%s email=%s",
                BOOTSTRAP_PREFIX,
                existing_admin.id,
                existing_admin.tenant_id,
                existing_admin.email,
            )
            return

        admin = AdminUser(
            tenant_id=dev_admin_tenant_id,
            email=dev_admin_email,
            name=dev_admin_name,
            password_hash=_resolve_admin_password_hash(dev_admin_password),
            role=DEFAULT_ADMIN_ROLE,
            active=True,
        )
        logger.info(
            "%s creating tenant_id=%s email=%s",
            BOOTSTRAP_PREFIX,
            dev_admin_tenant_id,
            dev_admin_email,
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
        logger.info(
            "%s created success id=%s tenant_id=%s email=%s",
            BOOTSTRAP_PREFIX,
            admin.id,
            admin.tenant_id,
            admin.email,
        )
    except Exception:
        logger.exception("%s ERROR bootstrap failed", BOOTSTRAP_PREFIX)
        raise
    finally:
        db.close()


def _reset_admin_password_if_enabled() -> None:
    if not RESET_ADMIN_PASSWORD:
        logger.info("%s reset disabled", BOOTSTRAP_PREFIX)
        return

    dev_admin_password = os.getenv("DEV_ADMIN_PASSWORD", "").strip()
    if not dev_admin_password:
        logger.info("%s reset enabled but DEV_ADMIN_PASSWORD missing", BOOTSTRAP_PREFIX)
        return

    dev_admin_email = os.getenv("DEV_ADMIN_EMAIL", DEFAULT_ADMIN_EMAIL).strip() or DEFAULT_ADMIN_EMAIL
    tenant_id_raw = os.getenv("DEV_ADMIN_TENANT_ID", str(DEFAULT_ADMIN_TENANT_ID)).strip()
    try:
        dev_admin_tenant_id = int(tenant_id_raw)
    except ValueError as exc:
        raise RuntimeError(f"Invalid DEV_ADMIN_TENANT_ID: {tenant_id_raw}") from exc

    logger.info(
        "%s reset start tenant_id=%s email=%s",
        BOOTSTRAP_PREFIX,
        dev_admin_tenant_id,
        dev_admin_email,
    )

    db = SessionLocal()
    try:
        existing_admin = (
            db.query(AdminUser)
            .filter(
                AdminUser.tenant_id == dev_admin_tenant_id,
                AdminUser.email == dev_admin_email,
            )
            .first()
        )
        if not existing_admin:
            logger.error("%s admin not found for reset", BOOTSTRAP_PREFIX)
            return

        existing_admin.password_hash = hash_password(dev_admin_password)
        db.commit()
        logger.info("%s admin password reset success", BOOTSTRAP_PREFIX)
    except Exception:
        logger.exception("%s reset failed", BOOTSTRAP_PREFIX)
        raise
    finally:
        db.close()


def _startup_tasks() -> None:
    try:
        kiwify_settings()
        hotmart_settings()
        validate_database_environment()
        if DATABASE_URL.startswith("sqlite"):
            Base.metadata.create_all(bind=engine)
        _warn_missing_modifier_active_for_sqlite()
        ensure_migrations_applied(engine=engine, alembic_config_path=ALEMBIC_CONFIG_PATH)
        _ensure_admin_tables_exist()
        _reset_admin_password_if_enabled()
        _bootstrap_initial_admin()
        validate_redis_connection()
    except Exception:
        logger.exception("%s ERROR startup failed", BOOTSTRAP_PREFIX)
        raise


# Cria tabelas (dev). Em produção, use migrations.

# Routers
app.include_router(simulator_router)
app.include_router(food99_webhook_router)
app.include_router(food99_production_router)
app.include_router(food99_connection_router)
app.include_router(kiwify_billing_router)
app.include_router(hotmart_billing_router)
app.include_router(stripe_billing_router)
app.include_router(orders_router)
app.include_router(admin_ifood_orders_router)
app.include_router(kds_router)
app.include_router(food99_kds_router)
app.include_router(delivery_router)
app.include_router(delivery_api_router)
app.include_router(ifood_on_demand_router)
app.include_router(entrega99_router)
app.include_router(delmatch_preview_router)
app.include_router(delmatch_enrollment_router)
app.include_router(food99_entrega_router)
app.include_router(driver_api_router)
app.include_router(delivery_ws_router)
app.include_router(public_tracking_router)
app.include_router(public_pwa_router)
app.include_router(customer_auth_router)
app.include_router(settings_router)
app.include_router(auth_router)
from app.routers.password_recovery import router as password_recovery_router, driver_router as driver_recovery_router
app.include_router(password_recovery_router)
app.include_router(driver_recovery_router)
app.include_router(admin_auth_router)
app.include_router(admin_users_router)
app.include_router(admin_delivery_users_router)
app.include_router(admin_audit_router)
app.include_router(admin_billing_reviews_router)
app.include_router(platform_operations_router)
app.include_router(platform_owner_access_router)
app.include_router(platform_overview_router)
app.include_router(platform_team_router)
app.include_router(platform_support_cases_router)
app.include_router(merchant_support_router)
app.include_router(admin_ai_router)
app.include_router(admin_whatsapp_router)
app.include_router(admin_menu_router)
app.include_router(admin_menu_legacy_router)
app.include_router(admin_tenant_router)
app.include_router(admin_store_router)
app.include_router(admin_fiscal_router)
app.include_router(admin_focus_router, prefix="/api/admin/store/fiscal/emissao")
app.include_router(admin_focus_router, prefix="/api/admin/store/fiscal/focus", include_in_schema=False)
app.include_router(fiscal_delegation.admin_router)
app.include_router(fiscal_delegation.access_router)
app.include_router(menu_categories_router)
app.include_router(menu_router)
app.include_router(modifiers_router)
if FEATURE_LEGACY_ADMIN:
    logger.warning("[LEGACY_ADMIN_UI] Enabled via FEATURE_LEGACY_ADMIN=true (deprecated)")
    app.include_router(admin_router)
else:
    logger.info("[LEGACY_ADMIN_UI] Disabled via FEATURE_LEGACY_ADMIN=false")
app.include_router(payments_router)
app.include_router(finance_router)
app.include_router(dashboard_router)
app.include_router(inventory_router)
app.include_router(reports_router)
app.include_router(tickets_router)
app.include_router(admin_bootstrap_router)
app.include_router(public_menu_router)
app.include_router(store.router, prefix="/api/store")
app.include_router(onboarding_router)
app.include_router(internal_metrics_router)
app.include_router(internal_test_route_router)
app.include_router(appearance_router)
app.include_router(storefront_upload_router)
app.include_router(admin_product_config_router)
app.include_router(admin_customers_router)
app.include_router(admin_marketing_router)
app.include_router(wazza_mcp_router)
app.include_router(wazza_order_reviews_router)
app.include_router(management_push_router)


@app.get("/")
def root():
    return {"status": "ok"}


@app.get("/health")
def health():
    return {"status": "healthy"}
