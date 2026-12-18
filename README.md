# SME Business & Manufacturing Management System

A local business management prototype built with Python, Streamlit and SQLite, inspired by the operational needs of a family-owned manufacturing business.

**Status:** Functional portfolio prototype (v0.8.0). Screenshots use demonstration data.

## Business problem and objectives

Small manufacturers may rely on emails, paper records and manual calculations to track orders, payments, stock and production. This project brings those workflows into one application to improve visibility, simplify record-keeping and support operational decisions.

## Features and application screenshots

### Dashboard

Financial summaries, recorded cash flow, order status and expense breakdown.

![Dashboard](docs/screenshots/dashboard.png)

### Order Management

Customer orders, original and current deadlines, delivery status and order values.

![Order Management](docs/screenshots/orders.png)

### Invoices & Payments

Invoice tracking, full payment recording, collection rates and outstanding receivables.

![Invoices & Payments](docs/screenshots/invoices.png)

### Financial Management

Expense records, paid and unpaid expenses, and recorded cash flow (not accounting profit).

![Financial Management](docs/screenshots/finance.png)

### Raw Material Management

Stock movements, purchases, estimated inventory values and minimum-stock alerts.

![Raw Material Management](docs/screenshots/raw_materials.png)

### Finished Product Management

Product records, stock adjustments, inventory history and estimated stock values.

![Finished Product Management](docs/screenshots/finished_products.png)

### Manufacturing & Production

Bill of materials, material requirements, production batches and raw material costing.

![Manufacturing & Production](docs/screenshots/manufacturing.png)

### System Settings

Database health, manual and daily backups, verification, downloads and offline recovery instructions.

![System Settings](docs/screenshots/settings.png)

## Technology stack

Python · Streamlit · SQLite · Pandas · Plotly · Git · Visual Studio Code

## System architecture

```mermaid
flowchart TD
    U[Business user] --> A[Streamlit application]
    A --> M[Dashboard and business modules]
    M --> D[Database layer]
    D --> S[(SQLite database)]
    A --> T[Settings]
    T --> B[Backup manager]
    B --> S
    B --> F[(Local backup files)]
```

## Business workflow

```mermaid
flowchart TD
    O[Customer order] --> P[Production planning]
    P --> B[Bill of materials]
    B --> R[Raw material consumption]
    R --> M[Production batch]
    M --> I[Finished goods inventory]
    I --> D[Delivery]
    O --> V[Invoice]
    V --> C[Payment recording]
    C --> F[Financial reporting]
```

This diagram illustrates the business workflow, not a fully automated order-to-production pipeline.

## Project structure

```text
app.py                     # Application entry point and dashboard
database.py                # Database initialization
manufacturing.py           # Manufacturing database schema
backup_manager.py          # Backup, verification and restoration
seed_data.py               # Demonstration data script
requirements.txt
modules/                   # Business and settings interfaces
tests/test_backup_restore.py
docs/screenshots/          # Application screenshots
```

Local database files, backups and virtual environments are excluded from Git.

## Installation and setup

Clone the repository and open a terminal in its root directory.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
streamlit run app.py
```

On macOS or Linux, activate the environment with `source .venv/bin/activate` instead. Open http://localhost:8501 in your browser. The screenshots show a populated demonstration database; a fresh installation may not contain the same records.

## Testing and validation

Development was incremental, with manual functional checks covering orders, invoices, payments, expenses, stock adjustments, bill of materials, production and insufficient-stock prevention. Backup testing included duplicate daily backup prevention, verification, download, invalid database rejection and isolated restoration.

Run the restoration test and database verification from the project root after initializing the database:

```bash
python tests/test_backup_restore.py
python backup_manager.py verify
```

The restoration test uses a temporary database copy and checks backup creation, confirmation safeguards, pre-restore backup creation, record recovery and integrity. Local verification returned `ok`, zero foreign key violations and no missing required tables.

## Project management approach

The project followed an incremental process: identify the business problem, define requirements and scope, design the database, implement modules, validate workflows and commit milestones using Git.

## Skills demonstrated

- Business process analysis and requirements definition
- Scope management and feature prioritization
- Relational database and modular application design
- Data visualization and financial reporting
- Functional testing, version control and data recovery

## Limitations and future improvements

This is a portfolio prototype, not a production-ready ERP. It runs locally, has no multi-user authentication, supports basic financial reporting rather than full accounting, and has limited automated regression coverage. Automatic backups run when the application executes, not while it is closed. Recovery from a missing or corrupted active database requires further development. Manufacturing costs cover raw materials, not labor or overhead.

Potential extensions include authentication, cloud deployment, email order integration, advanced reporting, demand forecasting and expanded testing.

## Author

Thaw Lin Htut  
Computer Engineering Student, King Mongkut's University of Technology Thonburi (KMUTT)

Interests: Technology Consulting, Product Management, Business Analysis and Project Management.
