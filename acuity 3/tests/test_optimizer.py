import tempfile
import unittest
from pathlib import Path

from app.database import connect, initialize_database
from app.optimization import generate_recommendations, run_simulation


class OptimizerTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tempdir.name) / "acuity-test.db"
        initialize_database(self.db_path)
        self.conn = connect(self.db_path)
        self.user_id = self.conn.execute("SELECT id FROM users LIMIT 1").fetchone()["id"]

    def tearDown(self):
        self.conn.close()
        self.tempdir.cleanup()

    def test_recommendations_have_valid_price_and_inventory_decisions(self):
        recommendations = generate_recommendations(self.conn, self.user_id)
        self.assertGreaterEqual(len(recommendations), 5)
        for item in recommendations:
            self.assertGreater(item["price"], 0)
            self.assertGreaterEqual(item["replenishmentQty"], 0)
            self.assertGreaterEqual(item["confidence"], 0)
            self.assertLessEqual(item["confidence"], 1)

    def test_simulation_returns_portfolio_summary(self):
        result = run_simulation(
            self.conn,
            self.user_id,
            {
                "scenarioName": "Test",
                "demandShiftPct": 10,
                "competitorAggression": 0.5,
                "capacityStress": 0.9,
                "riskTolerance": 0.4,
                "marginFloor": 0.22,
            },
        )
        self.assertIn("totalProfit", result)
        self.assertGreater(len(result["items"]), 0)
        self.assertGreaterEqual(result["averageRisk"], 0)
        self.assertLessEqual(result["averageRisk"], 1)


if __name__ == "__main__":
    unittest.main()
