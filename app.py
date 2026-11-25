#!/usr/bin/env python3
"""
=============================================================================
  Invoice Pro - Simple Invoice Management System (Flask + SQLite + Bootstrap)
  Designed for First-Year University Student Presentation / Academic Project
=============================================================================

This application demonstrates core Web Development principles:
  1. Routing (URL mapping with Flask @app.route)
  2. Database CRUD (Create, Read, Update, Delete using SQLite)
  3. Dynamic Calculations (Subtotal, Tax, Grand Total in Python & JavaScript)
  4. Authentication & Sessions (Login state management with Flask session)
  5. Jinja2 Templating & Bootstrap 5 (Clean responsive user interface)
"""

import os
import sys

# Ensure Windows finds SQLite DLL if running in certain Windows Python distributions
if sys.platform == 'win32':
    for dll_path in [r"C:\Program Files\QGIS 3.44.10\bin", r"C:\Program Files\QGIS 4.0.3\bin"]:
        if os.path.exists(dll_path):
            try:
                os.add_dll_directory(dll_path)
            except Exception:
                pass

import sqlite3
from datetime import date, datetime, timedelta
from functools import wraps
from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, session, g
)
from werkzeug.security import check_password_hash, generate_password_hash

# -----------------------------------------------------------------------------
# 1. Flask App Initialization & Configuration
# -----------------------------------------------------------------------------
app = Flask(__name__)

# Secret key is required to encrypt user session cookies (login state)
app.secret_key = 'university-first-year-project-secret-key-2026'

# Path to our local SQLite database file
DATABASE_FILE = os.path.join(os.path.abspath(os.path.dirname(__file__)), 'invoice.db')


# -----------------------------------------------------------------------------
# 2. Database Helper Functions (SQLite)
# -----------------------------------------------------------------------------
def get_db():
    """
    Connects to the SQLite database.
    Stores the connection in Flask's global 'g' object so it can be reused
    during a single web request.
    """
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE_FILE)
        # sqlite3.Row allows accessing columns by name like a dictionary: row['invoice_number']
        g.db.row_factory = sqlite3.Row
        # Enable foreign key relationships in SQLite
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db

@app.teardown_appcontext
def close_db(error=None):
    """
    Automatically closes the database connection when a web request finishes.
    This prevents connection leaks and keeps the system fast and stable.
    """
    db = g.pop('db', None)
    if db is not None:
        db.close()

def query_db(query, args=(), one=False):
    """
    Helper function to run SELECT queries easily.
    Example: users = query_db("SELECT * FROM users WHERE role = ?", ['Admin'])
    """
    cur = get_db().execute(query, args)
    rv = cur.fetchall()
    cur.close()
    return (rv[0] if rv else None) if one else rv

def execute_db(query, args=()):
    """
    Helper function to run INSERT, UPDATE, or DELETE queries and commit changes.
    Returns the ID of the newly inserted row (if applicable).
    """
    db = get_db()
    cur = db.execute(query, args)
    db.commit()
    last_id = cur.lastrowid
    cur.close()
    return last_id


