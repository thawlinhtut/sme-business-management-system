
import sqlite3
import threading

from pathlib import Path
from datetime import datetime
from contextlib import closing
from uuid import uuid4

from database import DB_PATH, get_connection


# ==========================
# CONFIGURATION
# ==========================

BASE_DIR = Path(__file__).resolve().parent
BACKUP_DIR = BASE_DIR / "backups"

BACKUP_DIR.mkdir(parents=True, exist_ok=True)

BACKUP_LOCK = threading.RLock()

REQUIRED_TABLES = {
    "customers",
    "products",
    "orders",
    "order_items",
    "invoices",
    "payments",
    "expenses",
    "inventory",
    "raw_materials",
    "bill_of_materials",
    "production_batches",
    "material_transactions"
}


# ==========================
# HELPER FUNCTIONS
# ==========================

def format_file_size(size):

    size = float(size)

    for unit in ["B", "KB", "MB", "GB"]:

        if size < 1024 or unit == "GB":

            return f"{size:,.2f} {unit}"

        size /= 1024


def resolve_backup_path(filename):

    path = (BACKUP_DIR / filename).resolve()

    if path.parent != BACKUP_DIR.resolve():

        raise ValueError("Invalid backup path.")

    if path.suffix.lower() != ".db":

        raise ValueError("Invalid backup file type.")

    if not path.is_file():

        raise FileNotFoundError(
            "Backup file does not exist."
        )

    return path


def open_readonly(path):

    path = Path(path).resolve()

    return sqlite3.connect(
        path.as_uri() + "?mode=ro",
        uri=True
    )


# ==========================
# DATABASE VERIFICATION
# ==========================

def verify_database(database_path):

    path = Path(database_path)

    result = {
        "valid": False,
        "integrity": "Not checked",
        "foreign_key_violations": None,
        "missing_tables": [],
        "error": None
    }

    if not path.is_file():

        result["error"] = "Database file not found."

        return result

    try:

        with closing(open_readonly(path)) as conn:

            integrity_rows = conn.execute(
                "PRAGMA integrity_check"
            ).fetchall()

            integrity_messages = [
                row[0] for row in integrity_rows
            ]

            result["integrity"] = "; ".join(
                integrity_messages
            )

            foreign_key_violations = conn.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()

            result["foreign_key_violations"] = len(
                foreign_key_violations
            )

            tables = conn.execute("""
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
            """).fetchall()

            existing_tables = {
                row[0] for row in tables
            }

            missing_tables = (
                REQUIRED_TABLES - existing_tables
            )

            result["missing_tables"] = sorted(
                missing_tables
            )

            result["valid"] = (
                integrity_messages == ["ok"]
                and len(foreign_key_violations) == 0
                and not missing_tables
            )

            if not result["valid"]:

                result["error"] = (
                    "Database verification failed."
                )

    except Exception as error:

        result["error"] = str(error)

    return result


def verify_current_database():

    return verify_database(DB_PATH)


def verify_backup(filename):

    path = resolve_backup_path(filename)

    return verify_database(path)


# ==========================
# CREATE DATABASE BACKUP
# ==========================

def create_backup(backup_type="manual"):

    allowed_types = {
        "manual",
        "automatic",
        "pre_restore"
    }

    if backup_type not in allowed_types:

        raise ValueError("Invalid backup type.")

    with BACKUP_LOCK:

        if not DB_PATH.is_file():

            raise FileNotFoundError(
                "Business database does not exist."
            )

        BACKUP_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        unique_id = uuid4().hex[:8]

        filename = (
            f"business_{backup_type}_"
            f"{timestamp}_{unique_id}.db"
        )

        backup_path = BACKUP_DIR / filename

        temporary_path = BACKUP_DIR / (
            filename + ".tmp"
        )

        try:

            # SQLite creates a consistent snapshot.

            with closing(
                open_readonly(DB_PATH)
            ) as source:

                with closing(
                    sqlite3.connect(temporary_path)
                ) as destination:

                    source.backup(destination)

                    destination.commit()

            # Verify the snapshot before publishing it.

            verification = verify_database(
                temporary_path
            )

            if not verification["valid"]:

                raise RuntimeError(
                    "Backup verification failed: "
                    f"{verification['error']}"
                )

            temporary_path.replace(backup_path)

            return {
                "filename": filename,
                "path": backup_path,
                "backup_type": backup_type,
                "size": backup_path.stat().st_size,
                "created_at": datetime.now(),
                "verification": verification
            }

        finally:

            if temporary_path.exists():

                temporary_path.unlink()


# ==========================
# LIST AVAILABLE BACKUPS
# ==========================

def list_backups():

    backups = []

    BACKUP_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    for path in BACKUP_DIR.glob("business_*.db"):

        if not path.is_file():

            continue

        filename = path.name

        if filename.startswith(
            "business_automatic_"
        ):

            backup_type = "Automatic"

        elif filename.startswith(
            "business_pre_restore_"
        ):

            backup_type = "Pre-Restore"

        elif filename.startswith(
            "business_manual_"
        ):

            backup_type = "Manual"

        else:

            backup_type = "Unknown"

        file_info = path.stat()

        backups.append({
            "filename": filename,
            "path": path,
            "backup_type": backup_type,
            "size": file_info.st_size,
            "formatted_size": format_file_size(
                file_info.st_size
            ),
            "created_at": datetime.fromtimestamp(
                file_info.st_mtime
            )
        })

    return sorted(
        backups,
        key=lambda item: item["created_at"],
        reverse=True
    )


# ==========================
# AUTOMATIC DAILY BACKUP
# ==========================

