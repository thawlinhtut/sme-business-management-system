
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


def round_cents(amount):

    return int(
        Decimal(str(amount)).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP
        )
    )


def calculate_material_cost(quantity, unit_cost):

    return round_cents(
        Decimal(str(quantity))
        * Decimal(str(unit_cost))
    )


def show_success(message):

    st.session_state["production_message"] = message
    st.rerun()


# ==========================
# BILL OF MATERIALS
# ==========================

def get_bom(product_id):

    return query("""
        SELECT
            b.bom_id,
            b.product_id,
            b.material_id,
            r.name AS material,
            r.unit,
            b.quantity_required,
            r.unit_cost,
            s.available_stock

        FROM bill_of_materials b

        JOIN raw_materials r
            ON b.material_id = r.material_id

        JOIN raw_material_stock s
            ON b.material_id = s.material_id

        WHERE b.product_id = ?

        ORDER BY r.name
    """, (product_id,))


def calculate_requirements(bom, quantity):

    requirements = bom.copy()

    requirements["required_quantity"] = (
        requirements["quantity_required"]
        * quantity
    )

    requirements["remaining_stock"] = (
        requirements["available_stock"]
        - requirements["required_quantity"]
    )

    requirements["shortage"] = (
        -requirements["remaining_stock"]
    ).clip(lower=0)

    requirements["material_cost"] = [
        calculate_material_cost(
            Decimal(str(row["quantity_required"]))
            * quantity,
            row["unit_cost"]
        )
        for _, row in requirements.iterrows()
    ]

    requirements["status"] = (
        requirements["shortage"].apply(
            lambda x:
            "Insufficient"
            if x > 0.000001
            else "Available"
        )
    )

    return requirements


# ==========================
# RECORD PRODUCTION
# ==========================

