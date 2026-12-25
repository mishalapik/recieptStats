"""Read-only aggregations for the frontend contract."""
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from classifier import product_group, OTHER
from db import read_items

def _money(cents):
    return cents / 100

def _round(value):
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

def _unit(row):
    unit = row["unit"].strip().lower().rstrip(".")
    return unit or "шт"

def _group_key(row):
    return product_group(row["name"]), _unit(row)

def stats(sessions, start=None, end=None):
    rows = read_items(sessions, start, end, include_excluded=False)
    total = impulse = 0
    receipts = set()
    daily = defaultdict(lambda: [0, 0])
    tops = defaultdict(int)
    categories = {}
    for row in rows:
        amount = row["line_total_kopecks"]
        is_impulse = row["is_impulsive"] is True
        total += amount
        impulse += amount if is_impulse else 0
        receipts.add(row["receipt_id"])
        day = daily[row["purchased_at"][:10]]
        day[0] += amount
        day[1] += 1
        label, unit = _group_key(row)
        name = row["category"] or OTHER
        cat = categories.setdefault(name, {"total": 0, "impulse": 0, "groups": {}})
        cat["total"] += amount
        cat["impulse"] += amount if is_impulse else 0
        group = cat["groups"].setdefault((label, unit), {"sum": 0, "qty": Decimal(0), "variants": []})
        group["sum"] += amount
        group["qty"] += Decimal(row["quantity_exact"])
        group["variants"].append(row)
        tops[label] += amount
    by_category = []
    for name, cat in categories.items():
        labels = defaultdict(int)
        for label, unit in cat["groups"]:
            labels[label] += 1
        groups = [
            {"product_key": label if labels[label] == 1 else f"{label} ({unit})",
             "unit": unit, "total_sum": _money(group["sum"]),
             "total_qty": float(group["qty"]), "variants": group["variants"]}
            for (label, unit), group in cat["groups"].items()
        ]
        groups.sort(key=lambda g: (-g["total_sum"], g["product_key"]))
        by_category.append({"category": name, "total": _money(cat["total"]),
                            "needed_sum": _money(cat["total"] - cat["impulse"]),
                            "impulsive_sum": _money(cat["impulse"]), "groups": groups})
    by_category.sort(key=lambda c: (-c["total"], c["category"]))
    return {"total": _money(total), "receipts_count": len(receipts), "items_count": len(rows),
            "needed_sum": _money(total - impulse), "impulsive_sum": _money(impulse),
            "top_products": [{"name": label, "sum": _money(cents)}
                             for label, cents in sorted(tops.items(), key=lambda p: (-p[1], p[0]))[:10]],
            "daily_spending": [{"date": day, "total": _money(values[0]), "items_count": values[1]}
                               for day, values in sorted(daily.items())],
            "by_category": by_category}

def shopping_list(sessions, period):
    rows = read_items(sessions, None, None, include_excluded=False)
    if not rows:
        return {"period": period, "estimated_total": 0, "items": []}
    dates = [date.fromisoformat(r["purchased_at"][:10]) for r in rows]
    # Scale the observed per-day quantity to a week or a 30-day month, with a one-week minimum.
    days = max(7, (max(dates) - min(dates)).days + 1)
    target_days = 7 if period == "week" else 30
    groups = {}
    for row in rows:
        if row["is_impulsive"] is True:
            continue
        label, unit = _group_key(row)
        if label == "Пакет":
            continue
        group = groups.setdefault((label, unit), {"receipts": set(), "qty": Decimal(0), "sum": 0})
        group["receipts"].add(row["receipt_id"])
        group["qty"] += Decimal(row["quantity_exact"])
        group["sum"] += row["line_total_kopecks"]
    items = []
    for (label, unit), group in groups.items():
        occurrences = len(group["receipts"])
        if occurrences < 2:
            continue
        qty = Decimal(str(_round(group["qty"] * target_days / days)))
        if qty == 0:
            qty = Decimal("0.01")
        price = Decimal(str(_round(Decimal(group["sum"]) / group["qty"] / 100)))
        items.append({"id": f"shop-{label}-{unit}", "name": label, "unit": unit,
                      "avg_qty": float(qty), "unit_price": float(price),
                      "est_price": _round(qty * price), "occurrences": occurrences, "checked": False})
    items.sort(key=lambda item: (-item["occurrences"], item["name"], item["unit"]))
    return {"period": period, "estimated_total": _round(sum((Decimal(str(item["est_price"])) for item in items), Decimal(0))), "items": items}
