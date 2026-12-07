"""Internal delivery workflow for an injected simulator. No runtime registration."""

from dataclasses import dataclass
from uuid import uuid4

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.orm import DeclarativeBase, Session

from app.models.admin_user import AdminUser
from app.models.order import Order
from app.services.manual_delivery_preview import prepare_delivery_preview
from app.services.native_dispatch_reservation import NativeDispatchReservation, reserve_dispatch


class RehearsalBase(DeclarativeBase):
    pass


class ManualDeliveryIntent(RehearsalBase):
    __tablename__ = "manual_delivery_intents"
    __table_args__ = (
        sa.ForeignKeyConstraint(
            ["order_id", "tenant_id"], [Order.__table__.c.id, Order.__table__.c.tenant_id],
        ),
        sa.UniqueConstraint("tenant_id", "order_id"),
        sa.UniqueConstraint("environment", "account_id", "external_reference"),
        sa.CheckConstraint("status IN ('pending', 'confirmed_simulated')"),
    )

    id = sa.Column(sa.String(36), primary_key=True)
    order_id = sa.Column(sa.Integer, nullable=False)
    tenant_id = sa.Column(sa.Integer, nullable=False)
    account_id = sa.Column(sa.String(100), nullable=False)
    admin_id = sa.Column(sa.Integer, sa.ForeignKey(AdminUser.__table__.c.id), nullable=False)
    environment = sa.Column(sa.String(24), nullable=False)
    external_reference = sa.Column(sa.String(32), nullable=False)
    status = sa.Column(sa.String(24), nullable=False)
    created_at = sa.Column(sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


@dataclass(frozen=True)
class RehearsalAccount:
    owner_id: int
    account_id: str
    environment: str = "simulation"


@dataclass(frozen=True)
class SimulatedDeliveryIdentity:
    account_id: str
    environment: str
    reference: str


@dataclass(frozen=True)
class SimulatedLookupProof:
    """Fixture assertion that the lookup found and independently verified this identity."""

    identity: SimulatedDeliveryIdentity


class ManualDeliveryRehearsal:
    def __init__(self, accounts, simulate):
        self.accounts = dict(accounts)
        self.simulate = simulate

    def preview(self, db, user, order_id, minutes=None):
        _, order = self._context(db, user, order_id)
        return prepare_delivery_preview(db, order, minutes)

    def submit(self, db: Session, user: AdminUser, order_id: int, minutes=None):
        account, order = self._context(db, user, order_id, lock=True)
        existing = self._find_intent(db, order, account)
        if existing is not None:
            return self._result(existing)

        payload = prepare_delivery_preview(db, order, minutes)
        intent_id = str(uuid4())
        intent = ManualDeliveryIntent(id=intent_id, order_id=order.id, tenant_id=user.tenant_id,
                                      account_id=account.account_id, admin_id=user.id, status="pending",
                                      environment=account.environment, external_reference=uuid4().hex)
        reserve_dispatch(db, order, "delmatch")
        db.add(intent)
        identity = self._identity(intent)
        db.commit()

        # A committed pending record is also the recovery state after interruption.
        try:
            confirmed = self.simulate(intent_id, identity, payload)
        except (TimeoutError, ConnectionError):
            confirmed = False
        if confirmed is True:
            intent.status = "confirmed_simulated"
            db.commit()
        return self._result(intent)

    def reconcile(self, db: Session, user: AdminUser, order_id: int, lookup):
        account, order = self._context(db, user, order_id)
        intent = self._find_intent(db, order, account)
        if intent is None:
            raise HTTPException(404, "Tentativa de entrega não encontrada.")
        if intent.status != "pending" or not self._owns_reservation(db, order):
            return self._result(intent)

        identity = self._identity(intent)
        intent_id = intent.id
        # The lookup fixture runs outside the database transaction and can never resend.
        db.rollback()
        try:
            proof = lookup(identity)
        except (TimeoutError, ConnectionError):
            proof = None

        account, order = self._context(db, user, order_id, lock=True)
        intent = self._find_intent(db, order, account)
        if intent is None or intent.id != intent_id or self._identity(intent) != identity:
            raise HTTPException(409, "O vínculo da tentativa mudou durante a consulta.")
        if (
            intent.status == "pending" and self._owns_reservation(db, order)
            and isinstance(proof, SimulatedLookupProof) and proof.identity == identity
        ):
            intent.status = "confirmed_simulated"
            db.get(NativeDispatchReservation, (order.tenant_id, order.id)).delmatch_confirmed = True
            db.commit()
        return self._result(intent)

    @staticmethod
    def _find_intent(db, order, account):
        intent = db.scalar(sa.select(ManualDeliveryIntent).where(
            ManualDeliveryIntent.tenant_id == order.tenant_id,
            ManualDeliveryIntent.order_id == order.id,
        ))
        if intent is not None and (intent.account_id, intent.environment) != (
            account.account_id, account.environment,
        ):
            raise HTTPException(409, "Já existe uma tentativa vinculada a outra conta ou ambiente.")
        return intent

    @staticmethod
    def _identity(intent):
        return SimulatedDeliveryIdentity(intent.account_id, intent.environment, intent.external_reference)

    @staticmethod
    def _owns_reservation(db, order):
        reservation = db.get(NativeDispatchReservation, (order.tenant_id, order.id))
        return reservation is not None and reservation.provider == "delmatch"

    def _context(self, db, user, order_id, *, lock=False):
        if not user.active or user.role.strip().lower() != "owner":
            raise HTTPException(403, "Apenas o proprietário pode ensaiar o cadastro.")
        account = self.accounts.get(user.tenant_id)
        if account is None or account.owner_id != user.id:
            raise HTTPException(404, "Ensaio indisponível para esta conta.")
        query = sa.select(Order).where(Order.id == order_id, Order.tenant_id == user.tenant_id)
        order = db.scalar(query.with_for_update() if lock else query)
        if order is None:
            raise HTTPException(404, "Pedido não encontrado.")
        return account, order

    @staticmethod
    def _result(intent):
        return {"mode": "simulated", "intent_id": intent.id, "status": intent.status}
