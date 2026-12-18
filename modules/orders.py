
import streamlit as st
import pandas as pd

from datetime import date, timedelta
from database import get_connection


def query(sql, params=()):
    conn = get_connection()

    try:
        return pd.read_sql_query(
            sql, conn, params=params
        )
    finally:
        conn.close()


def money(amount):
    return f"${amount / 100:,.2f}"


# ==========================
# CREATE ORDER
# ==========================

def create_order(customer_id, order_date, due_date, items):

    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        cursor = conn.execute("""
            INSERT INTO orders (
                customer_id,
                order_date,
                original_due_date,
                due_date,
                status
            )
            VALUES (?, ?, ?, ?, 'Pending')
        """, (
            customer_id,
            order_date.isoformat(),
            due_date.isoformat(),
            due_date.isoformat()
        ))

        order_id = cursor.lastrowid

        for item in items:
            conn.execute("""
                INSERT INTO order_items (
                    order_id,
                    product_id,
                    quantity,
                    unit_price,
                    unit_cost
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                order_id,
                item["product_id"],
                item["quantity"],
                item["unit_price"],
                item["unit_cost"]
            ))

        conn.commit()

        return order_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================
# ORDER MANAGEMENT PAGE
# ==========================

def render_orders():

    st.title("Order Management")
    st.caption("Manage customer orders and delivery schedules")

    orders = query("""
        SELECT
            o.order_id,
            c.name AS customer,
            o.order_date,
            o.original_due_date,
            o.due_date,
            o.status,
            COALESCE(SUM(
                oi.quantity * oi.unit_price
            ), 0) AS total_amount
        FROM orders o
        JOIN customers c
            ON o.customer_id = c.customer_id
        LEFT JOIN order_items oi
            ON o.order_id = oi.order_id
        GROUP BY o.order_id
        ORDER BY o.due_date
    """)

    active = orders[
        ~orders["status"].isin(
            ["Delivered", "Cancelled"]
        )
    ]

    overdue = active[
        active["due_date"] < date.today().isoformat()
    ]

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Total Orders", len(orders))
    col2.metric("Active Orders", len(active))
    col3.metric(
        "Delivered",
        len(orders[orders["status"] == "Delivered"])
    )
    col4.metric("Overdue", len(overdue))

    st.divider()

    tab1, tab2, tab3 = st.tabs([
        "Order Overview",
        "Create Order",
        "Manage Order"
    ])

    # ==========================
    # ORDER OVERVIEW
    # ==========================

    with tab1:

        st.subheader("All Orders")

        col1, col2 = st.columns(2)

        customer_filter = col1.selectbox(
            "Customer",
            ["All"] + sorted(
                orders["customer"].unique().tolist()
            )
        )

        status_filter = col2.selectbox(
            "Order Status",
            [
                "All",
                "Pending",
                "In Production",
                "Packaging",
                "Ready",
                "Delivered",
                "Cancelled"
            ]
        )

        filtered = orders.copy()

        if customer_filter != "All":
            filtered = filtered[
                filtered["customer"] == customer_filter
            ]

        if status_filter != "All":
            filtered = filtered[
                filtered["status"] == status_filter
            ]

        filtered["total_amount"] = (
            filtered["total_amount"].apply(money)
        )

        st.dataframe(
            filtered,
            hide_index=True,
            width="stretch",
            column_config={
                "order_id": "Order ID",
                "customer": "Customer",
                "order_date": "Order Date",
                "original_due_date": "Original Deadline",
                "due_date": "Current Deadline",
                "status": "Status",
                "total_amount": "Order Value"
            }
        )

        st.caption(f"Showing {len(filtered)} orders")

    # ==========================
    # CREATE ORDER FORM
    # ==========================

    with tab2:

        st.subheader("Create New Order")

        customers = query("""
            SELECT customer_id, name
            FROM customers
            ORDER BY name
        """)

        products = query("""
            SELECT *
            FROM products
            ORDER BY name
        """)

        if customers.empty or products.empty:
            st.warning("Customers and products are required.")

        else:

            customer_options = dict(zip(
                customers["customer_id"],
                customers["name"]
            ))

            customer_id = st.selectbox(
                "Select Customer",
                list(customer_options.keys()),
                format_func=lambda x: customer_options[x]
            )

            col1, col2 = st.columns(2)

            order_date = col1.date_input(
                "Order Date",
                value=date.today()
            )

            due_date = col2.date_input(
                "Delivery Deadline",
                value=date.today() + timedelta(days=7)
            )

            st.markdown("#### Product Quantities")

            items = []
            total = 0

            for _, product in products.iterrows():

                col1, col2, col3 = st.columns(3)

                col1.write(product["name"])

                col1.caption(
                    f"Unit price: {money(product['unit_price'])}"
                )

                quantity = col2.number_input(
                    "Quantity",
                    min_value=0,
                    value=0,
                    step=100,
                    key=f"qty_{product['product_id']}"
                )

                subtotal = quantity * product["unit_price"]

                col3.metric(
                    "Subtotal",
                    money(subtotal)
                )

                if quantity > 0:

                    items.append({
                        "product_id": int(product["product_id"]),
                        "quantity": int(quantity),
                        "unit_price": int(product["unit_price"]),
                        "unit_cost": int(product["unit_cost"])
                    })

                    total += subtotal

            st.divider()
            st.metric("Total Order Value", money(total))

            if st.button(
                "Create Order",
                type="primary"
            ):

                if not items:
                    st.error("Enter at least one product quantity.")

                elif due_date < order_date:
                    st.error(
                        "Deadline cannot be before the order date."
                    )

                else:
                    try:
                        order_id = create_order(
                            int(customer_id),
                            order_date,
                            due_date,
                            items
                        )

                        st.session_state["order_message"] = (
                            f"Order ORD-{order_id:03d} "
                            "created successfully."
                        )

                        st.rerun()

                    except Exception as error:
                        st.error(str(error))

    # ==========================
    # MANAGE EXISTING ORDER
    # ==========================

    with tab3:

        st.subheader("Manage Existing Order")

        if orders.empty:
            st.info("No orders available.")

        else:

            order_options = {
                int(row["order_id"]):
                f"ORD-{int(row['order_id']):03d}"
                f" | {row['customer']}"
                f" | {row['status']}"

                for _, row in orders.iterrows()
            }

            selected_id = st.selectbox(
                "Select Order",
                list(order_options.keys()),
                format_func=lambda x: order_options[x]
            )

            selected = orders[
                orders["order_id"] == selected_id
            ].iloc[0]

            col1, col2, col3 = st.columns(3)

            col1.metric(
                "Customer",
                selected["customer"]
            )

            col2.metric(
                "Order Value",
                money(selected["total_amount"])
            )

            col3.metric(
                "Current Status",
                selected["status"]
            )

            details = query("""
                SELECT
                    p.name AS product,
                    oi.quantity,
                    oi.unit_price,
                    oi.quantity * oi.unit_price
                        AS subtotal
                FROM order_items oi
                JOIN products p
                    ON oi.product_id = p.product_id
                WHERE oi.order_id = ?
            """, (selected_id,))

            details["unit_price"] = (
                details["unit_price"].apply(money)
            )

            details["subtotal"] = (
                details["subtotal"].apply(money)
            )

            st.dataframe(
                details,
                hide_index=True,
                width="stretch"
            )

            st.divider()

            if selected["status"] in [
                "Delivered", "Cancelled"
            ]:

                st.info(
                    "Completed or cancelled orders "
                    "cannot be modified."
                )

            else:

                statuses = [
                    "Pending",
                    "In Production",
                    "Packaging",
                    "Ready",
                    "Cancelled"
                ]

                if selected["status"] == "Ready":
                    statuses.insert(-1, "Delivered")

                st.write(
                    "Original deadline:",
                    selected["original_due_date"]
                )

                new_status = st.selectbox(
                    "Update Status",
                    statuses,
                    index=statuses.index(
                        selected["status"]
                    ),
                    key=f"status_{selected_id}"
                )

                new_due_date = st.date_input(
                    "Update Delivery Deadline",
                    value=date.fromisoformat(
                        selected["due_date"]
                    ),
                    key=f"deadline_{selected_id}"
                )

                delivery_date = None
                if new_status == "Delivered":
                    delivery_date = st.date_input(
                        "Actual Delivery Date",
                        value=date.today(),
                        min_value=date.fromisoformat(selected["order_date"]),
                        max_value=date.today(),
                        key=f"delivery_{selected_id}"
                    )
                    st.warning("Delivery will deduct finished product stock and lock this order.")
                    confirmed = st.checkbox(
                        "Confirm products have been delivered",
                        key=f"delivered_{selected_id}"
                    )
                elif new_status == "Cancelled":
                    confirmed = st.checkbox(
                        "Confirm order cancellation",
                        key=f"cancel_{selected_id}"
                    )
                else:
                    confirmed = True

                if st.button(
                    "Save Changes",
                    type="primary",
                    disabled=not confirmed
                ):

                    if new_due_date < date.fromisoformat(
                        selected["order_date"]
                    ):

                        st.error("Invalid delivery deadline.")

                    else:

                        conn = get_connection()

                        try:

                            conn.execute("BEGIN IMMEDIATE")
                            current = conn.execute(
                                "SELECT status, order_date FROM orders WHERE order_id = ?",
                                (selected_id,)
                            ).fetchone()
                            if current is None or current["status"] != selected["status"]:
                                raise ValueError("Order changed. Refresh and try again.")
                            if new_status == "Delivered":
                                if current["status"] != "Ready":
                                    raise ValueError("Only ready orders can be delivered.")
                                if not date.fromisoformat(current["order_date"]) <= delivery_date <= date.today():
                                    raise ValueError("Invalid actual delivery date.")
                                items = conn.execute("""
                                    SELECT oi.product_id, p.name, SUM(oi.quantity) AS quantity
                                    FROM order_items oi
                                    JOIN products p ON p.product_id = oi.product_id
                                    WHERE oi.order_id = ?
                                    GROUP BY oi.product_id, p.name
                                """, (selected_id,)).fetchall()
                                if not items:
                                    raise ValueError("Order has no products.")
                                for item in items:
                                    result = conn.execute("""
                                        UPDATE inventory
                                        SET stock_quantity = stock_quantity - ?,
                                            last_updated = CURRENT_TIMESTAMP
                                        WHERE product_id = ? AND stock_quantity >= ?
                                    """, (item["quantity"], item["product_id"], item["quantity"]))
                                    if result.rowcount != 1:
                                        raise ValueError(f"Insufficient finished stock: {item['name']} (required: {item['quantity']})")
                            result = conn.execute("""
                                UPDATE orders
                                SET status = ?, due_date = ?, delivery_date = ?
                                WHERE order_id = ? AND status NOT IN ('Delivered', 'Cancelled')
                            """, (new_status, new_due_date.isoformat(),
                                  delivery_date.isoformat() if delivery_date else None,
                                  selected_id))
                            if result.rowcount != 1:
                                raise ValueError("Order could not be updated.")

                            conn.commit()

                            st.session_state["order_message"] = (
                                "Order updated successfully."
                            )

                            st.rerun()

                        except Exception as error:
                            conn.rollback()
                            st.error(str(error))

                        finally:
                            conn.close()

    if "order_message" in st.session_state:
        st.success(
            st.session_state.pop("order_message")
        )
