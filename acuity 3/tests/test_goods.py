import tempfile
import unittest
from pathlib import Path

from app.database import connect, initialize_database
from app.goods import create_user_goods, goods_types


class GoodsPricingTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tempdir.name) / "acuity-goods-test.db"
        initialize_database(self.db_path)
        self.conn = connect(self.db_path)
        self.user_id = self.conn.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]

    def tearDown(self):
        self.conn.close()
        self.tempdir.cleanup()

    def test_goods_types_are_seeded(self):
        types = goods_types(self.conn)
        codes = {item["code"] for item in types}
        self.assertIn("perishable", codes)
        self.assertIn("non_perishable", codes)

    def test_perishable_price_stays_above_loss_floor(self):
        item = create_user_goods(
            self.conn,
            self.user_id,
            {
                "goodsTypeId": 1,
                "sku": "MILK-TEST",
                "name": "Organic milk 1L",
                "categoryName": "Dairy",
                "unitCost": 1.6,
                "currentPrice": 2.8,
                "marketPrice": 3.1,
                "quantity": 48,
                "minMargin": 0.18,
                "manufacturingDate": "2026-05-25",
                "expiryDate": "2026-05-31",
                "competitors": [
                    {"companyName": "FreshMart", "price": 3.0},
                    {"companyName": "QuickCart", "price": 2.9},
                ],
            },
        )
        self.assertGreaterEqual(item["pricing"]["recommendedPrice"], item["pricing"]["floorPrice"])
        self.assertEqual(item["pricing"]["effectiveMarketPrice"], 2.95)
        self.assertGreaterEqual(item["pricing"]["freshnessScore"], 0)
        self.assertLessEqual(item["pricing"]["freshnessScore"], 1)


if __name__ == "__main__":
    unittest.main()
