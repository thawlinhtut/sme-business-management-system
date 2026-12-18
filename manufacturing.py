
from database import get_connection, init_db


def init_manufacturing_db():
    conn = get_connection()

    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS raw_materials (
                material_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                unit TEXT NOT NULL,
                unit_cost INTEGER NOT NULL DEFAULT 0
                    CHECK(unit_cost >= 0),
                minimum_stock REAL NOT NULL DEFAULT 0
                    CHECK(minimum_stock >= 0)
            );

            CREATE TABLE IF NOT EXISTS bill_of_materials (
                bom_id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                material_id INTEGER NOT NULL,
                quantity_required REAL NOT NULL
                    CHECK(quantity_required > 0),

                UNIQUE(product_id, material_id),

                FOREIGN KEY (product_id)
                    REFERENCES products(product_id),

                FOREIGN KEY (material_id)
                    REFERENCES raw_materials(material_id)
            );

            CREATE TABLE IF NOT EXISTS production_batches (
                batch_id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL CHECK(quantity > 0),
                production_date TEXT NOT NULL,
                material_cost INTEGER NOT NULL DEFAULT 0
                    CHECK(material_cost >= 0),
                notes TEXT,

                FOREIGN KEY (product_id)
                    REFERENCES products(product_id)
            );

            CREATE TABLE IF NOT EXISTS material_transactions (
                transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
                material_id INTEGER NOT NULL,
                transaction_date TEXT NOT NULL,
                transaction_type TEXT NOT NULL
                    CHECK(transaction_type IN (
                        'Purchase',
                        'Consumption',
                        'Opening Stock',
                        'Adjustment In',
                        'Adjustment Out'
                    )),
                quantity REAL NOT NULL CHECK(quantity > 0),
                unit_cost INTEGER NOT NULL DEFAULT 0
                    CHECK(unit_cost >= 0),
                batch_id INTEGER,
                notes TEXT,

                FOREIGN KEY (material_id)
                    REFERENCES raw_materials(material_id),

                FOREIGN KEY (batch_id)
                    REFERENCES production_batches(batch_id)
            );

            CREATE VIEW IF NOT EXISTS raw_material_stock AS
            SELECT
                r.material_id,
                r.name,
                r.unit,
                r.unit_cost,
                r.minimum_stock,

                COALESCE(SUM(
                    CASE
                        WHEN t.transaction_type IN (
                            'Purchase',
                            'Opening Stock',
                            'Adjustment In'
                        )
                        THEN t.quantity

                        WHEN t.transaction_type IN (
                            'Consumption',
                            'Adjustment Out'
                        )
                        THEN -t.quantity

                        ELSE 0
                    END
                ), 0) AS available_stock

            FROM raw_materials r
            LEFT JOIN material_transactions t
                ON r.material_id = t.material_id

            GROUP BY r.material_id;

            CREATE TRIGGER IF NOT EXISTS prevent_negative_stock
            BEFORE INSERT ON material_transactions
            FOR EACH ROW

            WHEN NEW.transaction_type IN (
                'Consumption',
                'Adjustment Out'
            )
            AND NEW.quantity > (
                SELECT available_stock
                FROM raw_material_stock
                WHERE material_id = NEW.material_id
            ) + 0.000001

            BEGIN
                SELECT RAISE(
                    ABORT,
                    'Insufficient raw material stock'
                );
            END;

            CREATE TRIGGER IF NOT EXISTS protect_material_update
            BEFORE UPDATE ON material_transactions
            BEGIN
                SELECT RAISE(
                    ABORT,
                    'Use an adjustment transaction instead'
                );
            END;

            CREATE TRIGGER IF NOT EXISTS protect_material_delete
            BEFORE DELETE ON material_transactions
            BEGIN
                SELECT RAISE(
                    ABORT,
                    'Material transactions cannot be deleted'
                );
            END;
        """)

        conn.commit()
        print("Manufacturing database initialized successfully.")

    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
    init_manufacturing_db()
