
import streamlit as st
import pandas as pd
import plotly.express as px

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from database import get_connection


# ==========================
# HELPER FUNCTIONS
# ==========================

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


def to_cents(amount):
    return int(
        (Decimal(str(amount)) * 100).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP
        )
    )


def init_finished_products_db():

    conn = get_connection()

    try:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS
            finished_stock_adjustments (
                adjustment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                adjustment_date TEXT NOT NULL,
                adjustment_type TEXT NOT NULL
                    CHECK(adjustment_type IN (
                        'Adjustment In',
                        'Adjustment Out'
                    )),
                quantity INTEGER NOT NULL
                    CHECK(quantity > 0),
                stock_before INTEGER NOT NULL
                    CHECK(stock_before >= 0),
                stock_after INTEGER NOT NULL
                    CHECK(stock_after >= 0),
                notes TEXT NOT NULL,

                FOREIGN KEY (product_id)
                    REFERENCES products(product_id)
            );
        """)

        conn.commit()

    finally:

        conn.close()


def show_success(message):

    st.session_state["finished_product_message"] = message
    st.rerun()


# ==========================
# MAIN MODULE
# ==========================

def render_finished_products():

    init_finished_products_db()

    st.title("Finished Product Management")

    st.caption(
        "Manage finished goods, product information "
        "and available inventory"
    )

    if "finished_product_message" in st.session_state:

        st.success(
            st.session_state.pop(
                "finished_product_message"
            )
        )

    products = query("""
        SELECT
            p.product_id,
            p.name,
            p.unit_price,
            p.unit_cost,
            COALESCE(i.stock_quantity, 0)
                AS stock_quantity,
            i.last_updated
        FROM products p
        LEFT JOIN inventory i
            ON p.product_id = i.product_id
        ORDER BY p.name
    """)

    inventory_cost = (
        products["stock_quantity"]
        * products["unit_cost"]
    ).sum()

    inventory_sales_value = (
        products["stock_quantity"]
        * products["unit_price"]
    ).sum()

    # ==========================
    # SUMMARY METRICS
    # ==========================

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Total Products",
        len(products)
    )

    col2.metric(
        "Total Available Units",
        f"{products['stock_quantity'].sum():,}"
    )

    col3.metric(
        "Estimated Inventory Cost",
        money(inventory_cost)
    )

    col4.metric(
        "Potential Sales Value",
        money(inventory_sales_value)
    )

    st.caption(
        "Inventory values are estimates based on "
        "current product costs and selling prices. "
        "Potential sales value is not actual revenue."
    )

    st.divider()

    tab1, tab2, tab3, tab4 = st.tabs([
        "Inventory Overview",
        "Manage Products",
        "Stock Adjustments",
        "Stock History"
    ])

    # ==========================
    # TAB 1: INVENTORY OVERVIEW
    # ==========================

    with tab1:

        st.subheader("Finished Product Inventory")

        if products.empty:

            st.info("No products registered.")

        else:

            display = products.copy()

            display["stock_status"] = (
                display["stock_quantity"].apply(
                    lambda x:
                    "Out of Stock"
                    if x == 0
                    else "In Stock"
                )
            )

            display["inventory_cost"] = (
                display["stock_quantity"]
                * display["unit_cost"]
            )

            display["sales_value"] = (
                display["stock_quantity"]
                * display["unit_price"]
            )

            display["unit_margin"] = (
                display["unit_price"]
                - display["unit_cost"]
            )

            stock_filter = st.selectbox(
                "Stock Status",
                ["All", "In Stock", "Out of Stock"]
            )

            if stock_filter != "All":

                display = display[
                    display["stock_status"]
                    == stock_filter
                ]

            for column in [
                "unit_price",
                "unit_cost",
                "inventory_cost",
                "sales_value",
                "unit_margin"
            ]:

                display[column] = (
                    display[column].apply(money)
                )

            display = display[[
                "name",
                "stock_quantity",
                "unit_price",
                "unit_cost",
                "unit_margin",
                "inventory_cost",
                "sales_value",
                "stock_status"
            ]].rename(columns={
                "name": "Product",
                "stock_quantity": "Available Stock",
                "unit_price": "Selling Price",
                "unit_cost": "Unit Cost",
                "unit_margin": "Estimated Unit Margin",
                "inventory_cost": "Inventory Cost",
                "sales_value": "Potential Sales Value",
                "stock_status": "Status"
            })

            st.dataframe(
                display,
                width="stretch",
                hide_index=True
            )

            st.divider()

            left, right = st.columns(2)

            with left:

                st.subheader("Available Stock")

                fig = px.bar(
                    products,
                    x="name",
                    y="stock_quantity",
                    color="name",
                    text_auto=True,
                    labels={
                        "name": "Product",
                        "stock_quantity": "Units"
                    }
                )

                fig.update_layout(showlegend=False)

                st.plotly_chart(
                    fig,
                    width="stretch"
                )

            with right:

                st.subheader("Estimated Inventory Cost")

                chart_data = products.copy()

                chart_data["value"] = (
                    chart_data["stock_quantity"]
                    * chart_data["unit_cost"] / 100
                )

                fig = px.bar(
                    chart_data,
                    x="name",
                    y="value",
                    color="name",
                    text_auto=",.2f",
                    labels={
                        "name": "Product",
                        "value": "Value (USD)"
                    }
                )

                fig.update_layout(showlegend=False)

                st.plotly_chart(
                    fig,
                    width="stretch"
                )

            # Outstanding order requirements

            st.divider()

            st.subheader("Outstanding Order Requirements")

            demand = query("""
                SELECT
                    p.name AS product,
                    COALESCE(i.stock_quantity, 0)
                        AS available_stock,

                    COALESCE(SUM(
                        CASE
                            WHEN o.status NOT IN (
                                'Delivered',
                                'Cancelled'
                            )
                            THEN oi.quantity
                            ELSE 0
                        END
                    ), 0) AS pending_demand

                FROM products p

                LEFT JOIN inventory i
                    ON p.product_id = i.product_id

                LEFT JOIN order_items oi
                    ON p.product_id = oi.product_id

                LEFT JOIN orders o
                    ON oi.order_id = o.order_id

                GROUP BY
                    p.product_id,
                    p.name,
                    i.stock_quantity

                ORDER BY p.name
            """)

            demand["projected_remaining"] = (
                demand["available_stock"]
                - demand["pending_demand"]
            )

            demand["shortage"] = (
                -demand["projected_remaining"]
            ).clip(lower=0)

            st.dataframe(
                demand.rename(columns={
                    "product": "Product",
                    "available_stock": "Available Stock",
                    "pending_demand": "Pending Demand",
                    "projected_remaining":
                        "Projected Remaining",
                    "shortage": "Production Shortage"
                }),
                width="stretch",
                hide_index=True
            )

            for _, row in demand.iterrows():

                if row["shortage"] > 0:

                    st.warning(
                        f"{row['product']}: "
                        f"{int(row['shortage']):,} "
                        "additional units required "
                        "to fulfil outstanding orders."
                    )

            st.caption(
                "Pending demand is calculated from "
                "undelivered and non-cancelled orders. "
                "Stock is not reserved by this calculation."
            )

    # ==========================
    # TAB 2: MANAGE PRODUCTS
    # ==========================

    with tab2:

        st.subheader("Register New Product")

        with st.form("register_product_form"):

            name = st.text_input("Product Name")

            unit_price = st.number_input(
                "Selling Price (USD)",
                min_value=0.0,
                step=0.01,
                format="%.2f"
            )

            unit_cost = st.number_input(
                "Estimated Unit Cost (USD)",
                min_value=0.0,
                step=0.01,
                format="%.2f"
            )

            submitted = st.form_submit_button(
                "Register Product",
                type="primary"
            )

        if submitted:

            if not name.strip():

                st.error("Enter a product name.")

            else:

                conn = get_connection()

                try:

                    conn.execute("BEGIN IMMEDIATE")

                    duplicate = conn.execute("""
                        SELECT product_id
                        FROM products
                        WHERE LOWER(name) = LOWER(?)
                    """, (name.strip(),)).fetchone()

                    if duplicate:

                        raise ValueError(
                            "Product already exists."
                        )

                    cursor = conn.execute("""
                        INSERT INTO products (
                            name,
                            unit_price,
                            unit_cost
                        )
                        VALUES (?, ?, ?)
                    """, (
                        name.strip(),
                        to_cents(unit_price),
                        to_cents(unit_cost)
                    ))

                    conn.execute("""
                        INSERT INTO inventory (
                            product_id,
                            stock_quantity
                        )
                        VALUES (?, 0)
                    """, (cursor.lastrowid,))

                    conn.commit()

                    show_success(
                        "Product registered successfully."
                    )

                except Exception as error:

                    conn.rollback()
                    st.error(str(error))

                finally:

                    conn.close()

        st.divider()

        st.subheader("Update Existing Product")

        if products.empty:

            st.info("No products available.")

        else:

            options = {
                int(row["product_id"]): row["name"]
                for _, row in products.iterrows()
            }

            selected_id = st.selectbox(
                "Select Product",
                options=list(options),
                format_func=lambda x: options[x],
                key="edit_finished_product"
            )

            selected = products[
                products["product_id"] == selected_id
            ].iloc[0]

            with st.form(
                f"edit_product_{selected_id}"
            ):

                new_name = st.text_input(
                    "Product Name",
                    value=selected["name"]
                )

                new_price = st.number_input(
                    "Selling Price (USD)",
                    min_value=0.0,
                    value=float(
                        selected["unit_price"] / 100
                    ),
                    step=0.01,
                    format="%.2f"
                )

                new_cost = st.number_input(
                    "Estimated Unit Cost (USD)",
                    min_value=0.0,
                    value=float(
                        selected["unit_cost"] / 100
                    ),
                    step=0.01,
                    format="%.2f"
                )

                update = st.form_submit_button(
                    "Update Product",
                    type="primary"
                )

            if update:

                if not new_name.strip():

                    st.error(
                        "Product name cannot be empty."
                    )

                else:

                    conn = get_connection()

                    try:

                        conn.execute("BEGIN IMMEDIATE")

                        duplicate = conn.execute("""
                            SELECT product_id
                            FROM products
                            WHERE LOWER(name) = LOWER(?)
                            AND product_id != ?
                        """, (
                            new_name.strip(),
                            selected_id
                        )).fetchone()

                        if duplicate:

                            raise ValueError(
                                "Product name already exists."
                            )

                        conn.execute("""
                            UPDATE products
                            SET name = ?,
                                unit_price = ?,
                                unit_cost = ?
                            WHERE product_id = ?
                        """, (
                            new_name.strip(),
                            to_cents(new_price),
                            to_cents(new_cost),
                            selected_id
                        ))

                        conn.commit()

                        show_success(
                            "Product updated successfully."
                        )

                    except Exception as error:

                        conn.rollback()
                        st.error(str(error))

                    finally:

                        conn.close()

            st.caption(
                "Price changes apply to future orders. "
                "Existing order item prices and costs "
                "are preserved."
            )

    # ==========================
    # TAB 3: STOCK ADJUSTMENTS
    # ==========================

    with tab3:

        st.subheader("Adjust Finished Product Stock")

        st.info(
            "Use stock adjustments for physical stock "
            "corrections, opening quantities or damaged goods. "
            "Use Manufacturing for normal production."
        )

        if products.empty:

            st.info("Register a product first.")

        else:

            options = {
                int(row["product_id"]): row["name"]
                for _, row in products.iterrows()
            }

            product_id = st.selectbox(
                "Select Product",
                options=list(options),
                format_func=lambda x: options[x],
                key="adjust_finished_product"
            )

            selected = products[
                products["product_id"] == product_id
            ].iloc[0]

            current_stock = int(
                selected["stock_quantity"]
            )

            st.metric(
                "Current Available Stock",
                f"{current_stock:,} units"
            )

            adjustment_type = st.selectbox(
                "Adjustment Type",
                [
                    "Adjustment In",
                    "Adjustment Out"
                ]
            )

            quantity = st.number_input(
                "Quantity",
                min_value=1,
                value=1,
                step=1,
                key=f"finished_qty_{product_id}"
            )

            projected_stock = (
                current_stock + quantity
                if adjustment_type == "Adjustment In"
                else current_stock - quantity
            )

            st.metric(
                "Projected Stock",
                f"{projected_stock:,} units"
            )

            if projected_stock < 0:

                st.error(
                    "Insufficient finished product stock."
                )

            with st.form(
                f"stock_adjustment_{product_id}",
                clear_on_submit=True
            ):

                adjustment_date = st.date_input(
                    "Adjustment Date",
                    value=date.today(),
                    max_value=date.today()
                )

                notes = st.text_area(
                    "Adjustment Reason"
                )

                confirmed = st.checkbox(
                    "I confirm this stock adjustment."
                )

                submitted = st.form_submit_button(
                    "Record Adjustment",
                    type="primary"
                )

            if submitted:

                if not confirmed:

                    st.error(
                        "Please confirm the adjustment."
                    )

                elif not notes.strip():

                    st.error(
                        "An adjustment reason is required."
                    )

                else:

                    conn = get_connection()

                    try:

                        conn.execute("BEGIN IMMEDIATE")

                        conn.execute("""
                            INSERT OR IGNORE INTO inventory (
                                product_id,
                                stock_quantity
                            )
                            VALUES (?, 0)
                        """, (product_id,))

                        current = conn.execute("""
                            SELECT stock_quantity
                            FROM inventory
                            WHERE product_id = ?
                        """, (product_id,)).fetchone()

                        stock_before = int(
                            current["stock_quantity"]
                        )

                        stock_after = (
                            stock_before + quantity
                            if adjustment_type
                            == "Adjustment In"
                            else stock_before - quantity
                        )

                        if stock_after < 0:

                            raise ValueError(
                                "Insufficient finished "
                                "product stock."
                            )

                        conn.execute("""
                            UPDATE inventory
                            SET stock_quantity = ?,
                                last_updated = CURRENT_TIMESTAMP
                            WHERE product_id = ?
                        """, (
                            stock_after,
                            product_id
                        ))

                        conn.execute("""
                            INSERT INTO
                            finished_stock_adjustments (
                                product_id,
                                adjustment_date,
                                adjustment_type,
                                quantity,
                                stock_before,
                                stock_after,
                                notes
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                        """, (
                            product_id,
                            adjustment_date.isoformat(),
                            adjustment_type,
                            quantity,
                            stock_before,
                            stock_after,
                            notes.strip()
                        ))

                        conn.commit()

                        show_success(
                            "Stock adjustment recorded "
                            "successfully."
                        )

                    except Exception as error:

                        conn.rollback()
                        st.error(str(error))

                    finally:

                        conn.close()

            st.caption(
                "Stock adjustments do not automatically "
                "create cash expenses or sales revenue."
            )

    # ==========================
    # TAB 4: STOCK HISTORY
    # ==========================

    with tab4:

        st.subheader("Finished Product Stock History")

        history = query("""
            SELECT
                a.adjustment_date AS movement_date,
                p.name AS product,
                a.adjustment_type AS movement_type,
                CASE
                    WHEN a.adjustment_type = 'Adjustment In'
                    THEN a.quantity
                    ELSE -a.quantity
                END AS quantity,
                'ADJ-' || a.adjustment_id AS reference,
                a.notes AS notes

            FROM finished_stock_adjustments a

            JOIN products p
                ON a.product_id = p.product_id

            UNION ALL

            SELECT
                o.delivery_date AS movement_date,
                p.name AS product,
                'Delivery' AS movement_type,
                -oi.quantity AS quantity,
                'ORD-' || o.order_id AS reference,
                'Customer order delivery' AS notes

            FROM order_items oi

            JOIN orders o
                ON oi.order_id = o.order_id

            JOIN products p
                ON oi.product_id = p.product_id

            WHERE o.status = 'Delivered'
            AND o.delivery_date IS NOT NULL

            UNION ALL

            SELECT
                b.production_date AS movement_date,
                p.name AS product,
                'Production' AS movement_type,
                b.quantity AS quantity,
                'BATCH-' || b.batch_id AS reference,
                b.notes AS notes

            FROM production_batches b

            JOIN products p
                ON b.product_id = p.product_id

            ORDER BY movement_date DESC
        """)

        if history.empty:

            st.info("No stock movement records available.")

        else:

            col1, col2 = st.columns(2)

            with col1:

                product_filter = st.selectbox(
                    "Filter Product",
                    ["All"] + sorted(
                        history["product"].unique().tolist()
                    )
                )

            with col2:

                movement_filter = st.selectbox(
                    "Movement Type",
                    [
                        "All",
                        "Production",
                        "Delivery",
                        "Adjustment In",
                        "Adjustment Out"
                    ]
                )

            earliest = pd.to_datetime(
                history["movement_date"]
            ).min().date()

            col3, col4 = st.columns(2)

            with col3:

                from_date = st.date_input(
                    "From Date",
                    value=earliest,
                    key="finished_history_from"
                )

            with col4:

                to_date = st.date_input(
                    "To Date",
                    value=date.today(),
                    key="finished_history_to"
                )

            if from_date > to_date:

                st.error("Invalid date range.")

            else:

                filtered = history[
                    (
                        history["movement_date"]
                        >= from_date.isoformat()
                    )
                    &
                    (
                        history["movement_date"]
                        <= to_date.isoformat()
                    )
                ].copy()

                if product_filter != "All":

                    filtered = filtered[
                        filtered["product"]
                        == product_filter
                    ]

                if movement_filter != "All":

                    filtered = filtered[
                        filtered["movement_type"]
                        == movement_filter
                    ]

                stock_in = filtered.loc[
                    filtered["quantity"] > 0,
                    "quantity"
                ].sum()

                stock_out = -filtered.loc[
                    filtered["quantity"] < 0,
                    "quantity"
                ].sum()

                col1, col2, col3 = st.columns(3)

                col1.metric(
                    "Stock In",
                    f"{stock_in:,}"
                )

                col2.metric(
                    "Stock Out",
                    f"{stock_out:,}"
                )

                col3.metric(
                    "Net Movement",
                    f"{stock_in - stock_out:,}"
                )

                st.dataframe(
                    filtered.rename(columns={
                        "movement_date": "Date",
                        "product": "Product",
                        "movement_type": "Movement",
                        "quantity": "Quantity",
                        "reference": "Reference",
                        "notes": "Notes"
                    }),
                    width="stretch",
                    hide_index=True
                )

                st.caption(
                    f"Showing {len(filtered)} movements"
                )

                st.download_button(
                    "Download Stock History",
                    data=filtered.to_csv(
                        index=False
                    ).encode("utf-8-sig"),
                    file_name="finished_stock_history.csv",
                    mime="text/csv"
                )

        st.caption(
            "Historical production and delivery records "
            "are shown alongside recorded stock adjustments. "
            "Legacy opening balances may not appear here, "
            "so net movement is not necessarily equal "
            "to current inventory."
        )