def record_production(
    product_id,
    quantity,
    production_date,
    notes
):

    conn = get_connection()

    try:

        conn.execute("BEGIN IMMEDIATE")

        if quantity <= 0:

            raise ValueError(
                "Production quantity must be positive."
            )

        bom = conn.execute("""
            SELECT
                b.material_id,
                b.quantity_required,
                r.name,
                r.unit,
                r.unit_cost,
                s.available_stock

            FROM bill_of_materials b

            JOIN raw_materials r
                ON b.material_id = r.material_id

            JOIN raw_material_stock s
                ON b.material_id = s.material_id

            WHERE b.product_id = ?
        """, (product_id,)).fetchall()

        if not bom:

            raise ValueError(
                "This product has no Bill of Materials."
            )

        material_requirements = []
        total_material_cost = 0

        # Validate all materials before writing

        for material in bom:

            required_decimal = (
                Decimal(
                    str(material["quantity_required"])
                )
                * quantity
            )

            required = float(required_decimal)

            available = float(
                material["available_stock"]
            )

            if required > available + 0.000001:

                raise ValueError(
                    f"Insufficient {material['name']}. "
                    f"Required: {required:,.4f} "
                    f"{material['unit']}. "
                    f"Available: {available:,.4f} "
                    f"{material['unit']}."
                )

            material_cost = calculate_material_cost(
                required_decimal,
                material["unit_cost"]
            )

            total_material_cost += material_cost

            material_requirements.append({
                "material_id": material["material_id"],
                "quantity": required,
                "unit_cost": material["unit_cost"]
            })

        # Create production batch

        cursor = conn.execute("""
            INSERT INTO production_batches (
                product_id,
                quantity,
                production_date,
                material_cost,
                notes
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            product_id,
            quantity,
            production_date.isoformat(),
            total_material_cost,
            notes.strip()
        ))

        batch_id = cursor.lastrowid

        # Deduct raw materials

        for material in material_requirements:

            conn.execute("""
                INSERT INTO material_transactions (
                    material_id,
                    transaction_date,
                    transaction_type,
                    quantity,
                    unit_cost,
                    batch_id,
                    notes
                )
                VALUES (
                    ?, ?, 'Consumption', ?, ?, ?, ?
                )
            """, (
                material["material_id"],
                production_date.isoformat(),
                material["quantity"],
                material["unit_cost"],
                batch_id,
                f"Production batch BATCH-{batch_id}"
            ))

        # Ensure finished inventory exists

        conn.execute("""
            INSERT OR IGNORE INTO inventory (
                product_id,
                stock_quantity
            )
            VALUES (?, 0)
        """, (product_id,))

        # Increase finished product inventory

        conn.execute("""
            UPDATE inventory

            SET stock_quantity = stock_quantity + ?,
                last_updated = CURRENT_TIMESTAMP

            WHERE product_id = ?
        """, (
            quantity,
            product_id
        ))

        # Commit everything together

        conn.commit()

        return batch_id, total_material_cost

    except Exception:

        conn.rollback()
        raise

    finally:

        conn.close()


# ==========================
# MAIN MODULE
# ==========================

def render_production():

    st.title("Manufacturing & Production")

    st.caption(
        "Manage material requirements, "
        "production planning and manufacturing batches"
    )

    if "production_message" in st.session_state:

        st.success(
            st.session_state.pop(
                "production_message"
            )
        )

    products = query("""
        SELECT
            p.product_id,
            p.name,
            p.unit_price,
            p.unit_cost,
            COALESCE(i.stock_quantity, 0)
                AS stock_quantity

        FROM products p

        LEFT JOIN inventory i
            ON p.product_id = i.product_id

        ORDER BY p.name
    """)

    materials = query("""
        SELECT *
        FROM raw_material_stock
        ORDER BY name
    """)

    batches = query("""
        SELECT
            b.batch_id,
            b.product_id,
            p.name AS product,
            b.quantity,
            b.production_date,
            b.material_cost,
            b.notes

        FROM production_batches b

        JOIN products p
            ON b.product_id = p.product_id

        ORDER BY
            b.production_date DESC,
            b.batch_id DESC
    """)

    bom_count = query("""
        SELECT COUNT(DISTINCT product_id)
            AS total
        FROM bill_of_materials
    """).iloc[0]["total"]

    # ==========================
    # SUMMARY METRICS
    # ==========================

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Production Batches",
        len(batches)
    )

    col2.metric(
        "Total Units Produced",
        f"{batches['quantity'].sum():,}"
    )

    col3.metric(
        "Recorded Material Cost",
        money(batches["material_cost"].sum())
    )

    col4.metric(
        "Products with BOM",
        f"{bom_count}/{len(products)}"
    )

    st.caption(
        "Production cost includes raw materials only. "
        "Labour, electricity and other overheads "
        "are not allocated to production batches."
    )

    st.divider()

    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "Production Overview",
        "Bill of Materials",
        "Production Planner",
        "Record Production",
        "Production History"
    ])

    product_options = {
        int(row["product_id"]): row["name"]
        for _, row in products.iterrows()
    }

    material_options = {
        int(row["material_id"]):
            f"{row['name']} ({row['unit']})"
        for _, row in materials.iterrows()
    }

    # ==========================
    # TAB 1: PRODUCTION OVERVIEW
    # ==========================

    with tab1:

        st.subheader("Production Overview")

        if batches.empty:

            st.info(
                "No production batches recorded."
            )

        else:

            left, right = st.columns(2)

            with left:

                st.subheader("Units Produced by Product")

                production_summary = (
                    batches.groupby("product")["quantity"]
                    .sum()
                    .reset_index()
                )

                fig = px.bar(
                    production_summary,
                    x="product",
                    y="quantity",
                    color="product",
                    text_auto=True,
                    labels={
                        "product": "Product",
                        "quantity": "Units Produced"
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

                st.subheader("Material Cost by Product")

                cost_summary = (
                    batches.groupby("product")[
                        "material_cost"
                    ]
                    .sum()
                    .reset_index()
                )

                cost_summary["material_cost"] /= 100

                fig = px.bar(
                    cost_summary,
                    x="product",
                    y="material_cost",
                    color="product",
                    text_auto=",.2f",
                    labels={
                        "product": "Product",
                        "material_cost": "Material Cost (USD)"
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

            st.subheader("Production Timeline")

            timeline = (
                batches.groupby("production_date")[
                    "quantity"
                ]
                .sum()
                .reset_index()
                .sort_values("production_date")
            )

            fig = px.line(
                timeline,
                x="production_date",
                y="quantity",
                markers=True,
                labels={
                    "production_date": "Date",
                    "quantity": "Units Produced"
                }
            )

            st.plotly_chart(
                fig,
                width="stretch"
            )

        st.divider()

        st.subheader("Production Requirements")

        demand = query("""
            SELECT
                p.product_id,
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

        demand["production_required"] = (
            demand["pending_demand"]
            - demand["available_stock"]
        ).clip(lower=0)

        st.dataframe(
            demand[[
                "product",
                "available_stock",
                "pending_demand",
                "production_required"
            ]].rename(columns={
                "product": "Product",
                "available_stock": "Available Stock",
                "pending_demand": "Pending Demand",
                "production_required":
                    "Additional Production Required"
            }),
            width="stretch",
            hide_index=True
        )

        for _, row in demand.iterrows():

            if row["production_required"] > 0:

                st.warning(
                    f"{row['product']} requires "
                    f"{int(row['production_required']):,} "
                    "additional units."
                )

        st.caption(
            "Production requirements are based on "
            "outstanding orders and current stock. "
            "This does not reserve inventory."
        )

    # ==========================
    # TAB 2: BILL OF MATERIALS
    # ==========================

    with tab2:

        st.subheader("Bill of Materials (BOM)")

        st.info(
            "A Bill of Materials defines how much "
            "of each raw material is needed to "
            "manufacture one finished product."
        )

        if not product_options:

            st.warning("Register a product first.")

        elif not material_options:

            st.warning("Register raw materials first.")

        else:

            product_id = st.selectbox(
                "Select Product",
                options=list(product_options),
                format_func=lambda x: product_options[x],
                key="bom_product"
            )

            bom = get_bom(product_id)

            st.subheader("Current Material Requirements")

            if bom.empty:

                st.warning(
                    "No materials assigned to this product."
                )

            else:

                display = bom.copy()

                display["cost_per_product"] = (
                    display["quantity_required"]
                    * display["unit_cost"] / 100
                )

                estimated_cost = (
                    display["cost_per_product"].sum()
                )

                st.metric(
                    "Estimated Material Cost per Product",
                    f"${estimated_cost:,.4f}"
                )

                display["unit_cost"] = (
                    display["unit_cost"].apply(money)
                )

                display["cost_per_product"] = (
                    display["cost_per_product"].apply(
                        lambda x: f"${x:,.4f}"
                    )
                )

                st.dataframe(
                    display[[
                        "material",
                        "unit",
                        "quantity_required",
                        "unit_cost",
                        "cost_per_product",
                        "available_stock"
                    ]].rename(columns={
                        "material": "Material",
                        "unit": "Unit",
                        "quantity_required":
                            "Quantity per Product",
                        "unit_cost": "Material Unit Cost",
                        "cost_per_product":
                            "Cost per Product",
                        "available_stock":
                            "Available Stock"
                    }),
                    width="stretch",
                    hide_index=True
                )

            st.divider()

            st.subheader("Add or Update Material")

            material_id = st.selectbox(
                "Select Raw Material",
                options=list(material_options),
                format_func=lambda x: material_options[x],
                key="bom_material"
            )

            existing = bom[
                bom["material_id"] == material_id
            ]

            default_quantity = (
                float(
                    existing.iloc[0]["quantity_required"]
                )
                if not existing.empty
                else 1.0
            )

            selected_material = materials[
                materials["material_id"] == material_id
            ].iloc[0]

            with st.form(
                f"bom_form_{product_id}_{material_id}"
            ):

                quantity_required = st.number_input(
                    "Quantity Required per Product "
                    f"({selected_material['unit']})",
                    min_value=0.000001,
                    value=default_quantity,
                    step=0.001,
                    format="%.6f"
                )

                submitted = st.form_submit_button(
                    "Save Material Requirement",
                    type="primary"
                )

            if submitted:

                conn = get_connection()

                try:

                    conn.execute("BEGIN IMMEDIATE")

                    conn.execute("""
                        INSERT INTO bill_of_materials (
                            product_id,
                            material_id,
                            quantity_required
                        )
                        VALUES (?, ?, ?)

                        ON CONFLICT(
                            product_id,
                            material_id
                        )

                        DO UPDATE SET
                            quantity_required =
                                excluded.quantity_required
                    """, (
                        product_id,
                        material_id,
                        quantity_required
                    ))

                    conn.commit()

                    show_success(
                        "Material requirement saved."
                    )

                except Exception as error:

                    conn.rollback()
                    st.error(str(error))

                finally:

                    conn.close()

            st.divider()

            st.subheader("Remove Material from BOM")

            if not bom.empty:

                bom_options = {
                    int(row["bom_id"]): row["material"]
                    for _, row in bom.iterrows()
                }

                with st.form(
                    f"remove_bom_{product_id}"
                ):

                    bom_id = st.selectbox(
                        "Select Material to Remove",
                        options=list(bom_options),
                        format_func=lambda x: bom_options[x]
                    )

                    confirmed = st.checkbox(
                        "I confirm removal of this "
                        "material requirement."
                    )

                    remove = st.form_submit_button(
                        "Remove Material"
                    )

                if remove:

                    if not confirmed:

                        st.error(
                            "Please confirm removal."
                        )

                    else:

                        conn = get_connection()

                        try:

                            conn.execute(
                                "BEGIN IMMEDIATE"
                            )

                            conn.execute("""
                                DELETE FROM bill_of_materials

                                WHERE bom_id = ?
                                AND product_id = ?
                            """, (
                                bom_id,
                                product_id
                            ))

                            conn.commit()

                            show_success(
                                "Material removed from BOM."
                            )

                        except Exception as error:

                            conn.rollback()
                            st.error(str(error))

                        finally:

                            conn.close()

            else:

                st.info(
                    "No material requirements to remove."
                )

            st.caption(
                "BOM changes affect future production only. "
                "Historical production costs and material "
                "consumption records remain unchanged."
            )

    # ==========================
    # TAB 3: PRODUCTION PLANNER
    # ==========================

    with tab3:

        st.subheader("Production Planner")

        st.caption(
            "Calculate required materials and estimated "
            "costs before recording production."
        )

        if not product_options:

            st.info("No products available.")

        else:

            product_id = st.selectbox(
                "Select Product",
                options=list(product_options),
                format_func=lambda x: product_options[x],
                key="planner_product"
            )

            quantity = st.number_input(
                "Planned Production Quantity",
                min_value=1,
                value=100,
                step=1,
                key="planner_quantity"
            )

            bom = get_bom(product_id)

            if bom.empty:

                st.warning(
                    "Configure a Bill of Materials first."
                )

            else:

                requirements = calculate_requirements(
                    bom,
                    quantity
                )

                total_cost = (
                    requirements["material_cost"].sum()
                )

                max_units = min(
                    max(
                        0,
                        int(
                            Decimal(str(
                                row["available_stock"]
                            ))
                            / Decimal(str(
                                row["quantity_required"]
                            ))
                        )
                    )
                    for _, row in bom.iterrows()
                )

                shortages = requirements[
                    requirements["shortage"] > 0.000001
                ]

                col1, col2, col3, col4 = st.columns(4)

                col1.metric(
                    "Planned Units",
                    f"{quantity:,}"
                )

                col2.metric(
                    "Estimated Material Cost",
                    money(total_cost)
                )

                col3.metric(
                    "Maximum Producible Units",
                    f"{max_units:,}"
                )

                col4.metric(
                    "Material Shortages",
                    len(shortages)
                )

                st.caption(
                    "Maximum producible units assumes "
                    "all available materials can be used "
                    "for this product."
                )

                display = requirements.copy()

                display["material_cost"] = (
                    display["material_cost"].apply(money)
                )

                st.dataframe(
                    display[[
                        "material",
                        "unit",
                        "quantity_required",
                        "required_quantity",
                        "available_stock",
                        "remaining_stock",
                        "shortage",
                        "material_cost",
                        "status"
                    ]].rename(columns={
                        "material": "Material",
                        "unit": "Unit",
                        "quantity_required":
                            "Quantity per Product",
                        "required_quantity":
                            "Total Required",
                        "available_stock":
                            "Available Stock",
                        "remaining_stock":
                            "Projected Remaining",
                        "shortage": "Shortage",
                        "material_cost": "Material Cost",
                        "status": "Status"
                    }),
                    width="stretch",
                    hide_index=True
                )

                if shortages.empty:

                    st.success(
                        "All required materials are available."
                    )

                else:

                    st.error(
                        "Insufficient materials for "
                        "the planned production quantity."
                    )

                    for _, row in shortages.iterrows():

                        st.warning(
                            f"{row['material']}: "
                            f"{row['shortage']:,.4f} "
                            f"{row['unit']} additional required."
                        )

                st.caption(
                    "Planning does not modify inventory, "
                    "reserve materials or create a batch."
                )

    # ==========================
    # TAB 4: RECORD PRODUCTION
    # ==========================

    with tab4:

        st.subheader("Record Completed Production")

        st.info(
            "Record actual completed production here. "
            "This automatically deducts raw materials "
            "and increases finished product inventory."
        )

        if not product_options:

            st.info("No products available.")

        else:

            product_id = st.selectbox(
                "Select Product",
                options=list(product_options),
                format_func=lambda x: product_options[x],
                key="record_production_product"
            )

            quantity = st.number_input(
                "Completed Production Quantity",
                min_value=1,
                value=100,
                step=1,
                key="record_production_quantity"
            )

            selected = products[
                products["product_id"] == product_id
            ].iloc[0]

            current_stock = int(
                selected["stock_quantity"]
            )

            bom = get_bom(product_id)

            if bom.empty:

                st.warning(
                    "Production cannot be recorded "
                    "without a Bill of Materials."
                )

            else:

                requirements = calculate_requirements(
                    bom,
                    quantity
                )

                total_cost = (
                    requirements["material_cost"].sum()
                )

                sufficient = not (
                    requirements["shortage"] > 0.000001
                ).any()

                col1, col2, col3 = st.columns(3)

                col1.metric(
                    "Current Finished Stock",
                    f"{current_stock:,}"
                )

                col2.metric(
                    "Projected Finished Stock",
                    f"{current_stock + quantity:,}"
                )

                col3.metric(
                    "Estimated Batch Material Cost",
                    money(total_cost)
                )

                st.metric(
                    "Estimated Material Cost per Unit",
                    f"${total_cost / quantity / 100:,.4f}"
                )

                display = requirements.copy()

                display["material_cost"] = (
                    display["material_cost"].apply(money)
                )

                st.dataframe(
                    display[[
                        "material",
                        "unit",
                        "required_quantity",
                        "available_stock",
                        "remaining_stock",
                        "material_cost",
                        "status"
                    ]].rename(columns={
                        "material": "Material",
                        "unit": "Unit",
                        "required_quantity":
                            "Consumption",
                        "available_stock":
                            "Available Stock",
                        "remaining_stock":
                            "Projected Remaining",
                        "material_cost": "Material Cost",
                        "status": "Status"
                    }),
                    width="stretch",
                    hide_index=True
                )

                if not sufficient:

                    st.error(
                        "Production cannot proceed "
                        "because raw materials "
                        "are insufficient."
                    )

                with st.form(
                    f"record_production_form_{product_id}",
                    clear_on_submit=True
                ):

                    production_date = st.date_input(
                        "Production Date",
                        value=date.today(),
                        max_value=date.today()
                    )

                    notes = st.text_area(
                        "Production Notes"
                    )

                    confirmed = st.checkbox(
                        "I confirm that these units "
                        "have been manufactured and "
                        "the listed materials consumed."
                    )

                    submitted = st.form_submit_button(
                        "Record Production",
                        type="primary",
                        disabled=not sufficient
                    )

                if submitted:

                    if not confirmed:

                        st.error(
                            "Please confirm production."
                        )

                    else:

                        try:

                            batch_id, actual_cost = (
                                record_production(
                                    product_id,
                                    quantity,
                                    production_date,
                                    notes
                                )
                            )

                            show_success(
                                f"BATCH-{batch_id} "
                                "recorded successfully. "
                                f"{quantity:,} units produced. "
                                f"Material cost: "
                                f"{money(actual_cost)}."
                            )

                        except Exception as error:

                            st.error(
                                f"Production failed: {error}"
                            )

                st.caption(
                    "Production does not create another "
                    "cash expense. Material purchases "
                    "are already recorded in Finance."
                )

    # ==========================
    # TAB 5: PRODUCTION HISTORY
    # ==========================

    with tab5:

        st.subheader("Production Batch History")

        if batches.empty:

            st.info(
                "No production batches available."
            )

        else:

            col1, col2, col3 = st.columns(3)

            with col1:

                product_filter = st.selectbox(
                    "Filter Product",
                    ["All"] + sorted(
                        batches["product"].unique().tolist()
                    ),
                    key="production_history_product"
                )

            earliest = pd.to_datetime(
                batches["production_date"]
            ).min().date()

            with col2:

                from_date = st.date_input(
                    "From Date",
                    value=earliest,
                    key="production_history_from"
                )

            with col3:

                to_date = st.date_input(
                    "To Date",
                    value=date.today(),
                    key="production_history_to"
                )

            if from_date > to_date:

                st.error("Invalid date range.")

            else:

                filtered = batches[
                    (
                        batches["production_date"]
                        >= from_date.isoformat()
                    )
                    &
                    (
                        batches["production_date"]
                        <= to_date.isoformat()
                    )
                ].copy()

                if product_filter != "All":

                    filtered = filtered[
                        filtered["product"]
                        == product_filter
                    ]

                total_units = (
                    filtered["quantity"].sum()
                )

                total_cost = (
                    filtered["material_cost"].sum()
                )

                col1, col2, col3 = st.columns(3)

                col1.metric(
                    "Batches",
                    len(filtered)
                )

                col2.metric(
                    "Units Produced",
                    f"{total_units:,}"
                )

                col3.metric(
                    "Material Cost",
                    money(total_cost)
                )

                filtered["batch_reference"] = (
                    "BATCH-"
                    + filtered["batch_id"].astype(str)
                )

                filtered["material_cost_per_unit"] = (
                    filtered["material_cost"]
                    / filtered["quantity"]
                )

                display = filtered.copy()

                display["material_cost"] = (
                    display["material_cost"].apply(money)
                )

                display["material_cost_per_unit"] = (
                    display["material_cost_per_unit"]
                    .apply(
                        lambda x: f"${x / 100:,.4f}"
                    )
                )

                st.dataframe(
                    display[[
                        "batch_reference",
                        "production_date",
                        "product",
                        "quantity",
                        "material_cost",
                        "material_cost_per_unit",
                        "notes"
                    ]].rename(columns={
                        "batch_reference": "Batch",
                        "production_date": "Date",
                        "product": "Product",
                        "quantity": "Units Produced",
                        "material_cost": "Material Cost",
                        "material_cost_per_unit":
                            "Material Cost per Unit",
                        "notes": "Notes"
                    }),
                    width="stretch",
                    hide_index=True
                )

                st.caption(
                    f"Showing {len(filtered)} batches"
                )

                export = filtered[[
                    "batch_reference",
                    "production_date",
                    "product",
                    "quantity",
                    "material_cost",
                    "material_cost_per_unit",
                    "notes"
                ]].copy()

                export["material_cost"] /= 100
                export["material_cost_per_unit"] /= 100

                export = export.rename(columns={
                    "material_cost":
                        "material_cost_usd",
                    "material_cost_per_unit":
                        "material_cost_per_unit_usd"
                })

                st.download_button(
                    "Download Production History",
                    data=export.to_csv(
                        index=False
                    ).encode("utf-8-sig"),
                    file_name="production_history.csv",
                    mime="text/csv"
                )

                # ==========================
                # BATCH DETAILS
                # ==========================

                st.divider()

                st.subheader("Production Batch Details")

                if not filtered.empty:

                    batch_options = {
                        int(row["batch_id"]):
                            f"BATCH-{row['batch_id']} — "
                            f"{row['product']} — "
                            f"{row['production_date']}"
                        for _, row in filtered.iterrows()
                    }

                    batch_id = st.selectbox(
                        "Select Production Batch",
                        options=list(batch_options),
                        format_func=lambda x: batch_options[x],
                        key="production_batch_details"
                    )

                    consumption = query("""
                        SELECT
                            t.transaction_id,
                            r.name AS material,
                            r.unit,
                            t.quantity,
                            t.unit_cost,
                            t.transaction_date

                        FROM material_transactions t

                        JOIN raw_materials r
                            ON t.material_id = r.material_id

                        WHERE t.batch_id = ?
                        AND t.transaction_type =
                            'Consumption'

                        ORDER BY r.name
                    """, (batch_id,))

                    if consumption.empty:

                        st.info(
                            "No linked material consumption "
                            "records for this batch."
                        )

                    else:

                        consumption["total_cost"] = [
                            calculate_material_cost(
                                row["quantity"],
                                row["unit_cost"]
                            )
                            for _, row
                            in consumption.iterrows()
                        ]

                        st.metric(
                            "Recorded Consumption Cost",
                            money(
                                consumption[
                                    "total_cost"
                                ].sum()
                            )
                        )

                        consumption["unit_cost"] = (
                            consumption["unit_cost"]
                            .apply(money)
                        )

                        consumption["total_cost"] = (
                            consumption["total_cost"]
                            .apply(money)
                        )

                        st.dataframe(
                            consumption[[
                                "material",
                                "unit",
                                "quantity",
                                "unit_cost",
                                "total_cost",
                                "transaction_date"
                            ]].rename(columns={
                                "material": "Material",
                                "unit": "Unit",
                                "quantity": "Consumed Quantity",
                                "unit_cost": "Unit Cost",
                                "total_cost": "Total Cost",
                                "transaction_date": "Date"
                            }),
                            width="stretch",
                            hide_index=True
                        )

        st.caption(
            "Production history preserves recorded "
            "batch quantities and material costs. "
            "Completed batches cannot be edited or "
            "deleted through this interface."
        )
