
import streamlit as st
import pandas as pd

from backup_manager import (
    create_backup,
    create_daily_backup,
    list_backups,
    verify_backup,
    verify_current_database,
    get_backup_bytes,
    get_database_statistics,
    format_file_size
)


# ==========================
# HELPER FUNCTIONS
# ==========================

def show_verification(result):

    if result["valid"]:

        st.success(
            "Database verification passed."
        )

    else:

        st.error(
            "Database verification failed."
        )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Integrity",
        result["integrity"]
    )

    col2.metric(
        "Foreign Key Violations",
        result["foreign_key_violations"]
        if result["foreign_key_violations"] is not None
        else "Unknown"
    )

    col3.metric(
        "Missing Required Tables",
        len(result["missing_tables"])
    )

    if result["missing_tables"]:

        st.warning(
            "Missing tables: "
            + ", ".join(result["missing_tables"])
        )

    if result["error"]:

        st.error(result["error"])


def show_message(message):

    st.session_state["settings_message"] = message

    st.rerun()


# ==========================
# MAIN SETTINGS MODULE
# ==========================

def render_settings():

    st.title("System Settings")

    st.caption(
        "Manage database health, backups "
        "and recovery operations"
    )

    if "settings_message" in st.session_state:

        st.success(
            st.session_state.pop(
                "settings_message"
            )
        )

    try:

        statistics = get_database_statistics()

        verification = verify_current_database()

        backups = list_backups()

    except Exception as error:

        st.error(
            f"Unable to load system settings: {error}"
        )

        return

    # ==========================
    # SUMMARY METRICS
    # ==========================

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Database Size",
        format_file_size(
            statistics["database_size"]
        )
    )

    col2.metric(
        "Available Backups",
        statistics["total_backups"]
    )

    col3.metric(
        "Database Health",
        "Healthy"
        if verification["valid"]
        else "Attention Required"
    )

    col4.metric(
        "Backup Storage",
        format_file_size(
            statistics["total_backup_size"]
        )
    )

    latest = statistics["latest_backup"]

    if latest:

        st.caption(
            "Latest backup: "
            f"{latest['created_at']:%d %B %Y, %H:%M:%S}"
            f" | {latest['backup_type']}"
        )

    else:

        st.warning(
            "No database backups available."
        )

    st.divider()

    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "Database Overview",
        "Create Backup",
        "Backup History",
        "Database Verification",
        "Recovery Instructions"
    ])

    # ==========================
    # TAB 1: DATABASE OVERVIEW
    # ==========================

    with tab1:

        st.subheader("Database Overview")

        st.info(
            "Business records are stored locally "
            "in an SQLite database."
        )

        col1, col2 = st.columns(2)

        with col1:

            st.markdown("#### Database Information")

            st.write("Database engine: SQLite")

            st.write(
                "Database file: data/business.db"
            )

            st.write(
                "Database size: "
                + format_file_size(
                    statistics["database_size"]
                )
            )

            st.write(
                "Database status: "
                + (
                    "Available"
                    if statistics["database_exists"]
                    else "Missing"
                )
            )

        with col2:

            st.markdown("#### Backup Information")

            st.write(
                "Backup directory: backups/"
            )

            st.write(
                "Available backups: "
                f"{statistics['total_backups']}"
            )

            st.write(
                "Total backup storage: "
                + format_file_size(
                    statistics["total_backup_size"]
                )
            )

            st.write(
                "Backup format: SQLite database"
            )

        st.divider()

        st.subheader("Business Record Statistics")

        table_labels = {
            "customers": "Customers",
            "products": "Products",
            "orders": "Orders",
            "order_items": "Order Items",
            "invoices": "Invoices",
            "payments": "Payments",
            "expenses": "Expenses",
            "inventory": "Inventory Records",
            "raw_materials": "Raw Materials",
            "bill_of_materials": "BOM Requirements",
            "production_batches": "Production Batches",
            "material_transactions": "Material Transactions"
        }

        records = [
            {
                "Table": table_labels.get(
                    table, table
                ),
                "Records": count
            }
            for table, count
            in statistics["tables"].items()
        ]

        if records:

            st.dataframe(
                pd.DataFrame(records),
                width="stretch",
                hide_index=True
            )

        else:

            st.info(
                "No database statistics available."
            )

        st.caption(
            "Record counts are informational. "
            "They are not financial or inventory totals."
        )

    # ==========================
    # TAB 2: CREATE BACKUP
    # ==========================

    with tab2:

        st.subheader("Create Database Backup")

        st.write(
            "Create a verified snapshot of "
            "your current business database."
        )

        st.info(
            "Creating a backup does not change "
            "orders, inventory, production records "
            "or financial information."
        )

        st.markdown("#### Manual Backup")

        if st.button(
            "Create Manual Backup",
            type="primary",
            key="create_manual_backup"
        ):

            try:

                with st.spinner(
                    "Creating and verifying backup..."
                ):

                    backup = create_backup(
                        "manual"
                    )

                show_message(
                    "Manual backup created successfully: "
                    + backup["filename"]
                )

            except Exception as error:

                st.error(
                    f"Backup failed: {error}"
                )

        st.divider()

        st.markdown("#### Automatic Daily Backup")

        st.write(
            "Check whether a valid automatic "
            "backup exists for today."
        )

        if st.button(
            "Check Daily Backup",
            key="check_daily_backup"
        ):

            try:

                with st.spinner(
                    "Checking daily backup..."
                ):

                    result = create_daily_backup()

                if result["created"]:

                    show_message(
                        result["message"]
                        + " "
                        + result["filename"]
                    )

                else:

                    st.info(
                        result["message"]
                    )

                    st.caption(
                        result["filename"]
                    )

            except Exception as error:

                st.error(
                    f"Daily backup failed: {error}"
                )

        st.caption(
            "Automatic daily backups require "
            "the application to be running "
            "and the startup backup check "
            "to be enabled."
        )

        st.warning(
            "Local backups cannot protect against "
            "computer theft, disk failure or loss "
            "of the entire device. Keep an additional "
            "copy in a secure separate location."
        )

    # ==========================
    # TAB 3: BACKUP HISTORY
    # ==========================

    with tab3:

        st.subheader("Backup History")

        if not backups:

            st.info(
                "No backups available. "
                "Create your first backup."
            )

        else:

            backup_filter = st.selectbox(
                "Backup Type",
                [
                    "All",
                    "Manual",
                    "Automatic",
                    "Pre-Restore"
                ],
                key="backup_type_filter"
            )

            filtered = [
                backup for backup in backups
                if backup_filter == "All"
                or backup["backup_type"]
                == backup_filter
            ]

            col1, col2 = st.columns(2)

            col1.metric(
                "Matching Backups",
                len(filtered)
            )

            col2.metric(
                "Total Size",
                format_file_size(
                    sum(
                        backup["size"]
                        for backup in filtered
                    )
                )
            )

            if filtered:

                display = pd.DataFrame([
                    {
                        "Filename": backup["filename"],
                        "Type": backup["backup_type"],
                        "Created At": (
                            backup["created_at"]
                            .strftime(
                                "%Y-%m-%d %H:%M:%S"
                            )
                        ),
                        "Size": backup["formatted_size"]
                    }
                    for backup in filtered
                ])

                st.dataframe(
                    display,
                    width="stretch",
                    hide_index=True
                )

                st.divider()

                st.subheader(
                    "Verify and Download Backup"
                )

                backup_options = {
                    backup["filename"]: (
                        f"{backup['backup_type']} | "
                        f"{backup['created_at']:%d %b %Y %H:%M:%S}"
                        f" | {backup['formatted_size']}"
                    )
                    for backup in filtered
                }

                selected_backup = st.selectbox(
                    "Select Backup",
                    options=list(backup_options),
                    format_func=lambda x: backup_options[x],
                    key="selected_backup_file"
                )

                st.caption(selected_backup)

                if st.button(
                    "Verify Selected Backup",
                    key="verify_selected_backup"
                ):

                    try:

                        with st.spinner(
                            "Verifying backup..."
                        ):

                            result = verify_backup(
                                selected_backup
                            )

                        show_verification(result)

                    except Exception as error:

                        st.error(str(error))

                try:

                    backup_data = get_backup_bytes(
                        selected_backup
                    )

                    st.download_button(
                        "Download Backup",
                        data=backup_data,
                        file_name=selected_backup,
                        mime="application/octet-stream",
                        key="download_database_backup"
                    )

                except Exception as error:

                    st.warning(
                        "Backup download unavailable: "
                        f"{error}"
                    )

                st.caption(
                    "Downloaded backups contain "
                    "private business records. "
                    "Store them securely."
                )

            else:

                st.info(
                    "No backups match this filter."
                )

    # ==========================
    # TAB 4: DATABASE VERIFICATION
    # ==========================

    with tab4:

        st.subheader("Database Verification")

        st.write(
            "Check database integrity, "
            "foreign key relationships "
            "and required core tables."
        )

        show_verification(verification)

        if st.button(
            "Run Database Verification",
            type="primary",
            key="run_database_verification"
        ):

            try:

                with st.spinner(
                    "Checking database integrity..."
                ):

                    result = verify_current_database()

                show_verification(result)

            except Exception as error:

                st.error(
                    f"Verification failed: {error}"
                )

        st.divider()

        st.markdown("#### Verification Scope")

        st.write(
            "Integrity check: checks SQLite "
            "database structure."
        )

        st.write(
            "Foreign key check: checks relationships "
            "between database records."
        )

        st.write(
            "Required tables: checks that the "
            "expected core business tables exist."
        )

        st.caption(
            "These checks do not guarantee that "
            "all business records are accurate "
            "or that every business rule is satisfied."
        )

    # ==========================
    # TAB 5: RECOVERY INSTRUCTIONS
    # ==========================

    with tab5:

        st.subheader("Database Recovery")

        st.warning(
            "Restoring a backup replaces current "
            "business records with the records "
            "stored in the selected backup."
        )

        st.write(
            "Recovery is intentionally performed "
            "outside the running application."
        )

        st.markdown("#### Recovery Procedure")

        st.markdown("""
1. Stop Streamlit using Ctrl + C.
2. Close other applications accessing the database.
3. Select the correct backup file.
4. Run the restoration command.
5. Type RESTORE to confirm.
6. Verify the restored database.
7. Restart the application.
        """)

        if backups:

            recovery_options = {
                backup["filename"]: (
                    f"{backup['backup_type']} | "
                    f"{backup['created_at']:%d %b %Y %H:%M:%S}"
                )
                for backup in backups
            }

            selected = st.selectbox(
                "Select Recovery Backup",
                options=list(recovery_options),
                format_func=lambda x: recovery_options[x],
                key="recovery_backup_selection"
            )

            st.markdown(
                "#### Restoration Command"
            )

            st.code(
                'python backup_manager.py restore '
                f'--file "{selected}"',
                language="powershell"
            )

            st.caption(
                "This command is displayed for reference. "
                "It is not executed automatically."
            )

        else:

            st.info(
                "No backups available for recovery."
            )

        st.markdown(
            "#### Verify After Restoration"
        )

        st.code(
            "python backup_manager.py verify",
            language="powershell"
        )

        st.markdown(
            "#### Restart Application"
        )

        st.code(
            "streamlit run app.py",
            language="powershell"
        )

        st.info(
            "The restoration process creates a "
            "pre-restore safety backup before "
            "replacing existing business records."
        )

        st.error(
            "Do not restore a backup unless you "
            "understand which records may be lost. "
            "Changes made after the selected backup "
            "will not be present in the restored database."
        )
