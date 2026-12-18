
import streamlit as st
import pandas as pd
import plotly.express as px

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from database import get_connection


EXPENSE_CATEGORIES = [
    "Raw Materials",
    "Packaging",
    "Salaries",
    "Electricity",
    "Water",
    "Rent",
    "Transportation",
    "Maintenance",
    "Equipment",
    "Office Supplies",
    "Other"
]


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


def render_finance():

    st.title("Financial Management")
    st.caption(
        "Manage business expenses, cash flow "
        "and financial records"
    )

    if "finance_message" in st.session_state:
        st.success(
            st.session_state.pop("finance_message")
        )

    expenses = query("""
        SELECT *
        FROM expenses
        ORDER BY expense_date DESC, expense_id DESC
    """)

    payments = query("""
        SELECT *
        FROM payments
        ORDER BY payment_date DESC
    """)

    invoices = query("""
        SELECT *
        FROM invoice_summary
    """)

    revenue = invoices["invoice_amount"].sum()
    collected = payments["amount"].sum()
    total_expenses = expenses["amount"].sum()

    paid_expenses = expenses.loc[
        expenses["paid_date"].notna(),
        "amount"
    ].sum()

    unpaid_expenses = total_expenses - paid_expenses
    net_cash_flow = collected - paid_expenses

    # ==========================
    # FINANCIAL METRICS
    # ==========================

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
        "Recorded Expenses",
        money(total_expenses)
    )

    col4, col5, col6 = st.columns(3)

    col4.metric(
        "Paid Expenses",
        money(paid_expenses)
    )

    col5.metric(
        "Unpaid Expenses",
        money(unpaid_expenses)
    )

    col6.metric(
        "Net Recorded Cash Flow",
        money(net_cash_flow)
    )

    st.caption(
        "Figures cover all recorded data. "
        "Net cash flow is not accounting profit "
        "or the current bank balance."
    )

    st.divider()

    tab1, tab2, tab3, tab4 = st.tabs([
        "Financial Overview",
        "Record Expense",
        "Manage Expenses",
        "Financial History"
    ])

    # ==========================
    # FINANCIAL OVERVIEW
    # ==========================

    with tab1:

        st.subheader("Cash Flow Overview")

        cash_data = pd.DataFrame({
            "Category": [
                "Cash In",
                "Cash Out",
                "Net Cash Flow"
            ],
            "Amount": [
                collected / 100,
                paid_expenses / 100,
                net_cash_flow / 100
            ]
        })

        fig = px.bar(
            cash_data,
            x="Category",
            y="Amount",
            color="Category",
            text_auto=",.2f",
            color_discrete_sequence=[
                "#22C55E",
                "#EF4444",
                "#3B82F6"
            ],
            labels={"Amount": "Amount (USD)"}
        )

        fig.update_layout(showlegend=False)

        st.plotly_chart(
            fig,
            width="stretch"
        )

        st.divider()

        st.subheader("Expense Breakdown")

        if not expenses.empty:

            expense_data = (
                expenses.groupby("category")["amount"]
                .sum()
                .reset_index()
            )

            expense_data["amount"] /= 100

            left, right = st.columns(2)

            with left:

                fig = px.pie(
                    expense_data,
                    names="category",
                    values="amount",
                    hole=0.45
                )

                st.plotly_chart(
                    fig,
                    width="stretch"
                )

            with right:

                fig = px.bar(
                    expense_data.sort_values("amount"),
                    x="amount",
                    y="category",
                    orientation="h",
                    color="category",
                    labels={
                        "amount": "Amount (USD)",
                        "category": "Category"
                    }
                )

                fig.update_layout(showlegend=False)

                st.plotly_chart(
                    fig,
                    width="stretch"
                )

        else:
            st.info("No expenses recorded.")

        st.divider()

        st.subheader("Monthly Cash Flow")

        incoming = payments[
            ["payment_date", "amount"]
        ].copy()

        incoming.columns = ["Date", "Amount"]
        incoming["Type"] = "Cash In"

        outgoing = expenses.loc[
            expenses["paid_date"].notna(),
            ["paid_date", "amount"]
        ].copy()

        outgoing.columns = ["Date", "Amount"]
        outgoing["Type"] = "Cash Out"

        monthly = pd.concat(
            [incoming, outgoing],
            ignore_index=True
        )

        if not monthly.empty:

            monthly["Month"] = (
                pd.to_datetime(monthly["Date"])
                .dt.strftime("%Y-%m")
            )

            monthly = (
                monthly.groupby(
                    ["Month", "Type"]
                )["Amount"]
                .sum()
                .reset_index()
            )

            monthly["Amount"] /= 100

            fig = px.bar(
                monthly,
                x="Month",
                y="Amount",
                color="Type",
                barmode="group",
                color_discrete_map={
                    "Cash In": "#22C55E",
                    "Cash Out": "#EF4444"
                },
                labels={
                    "Amount": "Amount (USD)"
                }
            )

            st.plotly_chart(
                fig,
                width="stretch"
            )

        else:
            st.info("No cash transactions recorded.")

    # ==========================
    # RECORD EXPENSE
    # ==========================

    with tab2:

        st.subheader("Record New Expense")

        st.caption(
            "Record an expense whether it has "
            "already been paid or not."
        )

        with st.form(
            "record_expense_form",
            clear_on_submit=True
        ):

            expense_date = st.date_input(
                "Expense Date",
                value=date.today(),
                max_value=date.today()
            )

            category = st.selectbox(
                "Expense Category",
                EXPENSE_CATEGORIES
            )

            description = st.text_area(
                "Description",
                placeholder="Enter expense details"
            )

            amount = st.number_input(
                "Expense Amount (USD)",
                min_value=0.0,
                step=1.0,
                format="%.2f"
            )

            already_paid = st.checkbox(
                "This expense has already been paid"
            )

            paid_date = st.date_input(
                "Payment Date (if already paid)",
                value=date.today(),
                max_value=date.today()
            )

            submitted = st.form_submit_button(
                "Record Expense",
                type="primary"
            )

            if submitted:

                amount_cents = to_cents(amount)

                if amount_cents <= 0:

                    st.error(
                        "Expense amount must be "
                        "greater than zero."
                    )

                elif (
                    already_paid
                    and paid_date < expense_date
                ):

                    st.error(
                        "Payment date cannot be "
                        "before the expense date."
                    )

                else:

                    conn = get_connection()

                    try:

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
                            expense_date.isoformat(),
                            category,
                            description.strip(),
                            amount_cents,
                            paid_date.isoformat()
                            if already_paid else None
                        ))

                        conn.commit()

                        st.session_state[
                            "finance_message"
                        ] = (
                            "Expense recorded successfully."
                        )

                        st.rerun()

                    except Exception as error:

                        conn.rollback()
                        st.error(str(error))

                    finally:

                        conn.close()

    # ==========================
    # MANAGE EXPENSES
    # ==========================

    with tab3:

        st.subheader("Outstanding Expenses")

        unpaid = expenses[
            expenses["paid_date"].isna()
        ].copy()

        st.metric(
            "Total Unpaid Expenses",
            money(unpaid["amount"].sum())
        )

        if unpaid.empty:

            st.success(
                "There are no outstanding expenses."
            )

        else:

            display = unpaid[[
                "expense_id",
                "expense_date",
                "category",
                "description",
                "amount"
            ]].copy()

            display["amount"] = (
                display["amount"].apply(money)
            )

            display.columns = [
                "Expense ID",
                "Expense Date",
                "Category",
                "Description",
                "Amount"
            ]

            st.dataframe(
                display,
                width="stretch",
                hide_index=True
            )

            st.divider()

            st.subheader("Record Expense Payment")

            options = {
                int(row["expense_id"]): (
                    f"EXP-{int(row['expense_id']):03d}"
                    f" | {row['category']}"
                    f" | {money(row['amount'])}"
                )
                for _, row in unpaid.iterrows()
            }

            selected_id = st.selectbox(
                "Select Unpaid Expense",
                options=list(options.keys()),
                format_func=lambda x: options[x]
            )

            selected = unpaid.loc[
                unpaid["expense_id"] == selected_id
            ].iloc[0]

            st.write(
                f"Category: {selected['category']}"
            )

            st.write(
                f"Description: "
                f"{selected['description'] or '-'}"
            )

            st.metric(
                "Payment Amount",
                money(selected["amount"])
            )

            with st.form(
                f"pay_expense_{selected_id}"
            ):

                payment_date = st.date_input(
                    "Actual Payment Date",
                    value=date.today(),
                    max_value=date.today()
                )

                confirmed = st.checkbox(
                    "I confirm this expense "
                    "has been paid in full."
                )

                submitted = st.form_submit_button(
                    "Record Payment",
                    type="primary"
                )

                if submitted:

                    if not confirmed:

                        st.error(
                            "Please confirm the payment."
                        )

                    elif payment_date < date.fromisoformat(
                        selected["expense_date"]
                    ):

                        st.error(
                            "Payment date cannot be "
                            "before the expense date."
                        )

                    else:

                        conn = get_connection()

                        try:

                            result = conn.execute("""
                                UPDATE expenses
                                SET paid_date = ?
                                WHERE expense_id = ?
                                AND paid_date IS NULL
                            """, (
                                payment_date.isoformat(),
                                selected_id
                            ))

                            if result.rowcount != 1:

                                raise ValueError(
                                    "Expense is already paid "
                                    "or no longer exists."
                                )

                            conn.commit()

                            st.session_state[
                                "finance_message"
                            ] = (
                                "Expense payment recorded "
                                "successfully."
                            )

                            st.rerun()

                        except Exception as error:

                            conn.rollback()
                            st.error(str(error))

                        finally:

                            conn.close()

    # ==========================
    # FINANCIAL HISTORY
    # ==========================

    with tab4:

        st.subheader("Expense History")

        history = expenses.copy()

        history["status"] = history[
            "paid_date"
        ].apply(
            lambda x: "Paid"
            if pd.notna(x) else "Unpaid"
        )

        col1, col2 = st.columns(2)

        with col1:

            category_filter = st.selectbox(
                "Filter Category",
                ["All"] + sorted(
                    history["category"]
                    .dropna()
                    .unique()
                    .tolist()
                )
            )

        with col2:

            status_filter = st.selectbox(
                "Filter Payment Status",
                ["All", "Paid", "Unpaid"]
            )

        earliest = (
            date.fromisoformat(
                expenses["expense_date"].min()
            )
            if not expenses.empty
            else date.today()
        )

        col3, col4 = st.columns(2)

        with col3:

            start_date = st.date_input(
                "From Date",
                value=earliest
            )

        with col4:

            end_date = st.date_input(
                "To Date",
                value=date.today()
            )

        if start_date > end_date:

            st.error("Invalid date range.")

        else:

            history = history[
                (history["expense_date"]
                 >= start_date.isoformat())
                &
                (history["expense_date"]
                 <= end_date.isoformat())
            ]

            if category_filter != "All":

                history = history[
                    history["category"]
                    == category_filter
                ]

            if status_filter != "All":

                history = history[
                    history["status"]
                    == status_filter
                ]

            st.metric(
                "Total Filtered Expenses",
                money(history["amount"].sum())
            )

            display = history[[
                "expense_id",
                "expense_date",
                "category",
                "description",
                "amount",
                "paid_date",
                "status"
            ]].copy()

            display["amount"] = (
                display["amount"].apply(money)
            )

            display.columns = [
                "Expense ID",
                "Expense Date",
                "Category",
                "Description",
                "Amount",
                "Paid Date",
                "Status"
            ]

            st.dataframe(
                display,
                width="stretch",
                hide_index=True
            )

            st.caption(
                f"Showing {len(history)} expenses"
            )

            export = history.copy()
            export["amount"] /= 100

            export = export.rename(
                columns={"amount": "amount_usd"}
            )

            st.download_button(
                "Download Expense History",
                data=export.to_csv(index=False),
                file_name="expense_history.csv",
                mime="text/csv"
            )

        st.divider()

        st.subheader("Cash Transaction History")

        incoming = query("""
            SELECT
                p.payment_date AS transaction_date,
                'Cash In' AS transaction_type,
                i.invoice_number AS description,
                p.amount AS amount
            FROM payments p
            JOIN invoices i
                ON p.invoice_id = i.invoice_id
        """)

        outgoing = query("""
            SELECT
                paid_date AS transaction_date,
                'Cash Out' AS transaction_type,
                category AS description,
                amount
            FROM expenses
            WHERE paid_date IS NOT NULL
        """)

        transactions = pd.concat(
            [incoming, outgoing],
            ignore_index=True
        )

        transactions = transactions.sort_values(
            "transaction_date",
            ascending=False
        )

        cash_filter = st.selectbox(
            "Transaction Type",
            ["All", "Cash In", "Cash Out"]
        )

        if cash_filter != "All":

            transactions = transactions[
                transactions["transaction_type"]
                == cash_filter
            ]

        display = transactions.copy()

        display["amount"] = (
            display["amount"].apply(money)
        )

        display.columns = [
            "Transaction Date",
            "Type",
            "Description",
            "Amount"
        ]

        st.dataframe(
            display,
            width="stretch",
            hide_index=True
        )

        export = transactions.copy()
        export["amount"] /= 100

        export = export.rename(
            columns={"amount": "amount_usd"}
        )

        st.download_button(
            "Download Cash Transactions",
            data=export.to_csv(index=False),
            file_name="cash_transactions.csv",
            mime="text/csv"
        )
