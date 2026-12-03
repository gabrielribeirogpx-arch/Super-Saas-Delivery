"""Optional read-only check of one fictitious menu per deployment worker."""

import asyncio
from datetime import datetime, timezone
import os
import re
import secrets

import httpx

PROBE_HEADER = "X-Fomizero-Menu-Probe"
PROBE_TOKEN = secrets.token_urlsafe(24)
PROBE_INTERVAL_SECONDS = 300
_last_check: tuple[datetime, int] | None = None


def menu_probe_slug() -> str | None:
    slug = os.getenv("FOMIZERO_HEALTH_TEST_MENU_SLUG", "").strip()
    return slug if re.fullmatch(r"synthetic-[a-z0-9-]{1,60}", slug) else None


def probe_snapshot():
    if not menu_probe_slug():
        return None
    check = _last_check
    if check is None or (datetime.now(timezone.utc) - check[0]).total_seconds() > 2 * PROBE_INTERVAL_SECONDS:
        return {"status": "waiting", "checked_at": None}
    return {"status": ("operational", "unstable", "failure")[check[1]], "checked_at": check[0]}


async def run_menu_probe(slug: str, port: int):
    global _last_check
    endpoint = f"http://127.0.0.1:{port}/public/menu"
    # Let Uvicorn begin serving before making the first loopback request.
    await asyncio.sleep(10)
    consecutive_failures = 0
    async with httpx.AsyncClient(timeout=3.0, trust_env=False) as client:
        while True:
            try:
                async with client.stream("GET", endpoint, params={"slug": slug},
                                         headers={PROBE_HEADER: PROBE_TOKEN}) as response:
                    ok = response.status_code == 200
            except httpx.HTTPError:
                ok = False
            consecutive_failures = 0 if ok else min(2, consecutive_failures + 1)
            _last_check = (datetime.now(timezone.utc), consecutive_failures)
            await asyncio.sleep(PROBE_INTERVAL_SECONDS)
