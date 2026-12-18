
import random
from datetime import date, timedelta
from database import init_db, get_connection
from manufacturing import init_manufacturing_db

random.seed(42)


def seed_data():
    init_db()
    init_manufacturing_db()

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        tables = [
            "customers", "products", "orders",
            "order_items", "invoices", "payments",
            "expenses", "inventory", "raw_materials",
            "bill_of_materials", "production_batches",
            "material_transactions"
        ]

        for table in tables:
            if conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0] > 0:
                print("Database already contains data. Seeding skipped.")
                return

        today = date.today()
        month_start = today.replace(day=1)

        # 1. Fictional customers
        customers = [
            ("Customer A", "Tuesday"),
            ("Customer B", "Wednesday"),
            ("Customer C", "Friday"),
            ("Customer D", "Tuesday"),
            ("Customer E", "Thursday")
        ]

        conn.executemany("""
            INSERT INTO customers (name, payment_day)
            VALUES (?, ?)
        """, customers)

        # 2. Finished products
        # Monetary values are stored in USD cents
        products = [
            ("Product A", 200, 120),
            ("Product B", 300, 180)
        ]

        conn.executemany("""
            INSERT INTO products (
                name, unit_price, unit_cost
            )
            VALUES (?, ?, ?)
        """, products)

        # 3. Raw materials
        # Name, unit, unit cost, minimum stock, opening stock
        materials = [
            ("Oil", "L", 300, 100, 600),
            ("Material A", "kg", 250, 200, 1000),
            ("Material B", "kg", 350, 200, 1000),
            ("Additive A", "kg", 500, 50, 200),
            ("Additive B", "kg", 600, 50, 200),
            ("Packaging A", "pcs", 10, 2000, 10000),
            ("Packaging B", "pcs", 15, 2000, 10000)
        ]

        material_ids = {}

        for name, unit, cost, minimum, stock in materials:
            cursor = conn.execute("""
                INSERT INTO raw_materials (
                    name, unit, unit_cost, minimum_stock
                )
                VALUES (?, ?, ?, ?)
            """, (name, unit, cost, minimum))

            material_id = cursor.lastrowid
            material_ids[name] = material_id

            conn.execute("""
                INSERT INTO material_transactions (
                    material_id, transaction_date,
                    transaction_type, quantity, unit_cost
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                material_id,
                month_start.isoformat(),
                "Opening Stock",
                stock,
                cost
            ))

        product_rows = conn.execute(
            "SELECT * FROM products"
        ).fetchall()

        product_ids = {
            p["name"]: p["product_id"]
            for p in product_rows
        }

        # 4. Bill of Materials
        recipes = [
            ("Product A", "Oil", 0.05),
            ("Product A", "Material A", 0.20),
            ("Product A", "Additive A", 0.02),
            ("Product A", "Packaging A", 1),

            ("Product B", "Oil", 0.08),
            ("Product B", "Material B", 0.25),
            ("Product B", "Additive B", 0.03),
            ("Product B", "Packaging B", 1)
        ]

        for product, material, quantity in recipes:
            conn.execute("""
                INSERT INTO bill_of_materials (
                    product_id, material_id,
                    quantity_required
                )
                VALUES (?, ?, ?)
            """, (
                product_ids[product],
                material_ids[material],
                quantity
            ))

        # 5. Opening finished product inventory
        for product in product_rows:
            conn.execute("""
                INSERT INTO inventory (
                    product_id, stock_quantity
                )
                VALUES (?, ?)
            """, (
                product["product_id"],
                random.randint(5000, 15000)
            ))

        # 6. Sample production batches
        for product in product_rows:
            quantity = 1000
            product_id = product["product_id"]

            recipe = conn.execute("""
                SELECT b.material_id,
                       b.quantity_required,
                       r.unit_cost
                FROM bill_of_materials b
                JOIN raw_materials r
                    ON b.material_id = r.material_id
                WHERE b.product_id = ?
            """, (product_id,)).fetchall()

            material_cost = sum(
                round(
                    row["quantity_required"]
                    * quantity
                    * row["unit_cost"]
                )
                for row in recipe
            )

            cursor = conn.execute("""
                INSERT INTO production_batches (
                    product_id, quantity,
                    production_date, material_cost, notes
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                product_id,
                quantity,
                today.isoformat(),
                material_cost,
                "Sample production batch"
            ))

            batch_id = cursor.lastrowid

            for row in recipe:
                conn.execute("""
                    INSERT INTO material_transactions (
                        material_id, transaction_date,
                        transaction_type, quantity,
                        unit_cost, batch_id
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    row["material_id"],
                    today.isoformat(),
                    "Consumption",
                    row["quantity_required"] * quantity,
                    row["unit_cost"],
                    batch_id
                ))

            conn.execute("""
                UPDATE inventory
                SET stock_quantity = stock_quantity + ?,
                    last_updated = CURRENT_TIMESTAMP
                WHERE product_id = ?
            """, (quantity, product_id))

        # 7. Orders, invoices and payments
        customer_rows = conn.execute(
            "SELECT * FROM customers"
        ).fetchall()

        weekdays = {
            "Monday": 0,
            "Tuesday": 1,
            "Wednesday": 2,
            "Thursday": 3,
            "Friday": 4,
            "Saturday": 5,
            "Sunday": 6
        }

        for i in range(1, 16):
            customer = random.choice(customer_rows)

            order_date = month_start + timedelta(
                days=random.randint(0, today.day - 1)
            )

            due_date = order_date + timedelta(
                days=random.randint(3, 10)
            )

            if due_date <= today:
                status = "Delivered"
                delivery_date = due_date
            else:
                status = random.choice([
                    "Pending",
                    "In Production",
                    "Packaging",
                    "Ready"
                ])
                delivery_date = None

            cursor = conn.execute("""
                INSERT INTO orders (
                    customer_id, order_date,
                    original_due_date, due_date,
                    delivery_date, status
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                customer["customer_id"],
                order_date.isoformat(),
                due_date.isoformat(),
                due_date.isoformat(),
                delivery_date.isoformat()
                if delivery_date else None,
                status
            ))

            order_id = cursor.lastrowid
            total_amount = 0

            for product in product_rows:
                quantity = random.choice([
                    2000, 3000, 5000, 7000
                ])

                conn.execute("""
                    INSERT INTO order_items (
                        order_id, product_id,
                        quantity, unit_price, unit_cost
                    )
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    order_id,
                    product["product_id"],
                    quantity,
                    product["unit_price"],
                    product["unit_cost"]
                ))

                total_amount += (
                    quantity * product["unit_price"]
                )

            if status == "Delivered":
                cursor = conn.execute("""
                    INSERT INTO invoices (
                        invoice_number, order_id,
                        issue_date, amount
                    )
                    VALUES (?, ?, ?, ?)
                """, (
                    f"INV-{i:03d}",
                    order_id,
                    delivery_date.isoformat(),
                    total_amount
                ))

                invoice_id = cursor.lastrowid

                target_day = weekdays[
                    customer["payment_day"]
                ]

                days_until_payment = (
                    target_day - delivery_date.weekday()
                ) % 7

                payment_date = delivery_date + timedelta(
                    days=days_until_payment
                )

                if (
                    payment_date <= today
                    and random.random() < 0.65
                ):
                    conn.execute("""
                        INSERT INTO payments (
                            invoice_id, payment_date,
                            amount, payment_method
                        )
                        VALUES (?, ?, ?, ?)
                    """, (
                        invoice_id,
                        payment_date.isoformat(),
                        total_amount,
                        "Bank Transfer"
                    ))

        # 8. Business expenses
        expenses = [
            ("Raw Materials", "Material purchase", 1800000),
            ("Packaging", "Packaging supplies", 300000),
            ("Salaries", "Employee wages", 600000),
            ("Transportation", "Delivery costs", 200000),
            ("Electricity", "Factory electricity", 150000),
            ("Rent", "Factory rent", 150000)
        ]

        for category, description, amount in expenses:
            conn.execute("""
                INSERT INTO expenses (
                    expense_date, category,
                    description, amount, paid_date
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                month_start.isoformat(),
                category,
                description,
                amount,
                month_start.isoformat()
            ))

        conn.commit()
        print("Sample business data created successfully.")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    seed_data()
