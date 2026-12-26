"""Shared database contract; integer kopecks, atomic receipt imports."""
from datetime import datetime, date, time, timedelta
from decimal import Decimal
from pathlib import Path
from sqlalchemy import (create_engine, event, String, Integer, DateTime, Numeric,
                        ForeignKey, UniqueConstraint, CheckConstraint, Boolean, select, func)
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.dialects.sqlite import insert
from receipt_parser import product_key
from classifier import classify_product, legacy_classify_product, CATEGORIES, OTHER

class Base(DeclarativeBase):
    pass

class Receipt(Base):
    __tablename__ = "receipts"
    __table_args__ = (
        UniqueConstraint("fn", "fd", "fpd", name="uq_receipt_fiscal"),
        CheckConstraint("total_kopecks >= 0"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    merchant: Mapped[str] = mapped_column(String)
    purchased_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    total_kopecks: Mapped[int] = mapped_column(Integer)
    fn: Mapped[str] = mapped_column(String)
    fd: Mapped[str] = mapped_column(String)
    fpd: Mapped[str] = mapped_column(String)
    source: Mapped[str] = mapped_column(String)

class MailSyncState(Base):
    __tablename__ = "mail_sync_state"
    provider: Mapped[str] = mapped_column(String, primary_key=True)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime)
    last_uid: Mapped[int | None] = mapped_column(Integer)
    last_message_id: Mapped[str | None] = mapped_column(String)


def mail_checkpoint(sessions, provider):
    with sessions() as session:
        state = session.get(MailSyncState, provider)
        if state:
            return state, state.last_synced_at
        latest = session.scalar(select(func.max(Receipt.purchased_at)).where(Receipt.source == provider))
        return None, latest


def save_checkpoint(sessions, state):
    with sessions.begin() as session:
        values = dict(last_synced_at=state.last_synced_at, last_uid=state.last_uid,
                      last_message_id=state.last_message_id)
        session.execute(insert(MailSyncState).values(provider=state.provider, **values)
                        .on_conflict_do_update(index_elements=["provider"], set_=values,
                            where=MailSyncState.last_synced_at < state.last_synced_at))


class ReceiptItem(Base):
    __tablename__ = "receipt_items"
    __table_args__ = (
        UniqueConstraint("receipt_id", "position"),
        CheckConstraint("quantity > 0"),
        CheckConstraint("unit_price_kopecks >= 0 AND line_total_kopecks >= 0"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_id: Mapped[int] = mapped_column(ForeignKey("receipts.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String)
    product_key: Mapped[str] = mapped_column(String, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(16, 6))
    unit: Mapped[str] = mapped_column(String)
    unit_price_kopecks: Mapped[int] = mapped_column(Integer)
    line_total_kopecks: Mapped[int] = mapped_column(Integer)

class ProductRule(Base):
    __tablename__ = "product_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_key: Mapped[str] = mapped_column(String, unique=True)
    category: Mapped[str | None] = mapped_column(String, nullable=True)
    is_impulsive: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

class ExcludedReceipt(Base):
    __tablename__ = "excluded_receipts"
    receipt_id: Mapped[int] = mapped_column(ForeignKey("receipts.id", ondelete="CASCADE"), primary_key=True)


class ExcludedShoppingItem(Base):
    __tablename__ = "excluded_shopping_items"
    item_id: Mapped[str] = mapped_column(String, primary_key=True)


def excluded_shopping_items(session_factory):
    with session_factory() as s:
        return list(s.scalars(select(ExcludedShoppingItem.item_id).order_by(ExcludedShoppingItem.item_id)))


def set_shopping_item_excluded(session_factory, item_id, excluded):
    with session_factory.begin() as s:
        if excluded:
            s.execute(insert(ExcludedShoppingItem).values(item_id=item_id).on_conflict_do_nothing())
        else:
            row = s.get(ExcludedShoppingItem, item_id)
            if row is not None:
                s.delete(row)
    return {"id": item_id, "excluded": excluded}


class ClassificationRevision(Base):
    __tablename__ = "classification_revisions"
    version: Mapped[int] = mapped_column(primary_key=True)


def upgrade_classification(session_factory):
    with session_factory.begin() as s:
        applied = s.execute(insert(ClassificationRevision).values(version=2)
                            .on_conflict_do_nothing().returning(ClassificationRevision.version)).scalar_one_or_none()
        if applied is None:
            return
        names = dict(s.execute(select(ReceiptItem.product_key, func.min(ReceiptItem.name))
                               .group_by(ReceiptItem.product_key)).all())
        for rule in s.scalars(select(ProductRule)):
            name = names.get(rule.product_key)
            if name is None:
                continue
            old_category, old_flag = legacy_classify_product(name)
            category, flag = classify_product(name)
            # Old rows had no manual-source marker. Preserve fields differing from the old default.
            if rule.category == old_category:
                rule.category = category
            if rule.is_impulsive == old_flag:
                rule.is_impulsive = flag


def set_receipt_excluded(session_factory, receipt_id, excluded):
    with session_factory.begin() as s:
        if s.get(Receipt, receipt_id) is None:
            return None
        if excluded:
            s.execute(insert(ExcludedReceipt).values(receipt_id=receipt_id).on_conflict_do_nothing())
        else:
            row = s.get(ExcludedReceipt, receipt_id)
            if row is not None:
                s.delete(row)
        return {"id": receipt_id, "excluded": excluded}


def database(path: Path):
    engine = create_engine(URL.create("sqlite", database=str(path)), connect_args={"check_same_thread": False, "timeout": 10}, hide_parameters=True)
    @event.listens_for(engine, "connect")
    def setup(connection, _):
        cur = connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=10000")
        cur.close()
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    upgrade_classification(sessions)
    backfill_product_rules(sessions)
    return engine, sessions

def ensure_product_rule(session, key, name):
    category, is_impulsive = classify_product(name)
    session.execute(insert(ProductRule).values(product_key=key, category=category, is_impulsive=is_impulsive)
                    .on_conflict_do_nothing(index_elements=["product_key"]))

def backfill_product_rules(session_factory):
    # Existing manual (or automatic) rules are never overwritten.
    with session_factory.begin() as s:
        rows = s.execute(select(ReceiptItem.product_key, func.min(ReceiptItem.name))
                         .outerjoin(ProductRule, ProductRule.product_key == ReceiptItem.product_key)
                         .where(ProductRule.id.is_(None)).group_by(ReceiptItem.product_key)).all()
        for key, name in rows:
            ensure_product_rule(s, key, name)
        return len(rows)

def available_categories(session_factory):
    with session_factory() as s:
        custom = list(s.scalars(select(ProductRule.category).where(ProductRule.category.is_not(None)).distinct()))
    return list(CATEGORIES) + sorted(category for category in custom if category not in CATEGORIES)

def update_product_rule(session_factory, item_id, values):
    with session_factory.begin() as s:
        item = s.get(ReceiptItem, item_id)
        if item is None:
            return None
        ensure_product_rule(s, item.product_key, item.name)
        rule = s.scalar(select(ProductRule).where(ProductRule.product_key == item.product_key))
        if "category" in values:
            rule.category = values["category"] or OTHER
        if "is_impulsive" in values:
            rule.is_impulsive = values["is_impulsive"]
        return {"product_key": rule.product_key, "category": rule.category,
                "is_impulsive": rule.is_impulsive}

def save_receipt(session_factory, receipt, source):
    fn, fd, fpd = receipt["fiscal_key"]
    if sum(i["line_total_kopecks"] for i in receipt["items"]) != receipt["total_kopecks"] or not receipt["items"]:
        raise ValueError("total_mismatch")
    with session_factory.begin() as s:
        statement = insert(Receipt).values(dict(
            merchant=receipt["merchant"], purchased_at=datetime.fromisoformat(receipt["purchased_at"]),
            total_kopecks=receipt["total_kopecks"], fn=fn, fd=fd, fpd=fpd, source=source,
        )).on_conflict_do_nothing(index_elements=["fn", "fd", "fpd"]).returning(Receipt.id)
        receipt_id = s.execute(statement).scalar_one_or_none()
        if receipt_id is None:
            return False
        for position, item in enumerate(receipt["items"], 1):
            key = product_key(item["name"])
            ensure_product_rule(s, key, item["name"])
            s.add(ReceiptItem(receipt_id=receipt_id, position=position, product_key=key,
                              name=item["name"], quantity=Decimal(item["quantity"]), unit=item["unit"],
                              unit_price_kopecks=item["unit_price_kopecks"], line_total_kopecks=item["line_total_kopecks"]))
        return True

def _items_query(start=None, end=None, category=None, include_excluded=True):
    stmt = select(ReceiptItem, Receipt, ProductRule, ExcludedReceipt.receipt_id).join(
        Receipt, Receipt.id == ReceiptItem.receipt_id).outerjoin(
        ProductRule, ProductRule.product_key == ReceiptItem.product_key).outerjoin(
        ExcludedReceipt, ExcludedReceipt.receipt_id == Receipt.id)
    if start:
        stmt = stmt.where(Receipt.purchased_at >= datetime.combine(start, time.min))
    if end and end < date.max:
        stmt = stmt.where(Receipt.purchased_at < datetime.combine(end + timedelta(days=1), time.min))
    if category is not None:
        stmt = stmt.where(func.coalesce(ProductRule.category, OTHER) == category)
    if not include_excluded:
        stmt = stmt.where(ExcludedReceipt.receipt_id.is_(None))
    return stmt.order_by(Receipt.purchased_at.desc(), Receipt.id.desc(), ReceiptItem.position)


def _item_dto(item, receipt, rule):
    return {
        "id": item.id, "receipt_id": receipt.id, "name": item.name, "product_key": item.product_key,
        "quantity": float(item.quantity), "quantity_exact": format(item.quantity.normalize(), "f"),
        "unit": item.unit, "unit_price": item.unit_price_kopecks / 100,
        "line_total": item.line_total_kopecks / 100, "unit_price_kopecks": item.unit_price_kopecks,
        "line_total_kopecks": item.line_total_kopecks, "merchant": receipt.merchant,
        "purchased_at": receipt.purchased_at.isoformat(), "source": receipt.source,
        "category": (rule.category or OTHER) if rule else OTHER,
        "is_impulsive": rule.is_impulsive if rule else None,
    }


def read_items(session_factory, start, end, category=None, include_excluded=True):
    with session_factory() as s:
        return [_item_dto(item, receipt, rule) for item, receipt, rule, _
                in s.execute(_items_query(start, end, category, include_excluded))]


def read_receipts(session_factory):
    receipts = {}
    with session_factory() as s:
        for item, receipt, rule, excluded_id in s.execute(_items_query()):
            if receipt.id not in receipts:
                receipts[receipt.id] = {
                    "id": receipt.id, "date": receipt.purchased_at.date().isoformat(),
                    "merchant": receipt.merchant, "source": receipt.source,
                    "total": receipt.total_kopecks / 100, "items_count": 0,
                    "excluded": excluded_id is not None, "items": [],
                }
            row = receipts[receipt.id]
            row["items"].append(_item_dto(item, receipt, rule))
            row["items_count"] += 1
    return list(receipts.values())
