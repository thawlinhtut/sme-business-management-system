
import streamlit as st
import pandas as pd
import plotly.express as px

from datetime import date
from database import get_connection, init_db
from manufacturing import init_manufacturing_db

from modules.orders import render_orders
from modules.invoices import render_invoices
from modules.finance import render_finance
from modules.raw_materials import render_raw_materials
from modules.finished_products import render_finished_products
from modules.production import render_production
from modules.settings import render_settings

from backup_manager import create_daily_backup


# ==========================
# APPLICATION CONFIGURATION
# ==========================

st.set_page_config(
    page_title="SME Business Management System",
    page_icon="📊",
    layout="wide"
)


# ==========================
# DATABASE INITIALIZATION
# ==========================

init_db()
init_manufacturing_db()


# ==========================
# AUTOMATIC DATABASE BACKUP
# ==========================

try:

    daily_backup = create_daily_backup()

except Exception as error:

    st.sidebar.warning(
        f"Automatic backup failed: {error}"
    )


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


# ==========================
# SIDEBAR NAVIGATION
# ==========================

st.sidebar.title("SME Management")

st.sidebar.caption(
    "Business & Manufacturing System"
)

page = st.sidebar.radio(
    "Navigation",
    [
        "Dashboard",
        "Orders",
        "Invoices & Payments",
        "Finance",
        "Raw Materials",
        "Finished Products",
        "Manufacturing",
        "Settings"
    ]
)

st.sidebar.divider()

st.sidebar.caption("Version 0.8.0")

st.sidebar.caption("Development — Demo Data")


# ==========================
# DASHBOARD
# ==========================

if page == "Dashboard":

    st.title("Business Overview")

    st.caption(
        f"Management Dashboard | "
        f"{date.today():%d %B %Y}"
    )

    invoices = query("""
        SELECT * FROM invoice_summary
    """)

    expenses = query("""
        SELECT * FROM expenses
    """)

    orders = query("""
        SELECT * FROM orders
    """)

    materials = query("""
        SELECT * FROM raw_material_stock
    """)

    revenue = invoices["invoice_amount"].sum()

    collected = invoices["paid_amount"].sum()

    outstanding = invoices["outstanding_amount"].sum()

    total_expenses = expenses["amount"].sum()

    paid_expenses = expenses.loc[
        expenses["paid_date"].notna(),
        "amount"
    ].sum()

    net_cash_flow = collected - paid_expenses

    # ==========================
    # FINANCIAL OVERVIEW
    # ==========================

    st.subheader("Financial Overview")

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Invoiced Revenue",
        money(revenue)
    )

    col2.metric(
        "Collected Payments",
        money(collected)
    )

    col3.metric(
        "Outstanding Receivables",
        money(outstanding)
    )

    col4, col5, col6 = st.columns(3)

    col4.metric(
        "Recorded Expenses",
        money(total_expenses)
    )

    col5.metric(
        "Net Recorded Cash Flow",
        money(net_cash_flow)
    )

    col6.metric(
        "Active Orders",
        len(orders[
            ~orders["status"].isin(
                ["Delivered", "Cancelled"]
            )
        ])
    )

    st.divider()

    # ==========================
    # FINANCIAL AND OPERATIONAL CHARTS
    # ==========================

    left, right = st.columns(2)

    with left:

        st.subheader(
            "Cash Collection & Spending"
        )

        financial_data = pd.DataFrame({
            "Category": [
                "Collected Payments",
                "Paid Expenses"
            ],
            "Amount": [
                collected / 100,
                paid_expenses / 100
            ]
        })

        fig = px.bar(
            financial_data,
            x="Category",
            y="Amount",
            color="Category",
            text_auto=".2s",
            labels={
                "Amount": "Amount (USD)"
            }
        )

        fig.update_layout(
            showlegend=False
        )

        st.plotly_chart(
            fig,
            width="stretch"
        )

    with right:

        st.subheader("Order Status")

        status_data = (
            orders.groupby("status")
            .size()
            .reset_index(name="count")
        )

        fig = px.pie(
            status_data,
            names="status",
            values="count",
            hole=0.45
        )

        st.plotly_chart(
            fig,
            width="stretch"
        )

    # ==========================
    # EXPENSE BREAKDOWN
    # ==========================

    st.subheader("Expense Breakdown")

    expense_data = (
        expenses.groupby("category")["amount"]
        .sum()
        .reset_index()
    )

    expense_data["amount"] /= 100

    fig = px.bar(
        expense_data,
        x="amount",
        y="category",
        orientation="h",
        color="category",
        labels={
            "amount": "Amount (USD)",
            "category": "Expense Category"
        }
    )

    fig.update_layout(
        showlegend=False
    )

    st.plotly_chart(
        fig,
        width="stretch"
    )

    st.divider()

    # ==========================
    # UPCOMING DELIVERIES
    # ==========================

    st.subheader("Upcoming Deliveries")

    deliveries = query("""
        SELECT
            o.order_id,
            c.name AS customer,
            o.due_date,
            o.status

        FROM orders o

        JOIN customers c
            ON o.customer_id = c.customer_id

        WHERE o.status NOT IN (
            'Delivered',
            'Cancelled'
        )

        ORDER BY o.due_date
    """)

    if not deliveries.empty:

        deliveries["days_remaining"] = (
            pd.to_datetime(
                deliveries["due_date"]
            )
            - pd.Timestamp(date.today())
        ).dt.days

        st.dataframe(
            deliveries,
            width="stretch",
            hide_index=True
        )

    else:

        st.info("No pending deliveries.")

    # ==========================
    # RAW MATERIAL ALERTS
    # ==========================

    st.subheader("Raw Material Alerts")

    low_stock = materials[
        materials["available_stock"]
        <= materials["minimum_stock"]
    ]

    if low_stock.empty:

        st.success(
            "All raw materials are above minimum stock."
        )

    else:

        for _, material in low_stock.iterrows():

            st.warning(
                f"{material['name']}: "
                f"{material['available_stock']:,.2f} "
                f"{material['unit']} remaining."
            )

    st.caption(
        "Financial figures cover all recorded demo data. "
        "Net cash flow is not accounting profit."
    )


# ==========================
# ORDER MANAGEMENT
# ==========================

elif page == "Orders":

    render_orders()


# ==========================
# INVOICES AND PAYMENTS
# ==========================

elif page == "Invoices & Payments":

    render_invoices()


# ==========================
# FINANCIAL MANAGEMENT
# ==========================

elif page == "Finance":

    render_finance()


# ==========================
# RAW MATERIAL INVENTORY
# ==========================

elif page == "Raw Materials":

    render_raw_materials()


# ==========================
# FINISHED PRODUCT INVENTORY
# ==========================

elif page == "Finished Products":

    render_finished_products()


# ==========================
# MANUFACTURING & PRODUCTION
# ==========================

elif page == "Manufacturing":

    render_production()


# ==========================
# SYSTEM SETTINGS
# ==========================

elif page == "Settings":

    render_settings()
