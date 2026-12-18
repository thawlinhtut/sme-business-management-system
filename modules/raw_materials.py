
import sqlite3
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
        return pd.read_sql_query(sql, conn, params=params)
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


def get_materials():
    return query("""
        SELECT *
        FROM raw_material_stock
        ORDER BY name
    """)


def show_success(message):
    st.session_state["material_message"] = message
    st.rerun()


# ==========================
# RAW MATERIAL MANAGEMENT
# ==========================

def render_raw_materials():

    st.title("Raw Material Management")

    st.caption(
        "Manage raw material inventory, purchases "
        "and stock movements"
    )

    if "material_message" in st.session_state:
        st.success(
            st.session_state.pop("material_message")
        )

    materials = get_materials()

    low_stock = materials[
        materials["available_stock"]
        <= materials["minimum_stock"]
    ]

    stock_value = (
        materials["available_stock"]
        * materials["unit_cost"]
    ).sum()

    purchases = query("""
        SELECT COALESCE(
            SUM(ROUND(quantity * unit_cost)), 0
        ) AS total
        FROM material_transactions
        WHERE transaction_type = 'Purchase'
    """)

    # ==========================
    # SUMMARY METRICS
    # ==========================

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Total Materials",
        len(materials)
    )

    col2.metric(
        "Estimated Stock Value",
        money(stock_value)
    )

    col3.metric(
        "Low Stock Materials",
        len(low_stock)
    )

    col4.metric(
        "Recorded Purchases",
        money(purchases.iloc[0]["total"])
    )

    st.caption(
        "Stock value is estimated using current "
        "material unit costs."
    )

    st.divider()

    tab1, tab2, tab3, tab4 = st.tabs([
        "Material Overview",
        "Manage Materials",
        "Stock Transactions",
        "Transaction History"
    ])

    # ==========================
    # TAB 1: MATERIAL OVERVIEW
    # ==========================

    with tab1:

        st.subheader("Current Raw Material Stock")

        if materials.empty:

            st.info("No raw materials registered.")

        else:

            stock_filter = st.selectbox(
                "Stock Status",
                ["All", "Sufficient", "Low Stock", "Out of Stock"]
            )

            display = materials.copy()

            display["status"] = display.apply(
                lambda row:
                    "Out of Stock"
                    if row["available_stock"] <= 0
                    else "Low Stock"
                    if row["available_stock"]
                    <= row["minimum_stock"]
                    else "Sufficient",
                axis=1
            )

            if stock_filter != "All":
                display = display[
                    display["status"] == stock_filter
                ]

            display["stock_value"] = (
                display["available_stock"]
                * display["unit_cost"]
            )

            display["unit_cost"] = (
                display["unit_cost"].apply(money)
            )

            display["stock_value"] = (
                display["stock_value"].apply(money)
            )

            display = display[[
                "name",
                "unit",
                "available_stock",
                "minimum_stock",
                "unit_cost",
                "stock_value",
                "status"
            ]].rename(columns={
                "name": "Material",
                "unit": "Unit",
                "available_stock": "Available Stock",
                "minimum_stock": "Minimum Stock",
                "unit_cost": "Unit Cost",
                "stock_value": "Estimated Value",
                "status": "Status"
            })

            st.dataframe(
                display,
                width="stretch",
                hide_index=True
            )

            st.caption(
                f"Showing {len(display)} materials"
            )

            st.divider()

            st.subheader("Low Stock Alerts")

            if low_stock.empty:

                st.success(
                    "All materials are above minimum stock."
                )

            else:

                for _, row in low_stock.iterrows():

                    st.warning(
                        f"{row['name']}: "
                        f"{row['available_stock']:,.3f} "
                        f"{row['unit']} remaining. "
                        f"Minimum: "
                        f"{row['minimum_stock']:,.3f} "
                        f"{row['unit']}."
                    )

            st.divider()

            st.subheader("Estimated Inventory Value")

            chart_data = materials.copy()

            chart_data["value"] = (
                chart_data["available_stock"]
                * chart_data["unit_cost"] / 100
            )

            fig = px.bar(
                chart_data,
                x="name",
                y="value",
                color="name",
                text_auto=",.2f",
                labels={
                    "name": "Material",
                    "value": "Estimated Value (USD)"
                }
            )

            fig.update_layout(showlegend=False)

            st.plotly_chart(
                fig,
                width="stretch"
            )

    # ==========================
    # TAB 2: MANAGE MATERIALS
    # ==========================

    with tab2:

        st.subheader("Register New Material")

        with st.form("add_material_form"):

            name = st.text_input("Material Name")

            unit = st.selectbox(
                "Measurement Unit",
                [
                    "kg",
                    "g",
                    "L",
                    "ml",
                    "pcs",
                    "bags",
                    "boxes",
                    "rolls",
                    "m"
                ]
            )

            unit_cost = st.number_input(
                "Unit Cost (USD)",
                min_value=0.0,
                step=0.01,
                format="%.2f"
            )

            minimum_stock = st.number_input(
                "Minimum Stock Level",
                min_value=0.0,
                step=1.0,
                format="%.3f"
            )

            submitted = st.form_submit_button(
                "Register Material",
                type="primary"
            )

        if submitted:

            if not name.strip():

                st.error("Please enter a material name.")

            else:

                conn = get_connection()

                try:

                    conn.execute("BEGIN IMMEDIATE")

                    duplicate = conn.execute("""
                        SELECT material_id
                        FROM raw_materials
                        WHERE LOWER(name) = LOWER(?)
                    """, (name.strip(),)).fetchone()

                    if duplicate:
                        raise ValueError(
                            "This material already exists."
                        )

                    conn.execute("""
                        INSERT INTO raw_materials (
                            name,
                            unit,
                            unit_cost,
                            minimum_stock
                        )
                        VALUES (?, ?, ?, ?)
                    """, (
                        name.strip(),
                        unit,
                        to_cents(unit_cost),
                        minimum_stock
                    ))

                    conn.commit()

                    show_success(
                        "Material registered successfully."
                    )

                except Exception as error:

                    conn.rollback()
                    st.error(str(error))

                finally:

                    conn.close()

        st.divider()

        st.subheader("Update Existing Material")

        if materials.empty:

            st.info("No materials available to update.")

        else:

            material_options = {
                int(row["material_id"]): row["name"]
                for _, row in materials.iterrows()
            }

            selected_id = st.selectbox(
                "Select Material",
                options=list(material_options),
                format_func=lambda x: material_options[x],
                key="edit_material_select"
            )

            selected = materials[
                materials["material_id"] == selected_id
            ].iloc[0]

            with st.form(
                f"edit_material_form_{selected_id}"
            ):

                new_name = st.text_input(
                    "Material Name",
                    value=selected["name"]
                )

                st.write(
                    f"Measurement Unit: {selected['unit']}"
                )

                new_cost = st.number_input(
                    "Current Unit Cost (USD)",
                    min_value=0.0,
                    value=float(
                        selected["unit_cost"] / 100
                    ),
                    step=0.01,
                    format="%.2f"
                )

                new_minimum = st.number_input(
                    "Minimum Stock Level",
                    min_value=0.0,
                    value=float(
                        selected["minimum_stock"]
                    ),
                    step=1.0,
                    format="%.3f"
                )

                update = st.form_submit_button(
                    "Update Material",
                    type="primary"
                )

            if update:

                if not new_name.strip():

                    st.error(
                        "Material name cannot be empty."
                    )

                else:

                    conn = get_connection()

                    try:

                        conn.execute("BEGIN IMMEDIATE")

                        duplicate = conn.execute("""
                            SELECT material_id
                            FROM raw_materials
                            WHERE LOWER(name) = LOWER(?)
                            AND material_id != ?
                        """, (
                            new_name.strip(),
                            selected_id
                        )).fetchone()

                        if duplicate:
                            raise ValueError(
                                "Material name already exists."
                            )

                        conn.execute("""
                            UPDATE raw_materials
                            SET name = ?,
                                unit_cost = ?,
                                minimum_stock = ?
                            WHERE material_id = ?
                        """, (
                            new_name.strip(),
                            to_cents(new_cost),
                            new_minimum,
                            selected_id
                        ))

                        conn.commit()

                        show_success(
                            "Material updated successfully."
                        )

                    except Exception as error:

                        conn.rollback()
                        st.error(str(error))

                    finally:

                        conn.close()

    # ==========================
    # TAB 3: STOCK TRANSACTIONS
    # ==========================

    with tab3:

        st.subheader("Record Stock Transaction")

        if materials.empty:

            st.info("Register a material first.")

        else:

            material_options = {
                int(row["material_id"]): row["name"]
                for _, row in materials.iterrows()
            }

            material_id = st.selectbox(
                "Select Raw Material",
                options=list(material_options),
                format_func=lambda x: material_options[x],
                key="transaction_material"
            )

            selected = materials[
                materials["material_id"] == material_id
            ].iloc[0]

            col1, col2 = st.columns(2)

            col1.metric(
                "Available Stock",
                f"{selected['available_stock']:,.3f} "
                f"{selected['unit']}"
            )

            col2.metric(
                "Current Unit Cost",
                money(selected["unit_cost"])
            )

            transaction_type = st.selectbox(
                "Transaction Type",
                [
                    "Purchase",
                    "Opening Stock",
                    "Adjustment In",
                    "Adjustment Out"
                ]
            )

            descriptions = {
                "Purchase":
                    "Record newly purchased materials.",
                "Opening Stock":
                    "Record initial inventory without "
                    "creating an expense.",
                "Adjustment In":
                    "Increase stock to correct a discrepancy.",
                "Adjustment Out":
                    "Decrease stock for losses or corrections."
            }

            st.caption(
                descriptions[transaction_type]
            )

            transaction_date = st.date_input(
                "Transaction Date",
                value=date.today(),
                max_value=date.today(),
                key="material_transaction_date"
            )

            quantity = st.number_input(
                f"Quantity ({selected['unit']})",
                min_value=0.0,
                step=1.0,
                format="%.3f",
                key=f"material_qty_{material_id}"
            )

            transaction_cost = int(
                selected["unit_cost"]
            )

            paid_date = None

            if transaction_type == "Purchase":

                purchase_price = st.number_input(
                    "Purchase Unit Cost (USD)",
                    min_value=0.01,
                    value=max(
                        0.01,
                        float(
                            selected["unit_cost"] / 100
                        )
                    ),
                    step=0.01,
                    format="%.2f",
                    key=f"purchase_cost_{material_id}"
                )

                transaction_cost = to_cents(
                    purchase_price
                )

            total_cost = int(
                (
                    Decimal(str(quantity))
                    * transaction_cost
                ).quantize(
                    Decimal("1"),
                    rounding=ROUND_HALF_UP
                )
            )

            if transaction_type == "Purchase":

                st.metric(
                    "Total Purchase Cost",
                    money(total_cost)
                )

                payment_status = st.radio(
                    "Payment Status",
                    ["Paid", "Unpaid"],
                    horizontal=True
                )

                if payment_status == "Paid":

                    paid_date = st.date_input(
                        "Payment Date",
                        value=date.today(),
                        min_value=transaction_date,
                        max_value=date.today(),
                        key="material_payment_date"
                    )

                st.info(
                    "This purchase will automatically "
                    "create an expense in Finance. "
                    "Do not record it again manually."
                )

            notes = st.text_area(
                "Supplier / Reference / Notes",
                key="material_transaction_notes"
            )

            confirmed = st.checkbox(
                "I confirm that this transaction is correct.",
                key="confirm_material_transaction"
            )

            if st.button(
                "Record Transaction",
                type="primary",
                disabled=not confirmed
            ):

                if quantity <= 0:

                    st.error(
                        "Quantity must be greater than zero."
                    )

                elif (
                    transaction_type == "Purchase"
                    and total_cost <= 0
                ):

                    st.error(
                        "Purchase cost must be greater than zero."
                    )

                elif (
                    transaction_type.startswith("Adjustment")
                    and not notes.strip()
                ):

                    st.error(
                        "Please provide an adjustment reason."
                    )

                else:

                    conn = get_connection()

                    try:

                        conn.execute("BEGIN IMMEDIATE")

                        current = conn.execute("""
                            SELECT *
                            FROM raw_material_stock
                            WHERE material_id = ?
                        """, (material_id,)).fetchone()

                        if current is None:
                            raise ValueError(
                                "Material does not exist."
                            )

                        if (
                            transaction_type == "Adjustment Out"
                            and quantity > current["available_stock"]
                        ):
                            raise ValueError(
                                "Insufficient raw material stock."
                            )

                        if transaction_type == "Opening Stock":

                            existing = conn.execute("""
                                SELECT 1
                                FROM material_transactions
                                WHERE material_id = ?
                                LIMIT 1
                            """, (material_id,)).fetchone()

                            if existing:
                                raise ValueError(
                                    "Opening stock can only be "
                                    "recorded before other transactions."
                                )

                        cursor = conn.execute("""
                            INSERT INTO material_transactions (
                                material_id,
                                transaction_date,
                                transaction_type,
                                quantity,
                                unit_cost,
                                notes
                            )
                            VALUES (?, ?, ?, ?, ?, ?)
                        """, (
                            material_id,
                            transaction_date.isoformat(),
                            transaction_type,
                            quantity,
                            transaction_cost,
                            notes.strip()
                        ))

                        transaction_id = cursor.lastrowid

                        # Automatically record purchase expense

                        if transaction_type == "Purchase":

                            description = (
                                f"Material purchase: "
                                f"{current['name']} - "
                                f"{quantity:g} "
                                f"{current['unit']} "
                                f"[MAT-{transaction_id:04d}]"
                            )

                            if notes.strip():
                                description += (
                                    f" | {notes.strip()}"
                                )

                            conn.execute("""
                                INSERT INTO expenses (
                                    expense_date,
                                    category,
                                    description,
                                    amount,
                                    paid_date
                                )
                                VALUES (?, ?, ?, ?, ?)
                            """, (
                                transaction_date.isoformat(),
                                "Raw Materials",
                                description,
                                total_cost,
                                paid_date.isoformat()
                                if paid_date else None
                            ))

                            # Update current material cost

                            conn.execute("""
                                UPDATE raw_materials
                                SET unit_cost = ?
                                WHERE material_id = ?
                            """, (
                                transaction_cost,
                                material_id
                            ))

                        conn.commit()

                        st.session_state[
                            "reset_material_confirmation"
                        ] = True

                        show_success(
                            "Stock transaction recorded successfully."
                        )

                    except Exception as error:

                        conn.rollback()
                        st.error(str(error))

                    finally:

                        conn.close()

            st.caption(
                "Production consumption will be handled "
                "automatically by the Manufacturing module."
            )

    # ==========================
    # TAB 4: TRANSACTION HISTORY
    # ==========================

    with tab4:

        st.subheader("Material Transaction History")

        history = query("""
            SELECT
                t.transaction_id,
                t.transaction_date,
                r.name AS material,
                t.transaction_type,
                t.quantity,
                r.unit,
                t.unit_cost,
                t.batch_id,
                t.notes
            FROM material_transactions t
            JOIN raw_materials r
                ON t.material_id = r.material_id
            ORDER BY
                t.transaction_date DESC,
                t.transaction_id DESC
        """)

        if history.empty:

            st.info("No material transactions recorded.")

        else:

            col1, col2 = st.columns(2)

            with col1:

                material_filter = st.selectbox(
                    "Filter Material",
                    ["All"] + sorted(
                        history["material"].unique().tolist()
                    )
                )

            with col2:

                type_filter = st.selectbox(
                    "Filter Transaction Type",
                    [
                        "All",
                        "Purchase",
                        "Consumption",
                        "Opening Stock",
                        "Adjustment In",
                        "Adjustment Out"
                    ]
                )

            history["transaction_date"] = pd.to_datetime(
                history["transaction_date"]
            )

            col3, col4 = st.columns(2)

            with col3:

                from_date = st.date_input(
                    "From Date",
                    value=history[
                        "transaction_date"
                    ].min().date(),
                    key="material_history_from"
                )

            with col4:

                to_date = st.date_input(
                    "To Date",
                    value=date.today(),
                    key="material_history_to"
                )

            if from_date > to_date:

                st.error(
                    "From Date cannot be after To Date."
                )

            else:

                filtered = history[
                    (
                        history["transaction_date"]
                        >= pd.Timestamp(from_date)
                    )
                    &
                    (
                        history["transaction_date"]
                        <= pd.Timestamp(to_date)
                    )
                ].copy()

                if material_filter != "All":

                    filtered = filtered[
                        filtered["material"]
                        == material_filter
                    ]

                if type_filter != "All":

                    filtered = filtered[
                        filtered["transaction_type"]
                        == type_filter
                    ]

                filtered["transaction_date"] = (
                    filtered["transaction_date"]
                    .dt.strftime("%Y-%m-%d")
                )

                filtered["unit_cost_usd"] = (
                    filtered["unit_cost"] / 100
                )

                filtered["total_value_usd"] = (
                    filtered["quantity"]
                    * filtered["unit_cost_usd"]
                ).round(2)

                export_data = filtered.drop(
                    columns=["unit_cost"]
                )

                display = export_data.copy()

                display["unit_cost_usd"] = (
                    display["unit_cost_usd"].apply(
                        lambda x: f"${x:,.2f}"
                    )
                )

                display["total_value_usd"] = (
                    display["total_value_usd"].apply(
                        lambda x: f"${x:,.2f}"
                    )
                )

                display = display.rename(columns={
                    "transaction_id": "Transaction ID",
                    "transaction_date": "Date",
                    "material": "Material",
                    "transaction_type": "Type",
                    "quantity": "Quantity",
                    "unit": "Unit",
                    "batch_id": "Batch ID",
                    "notes": "Notes",
                    "unit_cost_usd": "Unit Cost",
                    "total_value_usd": "Transaction Value"
                })

                st.dataframe(
                    display,
                    width="stretch",
                    hide_index=True
                )

                st.caption(
                    f"Showing {len(filtered)} transactions"
                )

                st.download_button(
                    "Download Transaction History",
                    data=export_data.to_csv(
                        index=False
                    ).encode("utf-8-sig"),
                    file_name="material_transactions.csv",
                    mime="text/csv"
                )