def create_daily_backup():

    with BACKUP_LOCK:

        today = datetime.now().strftime(
            "%Y%m%d"
        )

        pattern = (
            f"business_automatic_{today}_*.db"
        )

        existing_backups = list(
            BACKUP_DIR.glob(pattern)
        )

        for path in existing_backups:

            verification = verify_database(path)

            if verification["valid"]:

                return {
                    "created": False,
                    "filename": path.name,
                    "message": (
                        "A valid automatic backup "
                        "already exists for today."
                    )
                }

        backup = create_backup("automatic")

        return {
            "created": True,
            "filename": backup["filename"],
            "message": (
                "Daily automatic backup created."
            )
        }


# ==========================
# DOWNLOAD BACKUP
# ==========================

def get_backup_bytes(filename):

    path = resolve_backup_path(filename)

    verification = verify_database(path)

    if not verification["valid"]:

        raise RuntimeError(
            "Cannot download an invalid backup."
        )

    return path.read_bytes()


# ==========================
# DATABASE STATISTICS
# ==========================

def get_database_statistics():

    statistics = {
        "database_exists": DB_PATH.is_file(),
        "database_size": 0,
        "total_backups": 0,
        "total_backup_size": 0,
        "latest_backup": None,
        "tables": {}
    }

    backups = list_backups()

    statistics["total_backups"] = len(backups)

    statistics["total_backup_size"] = sum(
        backup["size"]
        for backup in backups
    )

    if backups:

        statistics["latest_backup"] = backups[0]

    if not DB_PATH.is_file():

        return statistics

    statistics["database_size"] = (
        DB_PATH.stat().st_size
    )

    conn = get_connection()

    try:

        existing_tables = {
            row[0]
            for row in conn.execute("""
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
            """).fetchall()
        }

        for table in sorted(REQUIRED_TABLES):

            if table in existing_tables:

                count = conn.execute(
                    f'SELECT COUNT(*) FROM "{table}"'
                ).fetchone()[0]

                statistics["tables"][table] = count

    finally:

        conn.close()

    return statistics


# ==========================
# DATABASE RESTORATION
# ==========================

def restore_backup(filename, confirmation):

    # Restoration must be performed offline.
    # Stop Streamlit and close other database users.

    if confirmation != "RESTORE":

        raise ValueError(
            "Type RESTORE to confirm restoration."
        )

    with BACKUP_LOCK:

        backup_path = resolve_backup_path(filename)

        verification = verify_database(backup_path)

        if not verification["valid"]:

            raise RuntimeError(
                "Selected backup is invalid. "
                "Restoration cancelled."
            )

        # Preserve current data before restoration.

        safety_backup = create_backup(
            "pre_restore"
        )

        try:

            with closing(
                open_readonly(backup_path)
            ) as source:

                with closing(
                    get_connection()
                ) as destination:

                    source.backup(destination)

                    destination.commit()

            restored_verification = (
                verify_current_database()
            )

            if not restored_verification["valid"]:

                raise RuntimeError(
                    "Restored database failed verification."
                )

            return {
                "restored": True,
                "restored_from": filename,
                "safety_backup": (
                    safety_backup["filename"]
                ),
                "verification": restored_verification
            }

        except Exception as error:

            # Attempt to recover the original data.

            try:

                with closing(
                    open_readonly(
                        safety_backup["path"]
                    )
                ) as source:

                    with closing(
                        get_connection()
                    ) as destination:

                        source.backup(destination)

                        destination.commit()

                recovery = verify_current_database()

                if not recovery["valid"]:

                    raise RuntimeError(
                        "Recovery verification failed."
                    )

            except Exception as recovery_error:

                raise RuntimeError(
                    "Restoration and automatic recovery "
                    "failed. Preserve the safety backup: "
                    f"{safety_backup['filename']}. "
                    f"Recovery error: {recovery_error}"
                ) from error

            raise RuntimeError(
                "Restoration failed. "
                "Original database recovered. "
                f"Error: {error}"
            ) from error


# ==========================
# COMMAND LINE INTERFACE
# ==========================

if __name__ == "__main__":

    import argparse

    parser = argparse.ArgumentParser(
        description="Business database backup manager"
    )

    parser.add_argument(
        "action",
        choices=[
            "verify",
            "backup",
            "daily",
            "list",
            "restore"
        ]
    )

    parser.add_argument(
        "--file",
        help="Backup filename"
    )

    args = parser.parse_args()

    if args.action == "verify":

        result = verify_current_database()

        print(result)

        if not result["valid"]:

            raise SystemExit(1)

    elif args.action == "backup":

        result = create_backup("manual")

        print(
            "Backup created:",
            result["filename"]
        )

        print(
            "Size:",
            format_file_size(result["size"])
        )

        print(
            "Integrity:",
            result["verification"]["integrity"]
        )

    elif args.action == "daily":

        result = create_daily_backup()

        print(result["message"])

        print(result["filename"])

    elif args.action == "list":

        backups = list_backups()

        if not backups:

            print("No backups available.")

        for backup in backups:

            print(
                backup["filename"],
                "|",
                backup["formatted_size"],
                "|",
                backup["backup_type"]
            )

    elif args.action == "restore":

        if not args.file:

            parser.error(
                "--file is required for restoration"
            )

        print(
            "WARNING: Stop Streamlit and close "
            "all other database users first."
        )

        print(
            "Restoration replaces current "
            "business records."
        )

        confirmation = input(
            "Type RESTORE to continue: "
        )

        result = restore_backup(
            args.file,
            confirmation
        )

        print(result)
