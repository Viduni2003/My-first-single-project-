# Invoice Pro - Customer Retail Billing System

A clean, modern **Customer Retail Billing System** built with **Python Flask**, **SQLite**, **Bootstrap 5**, and **Chart.js**, designed for a local **Sri Lankan Retail Store** setting with **Sri Lankan Rupees (Rs. XXX.XX)** formatting.

---

## 📂 Project Structure

```
Invoice Pro/
├── app.py              # Flask backend: routes, database helpers, retail calculations, charts
├── invoice.db          # SQLite database (with Sri Lankan supermarket sample data)
├── requirements.txt    # Project dependencies (Flask, etc.)
├── schema.sql          # Clean SQL schema script with Sri Lankan retail models
├── README.md           # Project guide & Viva Presentation Q&A
├── static/
│   └── style.css       # Clean styling (Dark sidebar, stats cards, print styling)
└── templates/          # Flat Jinja2 HTML templates
    ├── base.html       # Shared layout (Sidebar, Navbar, alerts)
    ├── login.html      # Login page with 1-click credentials
    ├── dashboard.html  # Retail overview stats, Chart.js Doughnut chart & recent customer bills
    ├── invoices.html   # Customer bills table with status filters & search
    ├── invoice_form.html # Add customer bill with live dynamic calculations
    ├── invoice_view.html # Printable retail receipt / bill (PDF-ready)
    ├── products.html   # Product catalog (Supermarket items, categories, barcodes, stock)
    ├── customers.html  # Customer directory (Retail shoppers & regular store patrons)
    └── reports/
        └── financial.html # Financial report (Revenue, customer dues, overdue balances)
```

---

## 🚀 How to Run the Project (Zero Configuration)

### 1. Install Flask
```bash
pip install -r requirements.txt
```

### 2. Start the Application
```bash
python app.py
```

### 3. Open in Browser
Navigate to:
```
http://127.0.0.1:5000
```

> **Note:** The SQLite database `invoice.db` and sample data (users, customers, products, sample invoices) are created **automatically** on first launch! No database setup or server configuration required.

---

## 🔑 Default Login Credentials

| Role | Username | Password |
| :--- | :--- | :--- |
| **Administrator** | `admin` | `admin123` |
| **Staff** | `staff` | `password123` |

*(Quick-fill buttons are also available right on the login screen for instant demo during presentations).*

---

## 🎯 Key Features Demonstrated

1. **Dashboard & Visual Charts**:
   - Responsive dark sidebar with links for **Dashboard**, **Sales Invoices / Customer Bills**, **Products & Stock**, **Customers**, and **Financial Report**.
   - **6 Key Overview Cards**: Revenue Collected, Total Invoices, Pending Bills, Overdue Amount, Products in Stock, and Active Customers.
   - **Chart.js Doughnut Chart**: Visual breakdown of invoice statuses (`Paid`, `Sent`, `Unpaid`, `Overdue`).
   - Recent Customer Bills table with quick-view buttons.

2. **Invoices Module**:
   - Status tracking (`Paid`, `Sent`, `Unpaid`, `Overdue`, `Draft`).
   - Dynamic line-item creator: Add/remove product rows with live calculation of Subtotal, Discount Amount, and Grand Total.
   - Dual calculation: JavaScript computes in real-time in the browser + Python backend verifies calculations upon form submission.
   - Printable retail bill formatted with `@media print` for 1-click PDF exporting.

3. **Products & Customers Management**:
   - Bootstrap modals to register and edit customers (Sri Lankan cities, phone numbers).
   - Supermarket product catalog with Barcode/SKU, Unit Price (Rs.), Category/Aisle, Description, and Stock units.
   - Edit functionality for both customers and products with instant database updates.

4. **Financial Report**:
   - Summary cards for Total Collected Revenue, Pending Dues, and Overdue Amount.
   - Detailed join table showing customer name, invoice date, due date, amount (Rs.), and status.
   - "Print / Save PDF" feature for accounting and audits.

---

## 🎓 Viva / Presentation Q&A Guide (Prepare for Professor Questions)

### Q1: What architecture does this application follow?
> **Answer:** It follows the **MVC (Model-View-Controller)** pattern common in web frameworks:
> - **Model:** SQLite database (`invoice.db`) and SQL queries inside `app.py`.
> - **View:** Jinja2 HTML templates inside the `templates/` folder styled with Bootstrap 5.
> - **Controller:** Flask route handlers in `app.py` that receive HTTP requests, process data, and return rendered views.

### Q2: How does the database connection work?
> **Answer:** We use Python's built-in `sqlite3` module. The `get_db()` function establishes a connection stored in Flask's request-level `g` object. We configure `g.db.row_factory = sqlite3.Row` so database rows can be accessed like dictionaries (`row['invoice_number']`). The `@app.teardown_appcontext` decorator ensures connections close automatically when each HTTP request completes.

### Q3: How does user authentication and session management work?
> **Answer:** 
> - When the user submits the login form, the server verifies the password using Werkzeug's `check_password_hash()`.
> - If valid, user info is stored in Flask's encrypted client-side cookie via `session['user_id'] = user['user_id']`.
> - The `@login_required` decorator checks `if 'user_id' not in session:` before allowing access to internal pages.

### Q4: How are subtotal, discount, and grand total calculated?
> **Answer:**
> - **Frontend (JavaScript):** The `calculateTotals()` function listens to `input` events on quantity, unit price, and discount rate fields, recalculating `discount = subtotal * (discount_rate / 100)` and `grand_total = subtotal - discount` instantly without reloading the page.
> - **Backend (Python):** Upon form submission, the route iterates through the item arrays, recalculates `subtotal = sum(qty * price)`, `discount_amount = round(subtotal * (discount_rate / 100), 2)`, and `grand_total = max(0.0, round(subtotal - discount_amount, 2))`, ensuring data integrity.

### Q5: What is Jinja2 Template Inheritance?
> **Answer:** `templates/base.html` defines the overall skeleton (header, dark sidebar, navbar, and flash alerts). Specific pages like `dashboard.html` or `invoices.html` use `{% extends "base.html" %}` and inject their custom markup into `{% block content %}`, avoiding repetitive HTML.

### Q6: How does the printable invoice work?
> **Answer:** In `static/style.css`, we use `@media print` CSS rules. When the user clicks **Print / Save as PDF** (`window.print()`), the browser hides the sidebar, navigation bar, and buttons, printing only the clean invoice document.
