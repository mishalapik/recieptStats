from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from sqlalchemy import select, delete
from classifier import classify_product, OTHER
from db import database, save_receipt, ProductRule, read_items, update_product_rule

class CategoryTests(TestCase):
    def test_keywords_and_priority(self):
        cases = [
            ("Молоко 2,5%", "Молоко, сыр, яйца", False),
            ("Апельсины 1 кг", "Овощи, фрукты", False),
            ("Сок яблочный 1 л", "Напитки", None),
            ("Добрый Нап. КОЛА 0,25л", "Напитки", True),
            ("Приправа для глинтвейна 35г", "Бакалея", False),
            ("Лепешка с сыром 100г", "Готовая еда", None),
            ("Шоколад 90г", "Сладости, снеки", True),
            ("Кофе растворимый 100г", "Кофе, чай", None),
            ("Корм для кошек 80г", "Зоотовары", None),
            ("Неизвестный артикул", OTHER, None),
        ]
        for name, category, flag in cases:
            with self.subTest(name=name):
                self.assertEqual(classify_product(name), (category, flag))

    def test_backfill_and_override_shared_by_future_receipts(self):
        with TemporaryDirectory() as d:
            path=Path(d)/"test.sqlite3"
            engine,s=database(path)
            receipt={"merchant":"Fixture","purchased_at":"2026-01-10T12:00:00","total_kopecks":20000,
                     "fiscal_key":("1000000000000000","1","1"),"items":[
                dict(name="Молоко 1л",quantity="1",unit="шт.",unit_price_kopecks=10000,line_total_kopecks=10000),
                dict(name="Кола 1л",quantity="1",unit="шт.",unit_price_kopecks=10000,line_total_kopecks=10000)]}
            save_receipt(s,receipt,"file")
            rows=read_items(s,None,None);milk=rows[0];drink=rows[1]
            self.assertEqual(milk["category"],"Молоко, сыр, яйца")
            self.assertEqual(drink["category"],"Напитки")
            update_product_rule(s,drink["id"],{"is_impulsive":False,"category":"Прочее"})
            with s.begin() as sess:
                sess.execute(delete(ProductRule).where(ProductRule.product_key==milk["product_key"]))
            engine.dispose()
            engine,s=database(path)
            try:
                rows=read_items(s,None,None)
                self.assertEqual(rows[0]["category"],"Молоко, сыр, яйца")
                self.assertEqual(rows[1]["category"],"Прочее")
                self.assertFalse(rows[1]["is_impulsive"])
                receipt["fiscal_key"]=("1000000000000000","2","2")
                save_receipt(s,receipt,"file")
                self.assertEqual(len(read_items(s,None,None,"Прочее")),2)
                self.assertTrue(all(not r["is_impulsive"] for r in read_items(s,None,None,"Прочее")))
            finally:engine.dispose()
