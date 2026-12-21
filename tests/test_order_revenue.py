import unittest
from datetime import timedelta
from pathlib import Path

from airflow.dag_processing.dagbag import DagBag

from dags.order_revenue import daily_revenue, validate_orders

ROOT = Path(__file__).resolve().parents[1]
HEADER = "order_id,customer_id,order_date,status,amount_cents"


class DagTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bag = DagBag(dag_folder=str(ROOT / "dags"))

    def test_imports(self):
        self.assertEqual(self.bag.import_errors, {})
        self.assertIn("order_revenue", self.bag.dags)

    def test_structure(self):
        dag = self.bag.dags["order_revenue"]
        self.assertFalse(dag.catchup)
        self.assertEqual(set(dag.task_ids), {"read_and_validate", "daily_revenue"})
        first = dag.get_task("read_and_validate")
        self.assertEqual(first.downstream_task_ids, {"daily_revenue"})
        self.assertEqual(dag.get_task("daily_revenue").downstream_task_ids, set())
        for task in dag.tasks:
            self.assertEqual(task.retries, 1)
            self.assertEqual(task.execution_timeout, timedelta(minutes=2))

    def test_committed_fixture(self):
        dag = self.bag.dags["order_revenue"]
        read = dag.get_task("read_and_validate").python_callable
        summarize = dag.get_task("daily_revenue").python_callable
        expected = {"2026-01-01": 15000, "2026-01-02": 7500, "2026-01-03": 2500}
        for attempt in (1, 2):
            with self.subTest(attempt=attempt):
                orders = read()
                self.assertEqual(len(orders), 6)
                completed = [o["cents"] for o in orders if o["status"] == "completed"]
                self.assertEqual(len(completed), 5)
                self.assertIn(0, completed)
                self.assertEqual(summarize(orders), expected)


class OrderTests(unittest.TestCase):
    def test_invalid_input(self):
        row = "O1,C1,2026-01-01,completed,100"
        for lines in [
            [],
            [HEADER],
            ["wrong", row],
            [HEADER, row, row],
            [HEADER, "O1,C1,2026-01-01,completed"],
            [HEADER, ",C1,2026-01-01,completed,100"],
            [HEADER, "O1,,2026-01-01,completed,100"],
            [HEADER, "O1,C1,2026-02-30,completed,100"],
            [HEADER, "O1,C1,2026-01-01,pending,100"],
            [HEADER, "O1,C1,2026-01-01,cancelled,-1"],
            [HEADER, "O1,C1,2026-01-01,completed,1.5"],
            [HEADER, "O1,C1,2026-01-01,completed,9223372036854775808"],
        ]:
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                validate_orders(lines)

    def test_completed_only_and_zero_revenue(self):
        orders = [
            {"day": "2026-01-01", "status": "cancelled", "cents": 10},
            {"day": "2026-01-02", "status": "completed", "cents": 0},
            {"day": "2026-01-03", "status": "completed", "cents": 10},
            {"day": "2026-01-03", "status": "completed", "cents": 25},
        ]
        self.assertEqual(daily_revenue(orders), {"2026-01-02": 0, "2026-01-03": 35})
