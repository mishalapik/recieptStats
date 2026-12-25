import sqlite3
import unittest


class ParseBranchSmokeTest(unittest.TestCase):
    def test_sqlite_connection(self):
        with sqlite3.connect(":memory:") as connection:
            self.assertEqual(connection.execute("SELECT 1").fetchone(), (1,))


if __name__ == "__main__":
    unittest.main()
