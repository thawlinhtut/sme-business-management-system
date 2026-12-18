
import sqlite3
from datetime import date

import pandas as pd
import streamlit as st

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


def create_invoice(order_id, issue_date):
    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        order = conn.execute("""
            SELECT status, delivery_date
            FROM orders
            WHERE order_id = ?
        """, (order_id,)).fetchone()

        if order is None:
            raise ValueError("Order does not exist.")

        if order["status"] != "Delivered":
            raise ValueError(
                "Only delivered orders can be invoiced."
            )

        if (
            order["delivery_date"]
            and str(issue_date) < order["delivery_date"]
        ):
            raise ValueError(
                "Invoice date cannot precede delivery."
            )

        existing = conn.execute("""
            SELECT invoice_id
            FROM invoices
            WHERE order_id = ?
        """, (order_id,)).fetchone()

        if existing:
            raise ValueError(
                "An invoice already exists for this order."
            )

        amount = conn.execute("""
            SELECT COALESCE(
                SUM(quantity * unit_price), 0
            )
            FROM order_items
            WHERE order_id = ?
        """, (order_id,)).fetchone()[0]

        if amount <= 0:
            raise ValueError(
                "Invoice amount must be greater than zero."
            )

        invoice_number = f"INV-{order_id:03d}"

        conn.execute("""
            INSERT INTO invoices (
                invoice_number,
                order_id,
                issue_date,
                amount
            )
            VALUES (?, ?, ?, ?)
        """, (
            invoice_number,
            order_id,
            str(issue_date),
            amount
        ))

        conn.commit()

        return invoice_number

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def collect_payment(
    invoice_id,
    payment_date,
    payment_method,
    reference
):
    conn = get_connection()

    try:
        conn.execute("BEGIN IMMEDIATE")

        invoice = conn.execute("""
            SELECT invoice_number, amount, issue_date
            FROM invoices
            WHERE invoice_id = ?
        """, (invoice_id,)).fetchone()

        if invoice is None:
            raise ValueError("Invoice does not exist.")

        existing = conn.execute("""
            SELECT payment_id
            FROM payments
            WHERE invoice_id = ?
        """, (invoice_id,)).fetchone()

        if existing:
            raise ValueError(
                "This invoice has already been paid."
            )

        if str(payment_date) < invoice["issue_date"]:
            raise ValueError(
                "Payment date cannot precede invoice date."
            )

        if payment_date > date.today():
            raise ValueError(
                "Payment date cannot be in the future."
            )

        conn.execute("""
            INSERT INTO payments (
                invoice_id,
                payment_date,
                amount,
                payment_method,
                reference
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            invoice_id,
            str(payment_date),
            invoice["amount"],
            payment_method,
            reference.strip()
        ))

        conn.commit()

        return invoice["invoice_number"]

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================
# MAIN INVOICE PAGE
# ==========================

def render_invoices():

    st.title("Invoices & Payments")

    st.caption(
        "Manage customer invoices and payment collections"
    )

    if "invoice_message" in st.session_state:
        st.success(
            st.session_state.pop("invoice_message")
        )

    invoices = query("""
        SELECT *
        FROM invoice_summary
        ORDER BY issue_date DESC, invoice_id DESC
    """)

    total_invoiced = invoices["invoice_amount"].sum()
    collected = invoices["paid_amount"].sum()
    outstanding = invoices["outstanding_amount"].sum()

    collection_rate = (
        collected / total_invoiced * 100
        if total_invoiced > 0 else 0
    )

    # ==========================
    # FINANCIAL METRICS
    # ==========================

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Total Invoiced",
        money(total_invoiced)
    )

    col2.metric(
        "Collected Payments",
        money(collected)
    )

    col3.metric(
        "Outstanding Receivables",
        money(outstanding)
    )

    col4.metric(
        "Collection Rate",
        f"{collection_rate:.1f}%"
    )

    st.divider()

    tab1, tab2, tab3, tab4 = st.tabs([
        "Invoice Overview",
        "Create Invoice",
        "Collect Payment",
        "Payment History"
    ])

    # ==========================
    # TAB 1: INVOICE OVERVIEW
    # ==========================

    with tab1:

        st.subheader("All Invoices")

        left, right = st.columns(2)

        customer_filter = left.selectbox(
            "Customer",
            ["All"] + sorted(
                invoices["customer_name"]
                .unique()
                .tolist()
            ),
            key="invoice_customer_filter"
        )

        status_filter = right.selectbox(
            "Payment Status",
            ["All", "Paid", "Unpaid"]
        )

        filtered = invoices.copy()

        if customer_filter != "All":
            filtered = filtered[
                filtered["customer_name"]
                == customer_filter
            ]

        if status_filter != "All":
            filtered = filtered[
                filtered["payment_status"]
                == status_filter
            ]

        display = filtered[[
            "invoice_number",
            "order_id",
            "customer_name",
            "issue_date",
            "invoice_amount",
            "paid_amount",
            "outstanding_amount",
            "payment_status"
        ]].copy()

        for column in [
            "invoice_amount",
            "paid_amount",
            "outstanding_amount"
        ]:
            display[column] = display[column].map(money)

        display.columns = [
            "Invoice Number",
            "Order ID",
            "Customer",
            "Issue Date",
            "Invoice Amount",
            "Collected",
            "Outstanding",
            "Status"
        ]

        st.dataframe(
            display,
            hide_index=True,
            width="stretch"
        )

        st.caption(
            f"Showing {len(filtered)} invoices"
        )

        st.divider()

        # Customer receivables

        st.subheader("Outstanding by Customer")

        receivables = query("""
            SELECT
                c.name AS customer,
                c.payment_day,
                COUNT(i.invoice_id) AS unpaid_invoices,
                SUM(i.amount) AS outstanding
            FROM invoices i
            JOIN orders o
                ON i.order_id = o.order_id
            JOIN customers c
                ON o.customer_id = c.customer_id
            LEFT JOIN payments p
                ON i.invoice_id = p.invoice_id
            WHERE p.payment_id IS NULL
            GROUP BY c.customer_id
            ORDER BY outstanding DESC
        """)

        if receivables.empty:
            st.success("No outstanding invoices.")

        else:

            receivables["outstanding"] = (
                receivables["outstanding"].map(money)
            )

            receivables.columns = [
                "Customer",
                "Payment Day",
                "Unpaid Invoices",
                "Outstanding Balance"
            ]

            st.dataframe(
                receivables,
                hide_index=True,
                width="stretch"
            )

    # ==========================
    # TAB 2: CREATE INVOICE
    # ==========================

    with tab2:

        st.subheader("Create New Invoice")

        eligible_orders = query("""
            SELECT
                o.order_id,
                c.name AS customer,
                o.delivery_date,
                SUM(
                    oi.quantity * oi.unit_price
                ) AS order_value
            FROM orders o
            JOIN customers c
                ON o.customer_id = c.customer_id
            JOIN order_items oi
                ON o.order_id = oi.order_id
            LEFT JOIN invoices i
                ON o.order_id = i.order_id
            WHERE o.status = 'Delivered'
                AND i.invoice_id IS NULL
            GROUP BY o.order_id
            ORDER BY o.delivery_date
        """)

        if eligible_orders.empty:

            st.info(
                "There are no delivered orders "
                "waiting for an invoice."
            )

        else:

            options = {
                int(row["order_id"]): (
                    f"ORD-{row['order_id']:03d} | "
                    f"{row['customer']} | "
                    f"{money(row['order_value'])}"
                )
                for _, row in eligible_orders.iterrows()
            }

            order_id = st.selectbox(
                "Select Delivered Order",
                list(options.keys()),
                format_func=lambda x: options[x]
            )

            selected = eligible_orders[
                eligible_orders["order_id"] == order_id
            ].iloc[0]

            st.metric(
                "Invoice Amount",
                money(selected["order_value"])
            )

            st.write(
                "Customer:", selected["customer"]
            )

            st.write(
                "Delivery Date:",
                selected["delivery_date"]
            )

            items = query("""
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
            """, (order_id,))

            items["unit_price"] = (
                items["unit_price"].map(money)
            )

            items["subtotal"] = (
                items["subtotal"].map(money)
            )

            st.dataframe(
                items,
                hide_index=True,
                width="stretch"
            )

            issue_date = st.date_input(
                "Invoice Issue Date",
                value=date.today(),
                max_value=date.today()
            )

            if st.button(
                "Create Invoice",
                type="primary"
            ):

                try:

                    number = create_invoice(
                        order_id,
                        issue_date
                    )

                    st.session_state["invoice_message"] = (
                        f"Invoice {number} created successfully."
                    )

                    st.rerun()

                except (ValueError, sqlite3.Error) as error:
                    st.error(str(error))

    # ==========================
    # TAB 3: COLLECT PAYMENT
    # ==========================

    with tab3:

        st.subheader("Collect Invoice Payment")

        st.caption(
            "Select an individual unpaid invoice "
            "to record its full payment."
        )

        unpaid = query("""
            SELECT
                s.*,
                c.payment_day
            FROM invoice_summary s
            JOIN orders o
                ON s.order_id = o.order_id
            JOIN customers c
                ON o.customer_id = c.customer_id
            WHERE s.payment_status = 'Unpaid'
            ORDER BY s.issue_date
        """)

        if unpaid.empty:

            st.success(
                "All invoices have been paid."
            )

        else:

            customer = st.selectbox(
                "Select Customer",
                sorted(
                    unpaid["customer_name"]
                    .unique()
                    .tolist()
                ),
                key="collection_customer"
            )

            customer_invoices = unpaid[
                unpaid["customer_name"] == customer
            ]

            st.metric(
                "Customer Outstanding Balance",
                money(
                    customer_invoices[
                        "outstanding_amount"
                    ].sum()
                )
            )

            payment_day = (
                customer_invoices.iloc[0]["payment_day"]
            )

            st.write(
                "Scheduled Payment Day:",
                payment_day
                if pd.notna(payment_day)
                else "Not specified"
            )

            options = {
                int(row["invoice_id"]): (
                    f"{row['invoice_number']} | "
                    f"{money(row['invoice_amount'])}"
                )
                for _, row
                in customer_invoices.iterrows()
            }

            invoice_id = st.selectbox(
                "Select Invoice to Collect",
                list(options.keys()),
                format_func=lambda x: options[x]
            )

            selected = customer_invoices[
                customer_invoices["invoice_id"]
                == invoice_id
            ].iloc[0]

            st.divider()

            st.write(
                "Invoice:", selected["invoice_number"]
            )

            st.write(
                "Issue Date:", selected["issue_date"]
            )

            st.metric(
                "Collection Amount",
                money(selected["outstanding_amount"])
            )

            st.caption(
                "The full invoice amount will be collected. "
                "Partial invoice payments are not supported."
            )

            with st.form(
                f"payment_form_{invoice_id}"
            ):

                payment_date = st.date_input(
                    "Payment Collection Date",
                    value=date.today(),
                    max_value=date.today()
                )

                payment_method = st.selectbox(
                    "Payment Method",
                    [
                        "Cash",
                        "Bank Transfer",
                        "Cheque",
                        "Other"
                    ]
                )

                reference = st.text_input(
                    "Transaction Reference / Notes"
                )

                confirmed = st.checkbox(
                    "Confirm that this payment "
                    "has been received."
                )

                submitted = st.form_submit_button(
                    "Record Payment",
                    type="primary"
                )

                if submitted:

                    if not confirmed:

                        st.warning(
                            "Please confirm payment receipt."
                        )

                    else:

                        try:

                            number = collect_payment(
                                invoice_id,
                                payment_date,
                                payment_method,
                                reference
                            )

                            st.session_state[
                                "invoice_message"
                            ] = (
                                f"Payment for {number} "
                                "recorded successfully."
                            )

                            st.rerun()

                        except (
                            ValueError,
                            sqlite3.Error
                        ) as error:

                            st.error(str(error))

    # ==========================
    # TAB 4: PAYMENT HISTORY
    # ==========================

    with tab4:

        st.subheader("Payment Collection History")

        history = query("""
            SELECT
                p.payment_id,
                i.invoice_number,
                c.name AS customer,
                p.payment_date,
                p.amount,
                p.payment_method,
                p.reference
            FROM payments p
            JOIN invoices i
                ON p.invoice_id = i.invoice_id
            JOIN orders o
                ON i.order_id = o.order_id
            JOIN customers c
                ON o.customer_id = c.customer_id
            ORDER BY
                p.payment_date DESC,
                p.payment_id DESC
        """)

        if history.empty:

            st.info("No payments recorded yet.")

        else:

            left, right = st.columns(2)

            history_customer = left.selectbox(
                "Filter Customer",
                ["All"] + sorted(
                    history["customer"]
                    .unique()
                    .tolist()
                ),
                key="history_customer"
            )

            methods = sorted(
                history["payment_method"]
                .dropna()
                .unique()
                .tolist()
            )

            history_method = right.selectbox(
                "Filter Payment Method",
                ["All"] + methods
            )

            filtered_history = history.copy()

            if history_customer != "All":

                filtered_history = filtered_history[
                    filtered_history["customer"]
                    == history_customer
                ]

            if history_method != "All":

                filtered_history = filtered_history[
                    filtered_history["payment_method"]
                    == history_method
                ]

            st.metric(
                "Total Filtered Collections",
                money(
                    filtered_history["amount"].sum()
                )
            )

            display_history = filtered_history.copy()

            display_history["amount"] = (
                display_history["amount"].map(money)
            )

            display_history.columns = [
                "Payment ID",
                "Invoice Number",
                "Customer",
                "Collection Date",
                "Amount",
                "Payment Method",
                "Reference"
            ]

            st.dataframe(
                display_history,
                hide_index=True,
                width="stretch"
            )

            st.download_button(
                "Download Payment History",
                data=display_history.to_csv(
                    index=False
                ).encode("utf-8"),
                file_name="payment_history.csv",
                mime="text/csv"
            )
