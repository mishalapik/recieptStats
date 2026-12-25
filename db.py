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
from classifier import classify_product, CATEGORIES, OTHER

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

def read_items(session_factory, start: date | None, end: date | None, category: str | None = None):
    stmt = select(ReceiptItem, Receipt, ProductRule).join(Receipt, Receipt.id == ReceiptItem.receipt_id).outerjoin(
        ProductRule, ProductRule.product_key == ReceiptItem.product_key)
    if start:
        stmt = stmt.where(Receipt.purchased_at >= datetime.combine(start, time.min))
    if end:
        stmt = stmt.where(Receipt.purchased_at < datetime.combine(end + timedelta(days=1), time.min))
    if category is not None:
        stmt = stmt.where(func.coalesce(ProductRule.category, OTHER) == category)
    stmt = stmt.order_by(Receipt.purchased_at.desc(), Receipt.id.desc(), ReceiptItem.position)
    with session_factory() as s:
        return [{
            "id": item.id, "receipt_id": receipt.id, "name": item.name, "product_key": item.product_key,
            "quantity": float(item.quantity), "quantity_exact": format(item.quantity.normalize(), "f"),
            "unit": item.unit, "unit_price": item.unit_price_kopecks / 100,
            "line_total": item.line_total_kopecks / 100, "unit_price_kopecks": item.unit_price_kopecks,
            "line_total_kopecks": item.line_total_kopecks, "merchant": receipt.merchant,
            "purchased_at": receipt.purchased_at.isoformat(), "source": receipt.source,
            "category": (rule.category or OTHER) if rule else OTHER,
            "is_impulsive": rule.is_impulsive if rule else None,
        } for item, receipt, rule in s.execute(stmt)]
