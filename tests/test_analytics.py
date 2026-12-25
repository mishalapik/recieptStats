from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from fastapi.testclient import TestClient
from sqlalchemy import select, delete
from app import create_app
from classifier import classify_product, product_group, OTHER
from db import database, save_receipt, ProductRule, ClassificationRevision, read_items

def purchase(number, day, items):
    lines = [dict(name=name, quantity=str(qty), unit=unit,
                  unit_price_kopecks=price, line_total_kopecks=round(price * qty))
             for name, qty, unit, price in items]
    return {"merchant": "Fixture", "purchased_at": f"2026-12-{day:02d}T12:00:00",
            "total_kopecks": sum(row["line_total_kopecks"] for row in lines),
            "fiscal_key": ("1000000000000000", str(number), str(number)), "items": lines}

class AnalyticsTests(TestCase):
    def test_contract_grouping_exclusion_and_restart(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            path = root / "receipts.sqlite3"
            app = create_app(root=root, db_path=path, testing=True)
            with TestClient(app) as c:
                for number, day, milk in [(1, 1, "Марка А Молоко 1л"), (2, 8, "Марка Б Мол.ул/паст. 1л")]:
                    save_receipt(app.state.sessions, purchase(number, day, [
                        (milk, 2, "шт.", 10000), ("Пакет майка", 1, "шт.", 500),
                        ("Шоколад 100г", 1, "шт.", 5000)
                    ]), "file")
                save_receipt(app.state.sessions, purchase(3, 8, [
                    ("Марка А Молоко 1л", 1, "шт.", 10000), ("Молоко весовое", 0.5, "кг", 10000)
                ]), "file")
                stats = c.get("/api/stats").json()
                self.assertEqual(set(stats), {"total","receipts_count","items_count","needed_sum","impulsive_sum","top_products","daily_spending","by_category"})
                self.assertEqual(stats["total"], 660)
                self.assertEqual(stats["receipts_count"], 3)
                self.assertEqual(stats["items_count"], 8)
                self.assertEqual(stats["needed_sum"] + stats["impulsive_sum"], stats["total"])
                self.assertEqual(sum(r["total"] for r in stats["daily_spending"]), stats["total"])
                self.assertEqual(stats["daily_spending"], [
                    {"date": "2026-12-01", "total": 255, "items_count": 3,
                     "needed_total": 205, "needed_count": 2, "impulsive_total": 50, "impulsive_count": 1},
                    {"date": "2026-12-08", "total": 405, "items_count": 5,
                     "needed_total": 355, "needed_count": 4, "impulsive_total": 50, "impulsive_count": 1},
                ])
                groups = next(cat for cat in stats["by_category"] if cat["category"] == "Молоко, сыр, яйца")["groups"]
                self.assertEqual({group["unit"] for group in groups}, {"шт", "кг"})
                milk = next(group for group in groups if group["unit"] == "шт")
                self.assertEqual(len(milk["variants"]), 3)
                self.assertEqual(milk["total_qty"], 5)
                self.assertEqual(stats["top_products"][0]["name"], "Молоко")
                receipts = c.get("/api/receipts").json()
                self.assertIsInstance(receipts, list)
                self.assertEqual(len(receipts), 3)
                self.assertEqual(set(receipts[0]), {"id","date","merchant","source","total","items_count","excluded","items"})
                self.assertFalse(any(receipt["excluded"] for receipt in receipts))
                first = next(r for r in receipts if r["date"] == "2026-12-01")
                item_id = first["items"][0]["id"]
                self.assertEqual(c.patch(f"/api/items/{item_id}", json={"is_impulsive": True, "category":"Молоко, сыр, яйца"}).status_code, 200)
                self.assertEqual(c.get("/api/stats").json()["impulsive_sum"], 400)
                self.assertEqual(c.patch(f"/api/items/{item_id}", json={"is_impulsive": False}).status_code, 200)
                weekly = c.get("/api/shopping-list?period=week").json()
                monthly = c.get("/api/shopping-list?period=month").json()
                self.assertEqual([item["name"] for item in weekly["items"]], ["Молоко"])
                self.assertEqual(weekly["items"][0]["occurrences"], 3)
                self.assertGreater(monthly["items"][0]["avg_qty"], weekly["items"][0]["avg_qty"])
                self.assertEqual(weekly["estimated_total"], sum(i["est_price"] for i in weekly["items"]))
                self.assertEqual(c.patch(f"/api/receipts/{first['id']}/exclude",json={"excluded": True}).status_code,200)
                self.assertEqual(c.get("/api/stats").json()["total"],405)
                self.assertEqual(c.get("/api/stats?from=2026-12-01&to=2026-12-01").json()["total"],0)
                self.assertEqual(c.get("/api/stats?from=2026-12-08&to=2026-12-08").json()["receipts_count"],2)
                self.assertEqual(c.get("/api/stats?from=2026-12-09&to=2026-12-08").status_code,422)
                self.assertEqual(c.get("/api/shopping-list?period=year").status_code,422)
                self.assertEqual(c.patch("/api/receipts/999/exclude",json={"excluded":True}).status_code,404)
                self.assertEqual(c.patch(f"/api/receipts/{first['id']}/exclude",json={"excluded":"yes"}).status_code,422)
            with TestClient(create_app(root=root,db_path=path,testing=True)) as c:
                r = next(r for r in c.get("/api/receipts").json() if r["id"] == first["id"])
                self.assertTrue(r["excluded"])
                self.assertFalse(r["items"][0]["is_impulsive"])
                self.assertEqual(c.patch(f"/api/receipts/{first['id']}/exclude",json={"excluded":False}).status_code,200)
                self.assertEqual(c.get("/api/stats").json()["total"],660)

    def test_shopping_exclusion_persists_across_periods_and_restart(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            path = root / "receipts.sqlite3"
            item_id = "shop-Холодный чай-шт"
            item_info = {"id": item_id, "name": "Холодный чай", "unit": "шт"}
            with TestClient(create_app(root=root, db_path=path, testing=True)) as c:
                self.assertEqual(c.get("/api/shopping-list").json(),
                                 {"period": "week", "estimated_total": 0, "items": [], "excluded_items": []})
                for n, day in [(1, 1), (2, 8)]:
                    save_receipt(c.app.state.sessions, purchase(n, day, [
                        ("Нап.ICE TEA зел. 0.5л", 2, "шт.", 10000),
                        ("Молоко 1л", 1, "шт.", 10000),
                    ]), "file")
                weekly = c.get("/api/shopping-list?period=week").json()
                tea = next(i for i in weekly["items"] if i["id"] == item_id)
                self.assertEqual(weekly["excluded_items"], [])
                expected = weekly["estimated_total"] - tea["est_price"]
                for _ in range(2):
                    self.assertEqual(c.patch("/api/shopping-list/exclude",
                                              json={"id": item_id, "excluded": True}).json(),
                                     {"id": item_id, "excluded": True})
                for period in ("week", "month"):
                    response = c.get(f"/api/shopping-list?period={period}").json()
                    self.assertEqual(response["excluded_items"], [item_info])
                    self.assertNotIn(item_id, [i["id"] for i in response["items"]])
                    self.assertEqual(response["estimated_total"], sum(i["est_price"] for i in response["items"]))
                self.assertEqual(c.get("/api/shopping-list?period=week").json()["estimated_total"], expected)
                self.assertEqual(c.get("/api/stats").json()["total"], 600)
                self.assertEqual(c.patch("/api/shopping-list/exclude",json={"id": "invalid", "excluded": True}).status_code,422)
                self.assertEqual(c.patch("/api/shopping-list/exclude",json={"id": item_id, "excluded": "yes"}).status_code,422)
            with TestClient(create_app(root=root, db_path=path, testing=True)) as c:
                self.assertEqual(c.get("/api/shopping-list").json()["excluded_items"], [item_info])
                # Even if the source receipts are excluded, the saved item can be restored.
                for receipt in c.get("/api/receipts").json():
                    c.patch(f"/api/receipts/{receipt['id']}/exclude",json={"excluded": True})
                self.assertEqual(c.get("/api/shopping-list").json()["excluded_items"], [item_info])
                for _ in range(2):
                    self.assertEqual(c.patch("/api/shopping-list/exclude",json={"id":item_id,"excluded":False}).json(),
                                     {"id":item_id,"excluded":False})
                self.assertEqual(c.get("/api/shopping-list").json()["excluded_items"], [])
                for receipt in c.get("/api/receipts").json():
                    c.patch(f"/api/receipts/{receipt['id']}/exclude",json={"excluded": False})
                self.assertIn(item_id, [i["id"] for i in c.get("/api/shopping-list").json()["items"]])

    def test_classifier_groups_and_legacy_migration(self):
        for name, group in [
            ("Марка Мол.ул/паст. 1л","Молоко"), ("Д.В Д.Молоко паст. 3%","Молоко"),
            ("Нап.ICE TEA зел. 0.5л","Холодный чай"), ("Ветчина индейка","Ветчина"),
            ("Лимоны 1кг","Лимоны"), ("Гранат 1кг","Гранат"), ("Кофе 100г","Кофе"),
            ("Суп ЧАШКА сырный","Суп"), ("Пакет майка","Пакет"),
            ("Бум.БАЛ.ЦВ.туал.3сл.","Туалетная бумага"),
            ("Мор.мин.фис. 300г","Мороженое"), ("Мармел.вк.ябл.","Мармелад"),
        ]:
            with self.subTest(name=name):
                self.assertEqual(product_group(name), group)
                self.assertNotEqual(classify_product(name)[0], OTHER)
        with TemporaryDirectory() as td:
            path=Path(td)/"test.sqlite3"
            engine, sessions=database(path)
            save_receipt(sessions,purchase(1,1,[("Мол.ул/паст. 1л",1,"шт",1000),
                                              ("Мармел.вк.ябл.",1,"шт",1000)]),"file")
            with sessions.begin() as s:
                s.execute(delete(ClassificationRevision))
                for rule in s.scalars(select(ProductRule)):
                    if "мол." in rule.product_key:
                        rule.category, rule.is_impulsive = OTHER, None
                    else:
                        rule.category, rule.is_impulsive = "Бакалея", False
            engine.dispose()
            engine,sessions=database(path)
            try:
                rows=read_items(sessions,None,None)
                self.assertEqual(rows[0]["category"],"Молоко, сыр, яйца")
                self.assertEqual(rows[1]["category"],"Бакалея")
                self.assertFalse(rows[1]["is_impulsive"])
            finally:
                engine.dispose()
