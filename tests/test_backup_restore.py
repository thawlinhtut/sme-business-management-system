
import sys
import sqlite3
import tempfile
from pathlib import Path
from contextlib import closing
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import database
import backup_manager as bm


def test_restore():
    real_db = Path(database.DB_PATH).resolve()

    with tempfile.TemporaryDirectory() as temp:
        temp_dir = Path(temp)
        test_db = temp_dir / "business.db"
        test_backups = temp_dir / "backups"
        test_backups.mkdir()

        # Copy the original database safely.
        with closing(sqlite3.connect(
            real_db.as_uri() + "?mode=ro", uri=True
        )) as source:
            with closing(sqlite3.connect(test_db)) as target:
                source.backup(target)

        # Redirect all database operations to temporary files.
        with patch.object(database, "DB_PATH", test_db), \
             patch.object(bm, "DB_PATH", test_db), \
             patch.object(bm, "BACKUP_DIR", test_backups):

            def test_connection():
                conn = sqlite3.connect(test_db)
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA foreign_keys = ON")
                return conn

            with patch.object(bm, "get_connection", test_connection):

                assert test_db.resolve() != real_db

                def customer_count():
                    with closing(test_connection()) as conn:
                        return conn.execute(
                            "SELECT COUNT(*) FROM customers"
                        ).fetchone()[0]

                original_count = customer_count()

                print("1. Isolated database created: PASS")

                backup = bm.create_backup("manual")
                filename = backup["filename"]

                assert bm.verify_backup(filename)["valid"]
                print("2. Backup creation: PASS")

                with closing(test_connection()) as conn:
                    conn.execute(
                        "INSERT INTO customers (name) VALUES (?)",
                        ("RESTORE TEST CUSTOMER",)
                    )
                    conn.commit()

                assert customer_count() == original_count + 1
                print("3. Temporary data modification: PASS")

                try:
                    result = bm.restore_backup(filename, "WRONG")
                except (ValueError, RuntimeError, PermissionError):
                    pass
                else:
                    assert not result or not result.get("restored")

                assert customer_count() == original_count + 1
                print("4. Incorrect confirmation rejected: PASS")

                result = bm.restore_backup(filename, "RESTORE")

                assert result["restored"]
                print("5. Database restoration: PASS")

                assert list(test_backups.glob("business_pre_restore_*.db"))
                print("6. Pre-restore safety backup: PASS")

                assert customer_count() == original_count
                print("7. Original records recovered: PASS")

                assert bm.verify_current_database()["valid"]
                print("8. Restored database integrity: PASS")

    print("\nALL RESTORATION TESTS PASSED")
    print("Original business database was not modified by this test.")


if __name__ == "__main__":
    test_restore()
