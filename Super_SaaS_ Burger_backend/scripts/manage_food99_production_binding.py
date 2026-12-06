"""Restricted operator command for one production 99Food binding."""

import argparse
import os
from datetime import datetime, timezone

from sqlalchemy.exc import SQLAlchemyError

from app.core.database import SessionLocal
from app.models.food99_production import Food99ProductionBinding
from app.routers.food99_production import _id, _shop_key
from app.services.food99_production import Food99Unavailable, ProductionFood99
from app.services.food99_production_transport import ProductionTransport


def main(argv=None, *, sessions=SessionLocal):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "suspend"))
    parser.add_argument("--tenant-id", type=int, required=True)
    parser.add_argument("--app-shop-id", required=True)
    parser.add_argument("--shop-id", required=True)
    args = parser.parse_args(argv)

    app_id = _id(os.getenv("FOOD99_PRODUCTION_APP_ID"))
    shop_id = _id(args.shop_id)
    if not app_id or not shop_id or args.tenant_id <= 0 or not _shop_key(args.app_shop_id):
        print("Configuração ou identificadores inválidos.")
        return 2

    try:
        if args.action == "verify":
            secret = os.getenv("FOOD99_PRODUCTION_APP_SECRET")
            if not secret:
                raise Food99Unavailable()
            ProductionFood99(sessions, ProductionTransport(secret), app_id, args.tenant_id).verify_binding(
                args.app_shop_id, shop_id,
            )
        else:
            # The stop command must work even when the ingress and KDS flags are off.
            with sessions.begin() as db:
                binding = db.get(Food99ProductionBinding, (app_id, args.app_shop_id), with_for_update=True)
                if binding is None or (binding.tenant_id, binding.shop_id) != (args.tenant_id, shop_id):
                    raise Food99Unavailable()
                if binding.suspended_at is None:
                    binding.suspended_at = datetime.now(timezone.utc)
    except (Food99Unavailable, SQLAlchemyError):
        print("Operação recusada ou não confirmada.")
        return 1

    print("Vínculo verificado." if args.action == "verify" else "Vínculo suspenso.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