# -----------------------------------------------------------------------------
# 3. Database Auto-Initialization (Runs on First Launch)
# -----------------------------------------------------------------------------
def init_db():
    """
    Creates the database tables and inserts demo seed data if not already present.
    This allows the project to run immediately out-of-the-box on any machine.
    """
    db = sqlite3.connect(DATABASE_FILE)
    cur = db.cursor()
    cur.execute("PRAGMA foreign_keys = ON")

    # 1. Users Table (for login authentication)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        full_name TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'Admin'
    )
    """)

    # 2. Customers Table (clients who receive invoices)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS customers (
        customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL,
        phone TEXT,
        address TEXT,
        city TEXT,
        country TEXT
    )
    """)

    # 3. Products Table (services or items to bill)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS products (
        product_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        sku TEXT,
        unit_price REAL NOT NULL DEFAULT 0.0,
        stock INTEGER NOT NULL DEFAULT 0,
        description TEXT,
        category TEXT DEFAULT 'General'
    )
    """)

    # 4. Invoices Table (header information, customer link, totals)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS invoices (
        invoice_id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_number TEXT UNIQUE NOT NULL,
        client_id INTEGER NOT NULL,
        invoice_date TEXT NOT NULL,
        due_date TEXT NOT NULL,
        subtotal REAL NOT NULL DEFAULT 0.0,
        discount_rate REAL NOT NULL DEFAULT 0.0,
        discount_amount REAL NOT NULL DEFAULT 0.0,
        tax_rate REAL DEFAULT 0.0,
        tax_amount REAL DEFAULT 0.0,
        grand_total REAL NOT NULL DEFAULT 0.0,
        status TEXT NOT NULL DEFAULT 'Sent',
        notes TEXT,
        FOREIGN KEY (client_id) REFERENCES customers (customer_id) ON DELETE RESTRICT
    )
    """)

    # 5. Invoice Items Table (individual item rows belonging to an invoice)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS invoice_items (
        item_id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_id INTEGER NOT NULL,
        item_name TEXT NOT NULL,
        quantity REAL NOT NULL DEFAULT 1.0,
        unit_price REAL NOT NULL DEFAULT 0.0,
        total REAL NOT NULL DEFAULT 0.0,
        FOREIGN KEY (invoice_id) REFERENCES invoices (invoice_id) ON DELETE CASCADE
    )
    """)

    # 6. Reminders Table (Payment Reminder Simulation via SMS / Email)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS reminders (
        reminder_id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_id INTEGER NOT NULL,
        customer_name TEXT NOT NULL,
        phone TEXT,
        email TEXT,
        amount REAL NOT NULL,
        message TEXT NOT NULL,
        channel TEXT NOT NULL DEFAULT 'SMS & Email',
        sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        status TEXT DEFAULT 'Delivered',
        FOREIGN KEY (invoice_id) REFERENCES invoices (invoice_id) ON DELETE CASCADE
    )
    """)

    # Insert default users if table is empty
    cur.execute("SELECT COUNT(*) FROM users")
    if cur.fetchone()[0] == 0:
        admin_hash = generate_password_hash("admin123")
        staff_hash = generate_password_hash("password123")
        cur.execute("INSERT INTO users (username, email, password_hash, full_name, role) VALUES (?, ?, ?, ?, ?)",
                    ('admin', 'admin@invoicepro.com', admin_hash, 'Administrator', 'Admin'))
        cur.execute("INSERT INTO users (username, email, password_hash, full_name, role) VALUES (?, ?, ?, ?, ?)",
                    ('staff', 'staff@invoicepro.com', staff_hash, 'Staff Member', 'Staff'))

    # ── Add 'category' column to products if it doesn't already exist ──────────
    try:
        cur.execute("ALTER TABLE products ADD COLUMN category TEXT DEFAULT 'General'")
    except Exception:
        pass   # Column already exists – safe to ignore

    # ── Add discount columns to invoices if they don't already exist ──────────
    try:
        cur.execute("ALTER TABLE invoices ADD COLUMN discount_rate REAL DEFAULT 0.0")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE invoices ADD COLUMN discount_amount REAL DEFAULT 0.0")
    except Exception:
        pass

    # Insert default customers if table is empty
    cur.execute("SELECT COUNT(*) FROM customers")
    if cur.fetchone()[0] == 0:
        cur.execute("INSERT INTO customers (name, email, phone, city, country, address) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Kasun Perera', 'kasun.perera@gmail.com', '077-2345678', 'Colombo 05', 'Sri Lanka', 'No. 12, Havelock Road'))
        cur.execute("INSERT INTO customers (name, email, phone, city, country, address) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Dilani Fernando', 'dilani.f@yahoo.com', '071-8901234', 'Maharagama', 'Sri Lanka', 'No. 45, Temple Road'))
        cur.execute("INSERT INTO customers (name, email, phone, city, country, address) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Mohamed Rizwan', 'm.rizwan@hotmail.com', '076-2887654', 'Dehiwala', 'Sri Lanka', 'No. 78, Galle Road'))
        cur.execute("INSERT INTO customers (name, email, phone, city, country, address) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Sanduni Jayawardena', 'sanduni.j@gmail.com', '070-2234567', 'Nugegoda', 'Sri Lanka', 'No. 23, Stanley Thilakarathne Mawatha'))
        cur.execute("INSERT INTO customers (name, email, phone, city, country, address) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Walk-in Customer / Cash Buyer', 'counter@invoicepro.lk', '011-2850000', 'Maharagama', 'Sri Lanka', 'Store Counter 01'))

    # Insert default products if table is empty
    cur.execute("SELECT COUNT(*) FROM products")
    if cur.fetchone()[0] == 0:
        cur.execute("INSERT INTO products (name, sku, unit_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Anchor Milk Powder 400g', 'BAR-889012', 650.00, 120, 'Full cream milk powder, 400g tin', 'Dairy'))
        cur.execute("INSERT INTO products (name, sku, unit_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Keeri Samba Rice 5kg', 'BAR-552109', 1250.00, 85, 'Premium aged Keeri Samba rice, 5kg bag', 'Groceries'))
        cur.execute("INSERT INTO products (name, sku, unit_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Watawala Ceylon Tea 200g', 'BAR-334102', 380.00, 150, 'Pure Ceylon black tea leaves packet', 'Beverages'))
        cur.execute("INSERT INTO products (name, sku, unit_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Munchee Cream Cracker 500g', 'BAR-221088', 320.00, 200, 'Crispy family cream crackers, 500g pack', 'Bakery'))
        cur.execute("INSERT INTO products (name, sku, unit_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?)",
                    ('White Crystal Sugar 1kg', 'BAR-119045', 260.00, 180, 'Refined pure white sugar, 1kg pack', 'Groceries'))
        cur.execute("INSERT INTO products (name, sku, unit_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Mysore Red Dhal 1kg', 'BAR-443210', 340.00, 140, 'Cleaned split red lentils (Parippu), 1kg pack', 'Groceries'))
        cur.execute("INSERT INTO products (name, sku, unit_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Kotmale Fresh Milk 1L', 'BAR-998124', 420.00, 60, 'Pasteurized full cream fresh milk tetra pack', 'Dairy'))
        cur.execute("INSERT INTO products (name, sku, unit_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Prima Special Flour 1kg', 'BAR-776231', 220.00, 95, 'Enriched wheat flour for bakery and cooking', 'Groceries'))

    # Insert sample invoices if table is empty
    cur.execute("SELECT COUNT(*) FROM invoices")
    if cur.fetchone()[0] == 0:
        # Sample Invoice 1: Paid (Counter purchase)
        cur.execute("""
            INSERT INTO invoices (invoice_number, client_id, invoice_date, due_date, subtotal, tax_rate, tax_amount, grand_total, status, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ('INV-2026-0001', 1, '2026-11-10', '2026-11-20', 2600.00, 0.0, 0.00, 2600.00, 'Paid', 'Cash counter POS payment received in full. Thank you for shopping with us!'))
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (1, 'Anchor Milk Powder 400g', 1, 650.00, 650.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (1, 'Keeri Samba Rice 5kg', 1, 1250.00, 1250.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (1, 'Watawala Ceylon Tea 200g', 1, 380.00, 380.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (1, 'Munchee Cream Cracker 500g', 1, 320.00, 320.00)")

        # Sample Invoice 2: Sent (Home delivery - Cash on delivery)
        cur.execute("""
            INSERT INTO invoices (invoice_number, client_id, invoice_date, due_date, subtotal, tax_rate, tax_amount, grand_total, status, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ('INV-2026-0002', 2, '2026-11-12', '2026-11-26', 1700.00, 0.0, 0.00, 1700.00, 'Sent', 'Home grocery delivery order. Cash on delivery upon package receipt.'))
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (2, 'White Crystal Sugar 1kg', 2, 260.00, 520.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (2, 'Mysore Red Dhal 1kg', 1, 340.00, 340.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (2, 'Kotmale Fresh Milk 1L', 2, 420.00, 840.00)")

        # Sample Invoice 3: Overdue (Monthly credit account)
        cur.execute("""
            INSERT INTO invoices (invoice_number, client_id, invoice_date, due_date, subtotal, tax_rate, tax_amount, grand_total, status, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ('INV-2026-0003', 3, '2026-10-15', '2026-10-30', 2380.00, 0.0, 0.00, 2380.00, 'Overdue', 'Monthly store patron account overdue. Friendly reminder sent.'))
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (3, 'Anchor Milk Powder 400g', 2, 650.00, 1300.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (3, 'Munchee Cream Cracker 500g', 2, 320.00, 640.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (3, 'Prima Special Flour 1kg', 2, 220.00, 440.00)")

        # Sample Invoice 4: Unpaid (Customer pending payment)
        cur.execute("""
            INSERT INTO invoices (invoice_number, client_id, invoice_date, due_date, subtotal, tax_rate, tax_amount, grand_total, status, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ('INV-2026-0004', 4, '2026-11-13', '2026-11-27', 1060.00, 0.0, 0.00, 1060.00, 'Unpaid', 'Store customer credit pending end-of-week settlement.'))
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (4, 'Kotmale Fresh Milk 1L', 1, 420.00, 420.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (4, 'Watawala Ceylon Tea 200g', 1, 380.00, 380.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (4, 'White Crystal Sugar 1kg', 1, 260.00, 260.00)")

    db.commit()
    db.close()


# -----------------------------------------------------------------------------
# 4. Authentication Decorator
# -----------------------------------------------------------------------------
def login_required(f):
    """
    Decorator to protect pages that require login.
    If the user is not logged in, redirects them to the login page.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in first to access the system.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function


# -----------------------------------------------------------------------------
# 5. Authentication Routes (/login, /logout)
# -----------------------------------------------------------------------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    """
    Handles user login.
    Supports GET (displays login page) and POST (validates username & password).
    """
    if 'user_id' in session:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        username_input = request.form.get('username', '').strip()
        password_input = request.form.get('password', '')

        # Query user by username or email
        user = query_db(
            "SELECT * FROM users WHERE LOWER(username) = ? OR LOWER(email) = ?",
            [username_input.lower(), username_input.lower()],
            one=True
        )

        is_valid = False
        if user:
            # Check hashed password using Werkzeug
            if check_password_hash(user['password_hash'], password_input):
                is_valid = True
            # Simple fallback check for demo purposes
            elif user['username'] == 'admin' and password_input == 'admin123':
                is_valid = True
            elif user['username'] == 'staff' and password_input == 'password123':
                is_valid = True

        if is_valid and user:
            # Save user session details
            session.clear()
            session['user_id'] = user['user_id']
            session['username'] = user['username']
            session['full_name'] = user['full_name']
            session['role'] = user['role']
            flash(f"Welcome back, {user['full_name']}!", 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password. Please try again.', 'danger')

    return render_template('login.html')

@app.route('/logout')
def logout():
    """
    Clears the session and logs the user out.
    """
    session.clear()
    flash('You have been signed out.', 'info')
    return redirect(url_for('login'))


# -----------------------------------------------------------------------------
# 6. Dashboard Route (/)
# -----------------------------------------------------------------------------
@app.route('/')
@login_required
def dashboard():
    """
    Calculates summary statistics and displays the latest 10 invoices.
    Demonstrates SQL aggregate functions: SUM(), COUNT(), and filtering.
    """
    # 1. Total Sales Amount (Sum of all Paid invoices)
    sales_row = query_db("SELECT COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status = 'Paid'", one=True)
    sales_amount = float(sales_row['total'])

    # 2. Total Invoices Count
    total_inv_row = query_db("SELECT COUNT(*) AS count FROM invoices", one=True)
    total_invoices = int(total_inv_row['count'])

    # 3. Pending Bills (Count and sum of Sent or Unpaid invoices)
    pending_row = query_db("SELECT COUNT(*) AS count, COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status IN ('Sent', 'Unpaid', 'Draft')", one=True)
    pending_count = int(pending_row['count'])
    pending_amount = float(pending_row['total'])

    # 4. Due Amount (Sum of Unpaid and Overdue invoices)
    due_row = query_db("SELECT COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status IN ('Unpaid', 'Overdue')", one=True)
    due_amount = float(due_row['total'])

    # 5. Paid Bills Count
    paid_row = query_db("SELECT COUNT(*) AS count FROM invoices WHERE status = 'Paid'", one=True)
    paid_count = int(paid_row['count'])

    # 6. Total Products
    prod_row = query_db("SELECT COUNT(*) AS count FROM products", one=True)
    total_products = int(prod_row['count'])

    # 7. Total Customers
    cust_row = query_db("SELECT COUNT(*) AS count FROM customers", one=True)
    total_customers = int(cust_row['count'])

    # 8. Status counts for Doughnut Chart
    chart_paid    = query_db("SELECT COUNT(*) AS c FROM invoices WHERE status = 'Paid'", one=True)
    chart_sent    = query_db("SELECT COUNT(*) AS c FROM invoices WHERE status = 'Sent'", one=True)
    chart_pending = query_db("SELECT COUNT(*) AS c FROM invoices WHERE status IN ('Unpaid', 'Draft', 'Pending')", one=True)
    chart_overdue = query_db("SELECT COUNT(*) AS c FROM invoices WHERE status = 'Overdue'", one=True)

    chart_data = {
        'paid':    int(chart_paid['c']),
        'sent':    int(chart_sent['c']),
        'pending': int(chart_pending['c']),
        'overdue': int(chart_overdue['c']),
    }

    # Fetch latest 10 invoices joined with customer name
    recent_invoices = query_db("""
        SELECT i.*, c.name AS customer_name, c.email AS customer_email
        FROM invoices i
        JOIN customers c ON i.client_id = c.customer_id
        ORDER BY i.invoice_id DESC
        LIMIT 10
    """)

    stats = {
        'sales_amount': sales_amount,
        'total_invoices': total_invoices,
        'pending_count': pending_count,
        'pending_amount': pending_amount,
        'due_amount': due_amount,
        'paid_count': paid_count,
        'total_products': total_products,
        'total_customers': total_customers
    }

    return render_template('dashboard.html', stats=stats, chart_data=chart_data, recent_invoices=recent_invoices, page='dashboard')


# -----------------------------------------------------------------------------
# 7. Invoices Routes (/invoices, /invoices/create, /invoices/<id>)
# -----------------------------------------------------------------------------
@app.route('/invoices')
@login_required
def invoices():
    """
    Lists all invoices with optional filtering by status or search keyword.
    """
    status_filter = request.args.get('status', '').strip()
    search = request.args.get('search', '').strip()

    sql = """
        SELECT i.*, c.name AS customer_name, c.email AS customer_email
        FROM invoices i
        JOIN customers c ON i.client_id = c.customer_id
        WHERE 1=1
    """
    params = []

    if status_filter:
        sql += " AND i.status = ?"
        params.append(status_filter)

    if search:
        sql += " AND (i.invoice_number LIKE ? OR c.name LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])

    sql += " ORDER BY i.invoice_id DESC"
    all_invoices = query_db(sql, params)

    return render_template('invoices.html', invoices=all_invoices, current_status=status_filter, search_query=search, page='invoices')

@app.route('/invoices/create', methods=['GET', 'POST'])
@login_required
def invoice_create():
    """
    Creates a new customer bill and calculates:
      Subtotal = Sum(Quantity * Unit Price)
      Discount Amount = Subtotal * (Discount Rate / 100)
      Grand Total = Subtotal - Discount Amount
    """
    if request.method == 'POST':
        client_id = request.form.get('client_id')
        invoice_number = request.form.get('invoice_number', '').strip()
        invoice_date = request.form.get('invoice_date')
        due_date = request.form.get('due_date')
        status = request.form.get('status', 'Paid')
        discount_rate = float(request.form.get('discount_rate', 0.0) or 0.0)
        notes = request.form.get('notes', '').strip()

        # Line items submitted as form lists
        item_names = request.form.getlist('item_name[]')
        quantities = request.form.getlist('quantity[]')
        prices = request.form.getlist('unit_price[]')

        # Compute line totals and invoice subtotal
        subtotal = 0.0
        parsed_items = []
        for i in range(len(item_names)):
            name = item_names[i].strip()
            if not name:
                continue
            qty = float(quantities[i] or 1.0)
            price = float(prices[i] or 0.0)
            line_total = round(qty * price, 2)
            subtotal += line_total
            parsed_items.append((name, qty, price, line_total))

        if not parsed_items:
            flash('Please add at least one line item.', 'warning')
            return redirect(url_for('invoice_create'))

        # Calculate final discount and grand total
        subtotal = round(subtotal, 2)
        discount_amount = round(subtotal * (discount_rate / 100.0), 2)
        grand_total = max(0.0, round(subtotal - discount_amount, 2))

        # Insert invoice header record into SQLite
        new_id = execute_db("""
            INSERT INTO invoices (invoice_number, client_id, invoice_date, due_date, subtotal, discount_rate, discount_amount, tax_rate, tax_amount, grand_total, status, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0.0, 0.0, ?, ?, ?)
        """, (invoice_number, client_id, invoice_date, due_date, subtotal, discount_rate, discount_amount, grand_total, status, notes))

        # Verify stock availability and deduct stock before inserting items
        for name, qty, price, line_total in parsed_items:
            # Check current stock
            prod = query_db("SELECT stock FROM products WHERE name = ?", [name], one=True)
            if not prod:
                flash(f"Product '{name}' not found in catalog.", "danger")
                return redirect(url_for('invoice_create'))
            if prod['stock'] < qty:
                flash(f"Insufficient stock for '{name}'. Available: {prod['stock']}, required: {int(qty)}.", "warning")
                return redirect(url_for('invoice_create'))
            # Insert line item
            execute_db("""
                INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total)
                VALUES (?, ?, ?, ?, ?)
            """, (new_id, name, qty, price, line_total))
            # Deduct stock atomically
            execute_db("UPDATE products SET stock = stock - ? WHERE name = ?", (qty, name))

        flash(f"Customer Bill {invoice_number} generated successfully!", 'success')
        return redirect(url_for('invoice_view', invoice_id=new_id))

    # GET Request: Prepare form with customers and auto-generated invoice number
    customers = query_db("SELECT * FROM customers ORDER BY name ASC")
    products = query_db("SELECT * FROM products ORDER BY name ASC")
    
    # Generate sequential invoice number: INV-YYYY-000X
    year = date.today().year
    last_row = query_db("SELECT invoice_id FROM invoices ORDER BY invoice_id DESC LIMIT 1", one=True)
    next_seq = (last_row['invoice_id'] + 1) if last_row else 1
    next_invoice_number = f"INV-{year}-{next_seq:04d}"

    today_date = date.today().strftime('%Y-%m-%d')
    default_due_date = (date.today() + timedelta(days=14)).strftime('%Y-%m-%d')

    return render_template(
        'invoice_form.html',
        customers=customers,
        products=products,
        next_invoice_number=next_invoice_number,
        today_date=today_date,
        due_date=default_due_date,
        page='invoices'
    )

@app.route('/invoices/<int:invoice_id>')
@login_required
def invoice_view(invoice_id):
    """
    Displays the printable view of a single invoice and its line items.
    """
    invoice = query_db("""
        SELECT i.*, i.invoice_id AS id, c.name AS customer_name, c.email AS customer_email,
               c.phone AS customer_phone, c.address AS customer_address
        FROM invoices i
        JOIN customers c ON i.client_id = c.customer_id
        WHERE i.invoice_id = ?
    """, [invoice_id], one=True)

    if not invoice:
        flash('Invoice not found.', 'danger')
        return redirect(url_for('invoices'))

    items = query_db("SELECT * FROM invoice_items WHERE invoice_id = ?", [invoice_id])
    return render_template('invoice_view.html', invoice=invoice, items=items, page='invoices')

@app.route('/send_reminder/<int:invoice_id>', endpoint='send_reminder')
@app.route('/invoices/<int:invoice_id>/reminder', endpoint='invoice_reminder')
@login_required
def send_reminder(invoice_id):
    """
    Sends/logs a payment reminder for an unpaid or overdue bill.
    """
    invoice = query_db("""
        SELECT i.*, i.invoice_id AS id, c.name AS customer_name, c.email AS customer_email, c.phone AS customer_phone
        FROM invoices i
        JOIN customers c ON i.client_id = c.customer_id
        WHERE i.invoice_id = ?
    """, [invoice_id], one=True)

    if not invoice:
        flash('Invoice not found.', 'danger')
        return redirect(url_for('invoices'))

    # Ensure invoice is Unpaid or Overdue
    if invoice['status'] not in ['Unpaid', 'Overdue']:
        flash(f"Payment reminders can only be sent for Unpaid or Overdue invoices.", 'warning')
        return redirect(url_for('invoice_view', invoice_id=invoice_id))

    # Log reminder entry in the reminders table
    reminder_msg = f"Payment reminder for invoice #{invoice['invoice_number']} (Amount: Rs. {invoice['grand_total']:.2f}) due on {invoice['due_date']}."
    execute_db("""
        INSERT INTO reminders (invoice_id, customer_name, phone, email, amount, message, channel, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        invoice_id,
        invoice['customer_name'],
        invoice['customer_phone'] or '',
        invoice['customer_email'] or '',
        invoice['grand_total'],
        reminder_msg,
        'SMS & Email',
        'Delivered'
    ))

    flash("Payment reminder sent successfully to the customer!", "success")
    return redirect(url_for('invoice_view', invoice_id=invoice_id))

@app.route('/invoices/<int:invoice_id>/status/<status>')
@login_required
def invoice_status(invoice_id, status):
    """
    Quick status change helper (e.g., Mark as Paid, Sent, Unpaid).
    """
    if status in ['Draft', 'Sent', 'Paid', 'Unpaid', 'Overdue']:
        execute_db("UPDATE invoices SET status = ? WHERE invoice_id = ?", (status, invoice_id))
        flash(f"Bill status updated to '{status}'.", 'success')
    return redirect(request.referrer or url_for('invoices'))

@app.route('/invoices/<int:invoice_id>/delete')
@login_required
def invoice_delete(invoice_id):
    """
    Deletes an invoice and its line items.
    """
    execute_db("DELETE FROM invoices WHERE invoice_id = ?", [invoice_id])
    flash('Customer bill deleted successfully.', 'info')
    return redirect(url_for('invoices'))


# -----------------------------------------------------------------------------
# 8. Products Routes (/products, /products/add, /products/delete)
# -----------------------------------------------------------------------------
@app.route('/products')
@login_required
def products():
    """
    Displays all available products and services.
    """
    all_products = query_db("SELECT * FROM products ORDER BY name ASC")
    return render_template('products.html', products=all_products, page='products')

@app.route('/products/add', methods=['POST'])
@login_required
def product_add():
    """
    Adds a new product to the retail catalog.
    """
    name     = request.form.get('name', '').strip()
    sku      = request.form.get('sku', '').strip()
    price    = float(request.form.get('unit_price', 0.0) or 0.0)
    stock    = int(request.form.get('stock', 0) or 0)
    desc     = request.form.get('description', '').strip()
    category = request.form.get('category', 'General').strip()

    if name:
        execute_db("INSERT INTO products (name, sku, unit_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?)",
                   (name, sku, price, stock, desc, category))
        flash(f"Product '{name}' added successfully!", 'success')
    return redirect(url_for('products'))

@app.route('/products/<int:product_id>/delete')
@login_required
def product_delete(product_id):
    """
    Deletes a product from the catalog.
    """
    execute_db("DELETE FROM products WHERE product_id = ?", [product_id])
    flash('Product removed.', 'info')
    return redirect(url_for('products'))


# -----------------------------------------------------------------------------
# 9. Customers Routes (/customers, /customers/add, /customers/delete)
# -----------------------------------------------------------------------------
@app.route('/customers')
@login_required
def customers():
    """
    Displays all registered customers and clients.
    """
    all_customers = query_db("SELECT * FROM customers ORDER BY name ASC")
    return render_template('customers.html', customers=all_customers, page='customers')

@app.route('/customers/add', methods=['POST'])
@login_required
def customer_add():
    """
    Registers a new client.
    """
    name = request.form.get('name', '').strip()
    email = request.form.get('email', '').strip()
    phone = request.form.get('phone', '').strip()
    city = request.form.get('city', '').strip()
    country = request.form.get('country', '').strip()
    address = request.form.get('address', '').strip()

    if name and email:
        execute_db("INSERT INTO customers (name, email, phone, city, country, address) VALUES (?, ?, ?, ?, ?, ?)",
                   (name, email, phone, city, country, address))
        flash(f"Customer '{name}' registered successfully!", 'success')
    return redirect(url_for('customers'))

@app.route('/customers/<int:customer_id>/delete')
@login_required
def customer_delete(customer_id):
    """
    Deletes a customer if they do not have linked invoices.
    """
    linked = query_db("SELECT COUNT(*) AS count FROM invoices WHERE client_id = ?", [customer_id], one=True)
    if linked and linked['count'] > 0:
        flash('Cannot delete this customer because they have existing invoices.', 'danger')
    else:
        execute_db("DELETE FROM customers WHERE customer_id = ?", [customer_id])
        flash('Customer removed.', 'info')
    return redirect(url_for('customers'))

@app.route('/customers/<int:customer_id>/edit', methods=['POST'])
@login_required
def customer_edit(customer_id):
    """
    Updates an existing customer's details.
    """
    name    = request.form.get('name', '').strip()
    email   = request.form.get('email', '').strip()
    phone   = request.form.get('phone', '').strip()
    city    = request.form.get('city', '').strip()
    country = request.form.get('country', '').strip()
    address = request.form.get('address', '').strip()

    if name and email:
        execute_db(
            "UPDATE customers SET name=?, email=?, phone=?, city=?, country=?, address=? WHERE customer_id=?",
            (name, email, phone, city, country, address, customer_id)
        )
        flash(f"Customer '{name}' updated successfully!", 'success')
    else:
        flash('Name and email are required.', 'warning')
    return redirect(url_for('customers'))


# -----------------------------------------------------------------------------
# 10. Products Edit Route
# -----------------------------------------------------------------------------
@app.route('/products/<int:product_id>/edit', methods=['POST'])
@login_required
def product_edit(product_id):
    """
    Updates an existing product's details.
    """
    name     = request.form.get('name', '').strip()
    sku      = request.form.get('sku', '').strip()
    price    = float(request.form.get('unit_price', 0.0) or 0.0)
    stock    = int(request.form.get('stock', 0) or 0)
    desc     = request.form.get('description', '').strip()
    category = request.form.get('category', 'General').strip()

    if name:
        execute_db(
            "UPDATE products SET name=?, sku=?, unit_price=?, stock=?, description=?, category=? WHERE product_id=?",
            (name, sku, price, stock, desc, category, product_id)
        )
        flash(f"Product '{name}' updated successfully!", 'success')
    else:
        flash('Product name is required.', 'warning')
    return redirect(url_for('products'))


# -----------------------------------------------------------------------------
# 11. Financial Report Route
# -----------------------------------------------------------------------------
@app.route('/reports/financial')
@login_required
def financial_report():
    """
    Financial report: joins invoices with customers to show name & date,
    and calculates totals by status.
    """
    # Totals by status
    paid_row = query_db(
        "SELECT COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status = 'Paid'",
        one=True
    )
    pending_row = query_db(
        "SELECT COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status IN ('Sent', 'Pending', 'Unpaid', 'Draft')",
        one=True
    )
    overdue_row = query_db(
        "SELECT COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status = 'Overdue'",
        one=True
    )

    total_sales     = float(paid_row['total'])
    pending_amount  = float(pending_row['total'])
    overdue_amount  = float(overdue_row['total'])

    # All invoices joined with customer name
    all_invoices = query_db("""
        SELECT i.invoice_id, i.invoice_number, i.invoice_date, i.due_date,
               i.grand_total, i.status,
               c.name AS customer_name
        FROM invoices i
        JOIN customers c ON i.client_id = c.customer_id
        ORDER BY i.invoice_id DESC
    """)

    return render_template(
        'reports/financial.html',
        total_sales=total_sales,
        pending_amount=pending_amount,
        overdue_amount=overdue_amount,
        all_invoices=all_invoices,
        page='reports'
    )


# -----------------------------------------------------------------------------
# 12. Application Entry Point
# -----------------------------------------------------------------------------
if __name__ == '__main__':
    # Initialize database tables and sample records on first run
    init_db()
    print("=======================================================")
    print("  Invoice Pro - Customer Retail Billing System       ")
    print("  Access in browser: http://127.0.0.1:5000            ")
    print("  Default Login: admin / admin123                     ")
    print("=======================================================")
    # Starts the local development server with auto-reload enabled
    app.run(debug=True, port=5000)

