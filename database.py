
import sqlite3
from pathlib import Path

# Database location
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "business.db"

DATA_DIR.mkdir(exist_ok=True)


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_connection()

    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS customers (
                customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT,
                email TEXT,
                address TEXT,
                payment_day TEXT
            );

            CREATE TABLE IF NOT EXISTS products (
                product_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                unit_price INTEGER NOT NULL CHECK(unit_price >= 0),
                unit_cost INTEGER NOT NULL CHECK(unit_cost >= 0)
            );

            CREATE TABLE IF NOT EXISTS orders (
                order_id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                order_date TEXT NOT NULL,
                original_due_date TEXT NOT NULL,
                due_date TEXT NOT NULL,
                delivery_date TEXT,
                status TEXT NOT NULL DEFAULT 'Pending'
                    CHECK(status IN (
                        'Pending',
                        'In Production',
                        'Packaging',
                        'Ready',
                        'Delivered',
                        'Cancelled'
                    )),
                notes TEXT,
                FOREIGN KEY (customer_id)
                    REFERENCES customers(customer_id)
            );

            CREATE TABLE IF NOT EXISTS order_items (
                item_id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL CHECK(quantity > 0),
                unit_price INTEGER NOT NULL CHECK(unit_price >= 0),
                unit_cost INTEGER NOT NULL CHECK(unit_cost >= 0),
                FOREIGN KEY (order_id)
                    REFERENCES orders(order_id),
                FOREIGN KEY (product_id)
                    REFERENCES products(product_id)
            );

            CREATE TABLE IF NOT EXISTS invoices (
                invoice_id INTEGER PRIMARY KEY AUTOINCREMENT,
                invoice_number TEXT NOT NULL UNIQUE,
                order_id INTEGER NOT NULL UNIQUE,
                issue_date TEXT NOT NULL,
                amount INTEGER NOT NULL CHECK(amount > 0),
                FOREIGN KEY (order_id)
                    REFERENCES orders(order_id)
            );

            CREATE TABLE IF NOT EXISTS payments (
                payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                invoice_id INTEGER NOT NULL UNIQUE,
                payment_date TEXT NOT NULL,
                amount INTEGER NOT NULL CHECK(amount > 0),
                payment_method TEXT,
                reference TEXT,
                FOREIGN KEY (invoice_id)
                    REFERENCES invoices(invoice_id)
            );

            CREATE TABLE IF NOT EXISTS expenses (
                expense_id INTEGER PRIMARY KEY AUTOINCREMENT,
                expense_date TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT,
                amount INTEGER NOT NULL CHECK(amount > 0),
                paid_date TEXT
            );

            CREATE TABLE IF NOT EXISTS inventory (
                product_id INTEGER PRIMARY KEY,
                stock_quantity INTEGER NOT NULL DEFAULT 0
                    CHECK(stock_quantity >= 0),
                last_updated TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (product_id)
                    REFERENCES products(product_id)
            );

            CREATE TRIGGER IF NOT EXISTS validate_payment
            BEFORE INSERT ON payments
            FOR EACH ROW
            WHEN NEW.amount != (
                SELECT amount FROM invoices
                WHERE invoice_id = NEW.invoice_id
            )
            BEGIN
                SELECT RAISE(ABORT, 'Invoice must be paid in full');
            END;

            CREATE TRIGGER IF NOT EXISTS validate_payment_update
            BEFORE UPDATE ON payments
            FOR EACH ROW
            WHEN NEW.amount != (
                SELECT amount FROM invoices
                WHERE invoice_id = NEW.invoice_id
            )
            BEGIN
                SELECT RAISE(ABORT, 'Invoice must be paid in full');
            END;

            CREATE TRIGGER IF NOT EXISTS protect_paid_invoice
            BEFORE UPDATE OF amount ON invoices
            FOR EACH ROW
            WHEN NEW.amount != OLD.amount AND EXISTS (
                SELECT 1 FROM payments
                WHERE invoice_id = OLD.invoice_id
            )
            BEGIN
                SELECT RAISE(ABORT, 'Cannot change a paid invoice amount');
            END;

            CREATE VIEW IF NOT EXISTS invoice_summary AS
            SELECT
                i.invoice_id,
                i.invoice_number,
                i.order_id,
                c.name AS customer_name,
                i.issue_date,
                i.amount AS invoice_amount,
                COALESCE(p.amount, 0) AS paid_amount,
                i.amount - COALESCE(p.amount, 0)
                    AS outstanding_amount,
                CASE
                    WHEN p.payment_id IS NOT NULL THEN 'Paid'
                    ELSE 'Unpaid'
                END AS payment_status
            FROM invoices i
            JOIN orders o ON i.order_id = o.order_id
            JOIN customers c ON o.customer_id = c.customer_id
            LEFT JOIN payments p ON i.invoice_id = p.invoice_id;
        """)

        conn.commit()
        print("Database initialized successfully.")

    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
