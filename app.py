#!/usr/bin/env python3
"""
=============================================================================
  Invoice Pro - Retail Billing System with Strict Role-Based Access Control
  Roles: 'admin' (System Admin), 'owner' (Shop Owner), 'cashier' (POS Only)
=============================================================================
"""

import csv
import io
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
    Flask, Response, render_template, request, redirect,
    url_for, flash, session, g
)
from werkzeug.security import check_password_hash, generate_password_hash

# -----------------------------------------------------------------------------
# 1. Flask App Initialization & Configuration
# -----------------------------------------------------------------------------
app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'university-first-year-project-secret-key-2026')
DATABASE_FILE = os.path.join(os.path.abspath(os.path.dirname(__file__)), 'invoice.db')

ALLOWED_ROLES = ('admin', 'owner', 'cashier')


# -----------------------------------------------------------------------------
# 2. User Model Wrapper (Compatible with Jinja2 `current_user.role`)
# -----------------------------------------------------------------------------
class User:
    """Represents an authenticated system user with RBAC role enforcement."""

    ALLOWED_ROLES = ALLOWED_ROLES

    def __init__(self, user_id, username, email, full_name, role='cashier', is_active=1):
        self.user_id = user_id
        self.id = user_id
        self.username = username
        self.email = email
        self.full_name = full_name
        normalized = (role or 'cashier').strip().lower()
        self.role = normalized if normalized in self.ALLOWED_ROLES else 'cashier'
        self.is_active = bool(is_active)

    @property
    def is_authenticated(self):
        return True

    @property
    def role_label(self):
        labels = {
            'admin': 'System Admin',
            'owner': 'Shop Owner',
            'cashier': 'Cashier (POS)',
        }
        return labels.get(self.role, self.role.title())


class AnonymousUser:
    """Represents an unauthenticated visitor."""

    user_id = None
    id = None
    username = ''
    email = ''
    full_name = 'Guest'
    role = ''
    role_label = 'Guest'
    is_active = False
    is_authenticated = False


# -----------------------------------------------------------------------------
# 3. Database Helper Functions (SQLite)
# -----------------------------------------------------------------------------
def get_db():
    """Connects to the SQLite database and caches connection on Flask `g`."""
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE_FILE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(error=None):
    """Automatically closes the database connection at request teardown."""
    db = g.pop('db', None)
    if db is not None:
        db.close()


def query_db(query, args=(), one=False):
    """Runs a SELECT query and returns Row(s)."""
    cur = get_db().execute(query, args)
    rv = cur.fetchall()
    cur.close()
    return (rv[0] if rv else None) if one else rv


def execute_db(query, args=()):
    """Runs an INSERT, UPDATE, or DELETE query and commits."""
    db = get_db()
    cur = db.execute(query, args)
    db.commit()
    last_id = cur.lastrowid
    cur.close()
    return last_id


def get_setting(key, default=''):
    """Fetches a configuration value from system_settings."""
    row = query_db("SELECT setting_value FROM system_settings WHERE setting_key = ?", [key], one=True)
    return row['setting_value'] if row else default


def log_activity(action, details='', user=None):
    """Records an audit trail entry in audit_logs."""
    try:
        actor = user if user is not None else get_current_user()
        uid = actor.user_id if actor and actor.is_authenticated else None
        uname = actor.username if actor and actor.is_authenticated else 'anonymous'
        urole = actor.role if actor and actor.is_authenticated else 'guest'
        ip_addr = request.remote_addr if request else 'system'
        execute_db(
            """
            INSERT INTO audit_logs (user_id, username, role, action, details, ip_address)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (uid, uname, urole, action, details, ip_addr)
        )
    except Exception:
        # Logging should never crash a primary business transaction
        pass


# -----------------------------------------------------------------------------
# 4. Database Auto-Initialization & Seeding
# -----------------------------------------------------------------------------
def init_db():
    """
    Creates database tables, applies safe schema migrations for RBAC/audit logs,
    normalizes legacy roles, and seeds default admin/owner/cashier accounts.
    """
    db = sqlite3.connect(DATABASE_FILE)
    cur = db.cursor()
    cur.execute("PRAGMA foreign_keys = ON")

    # 1. Users Table
    cur.execute("""
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        full_name TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'cashier',
        is_active INTEGER NOT NULL DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # Safe migrations on users table
    try:
        cur.execute("ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE users ADD COLUMN created_at TIMESTAMP")
        cur.execute("UPDATE users SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL")
    except Exception:
        pass

    # Normalize existing roles to lowercase ('admin', 'owner', 'cashier')
    cur.execute("UPDATE users SET role = 'admin' WHERE LOWER(role) = 'admin'")
    cur.execute("UPDATE users SET role = 'owner' WHERE LOWER(role) = 'owner'")
    cur.execute("UPDATE users SET role = 'cashier' WHERE LOWER(role) NOT IN ('admin', 'owner', 'cashier')")

    # 2. Customers Table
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

    # 3. Products Table
    cur.execute("""
    CREATE TABLE IF NOT EXISTS products (
        product_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        sku TEXT,
        unit_price REAL NOT NULL DEFAULT 0.0,
        cost_price REAL NOT NULL DEFAULT 0.0,
        stock INTEGER NOT NULL DEFAULT 0,
        description TEXT,
        category TEXT DEFAULT 'General',
        expiry_date TEXT
    )
    """)

    try:
        cur.execute("ALTER TABLE products ADD COLUMN category TEXT DEFAULT 'General'")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE products ADD COLUMN cost_price REAL NOT NULL DEFAULT 0.0")
        cur.execute("UPDATE products SET cost_price = ROUND(unit_price * 0.75, 2) WHERE cost_price = 0")
    except Exception:
        pass

    # 4. Invoices Table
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
        status TEXT NOT NULL DEFAULT 'Paid',
        notes TEXT,
        created_by INTEGER,
        FOREIGN KEY (client_id) REFERENCES customers (customer_id) ON DELETE RESTRICT,
        FOREIGN KEY (created_by) REFERENCES users (user_id) ON DELETE SET NULL
    )
    """)

    try:
        cur.execute("ALTER TABLE invoices ADD COLUMN discount_rate REAL DEFAULT 0.0")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE invoices ADD COLUMN discount_amount REAL DEFAULT 0.0")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE invoices ADD COLUMN created_by INTEGER")
    except Exception:
        pass

    # 5. Invoice Items Table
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

    # 6. Reminders Table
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

    # 7. Feedback Table
    cur.execute("""
    CREATE TABLE IF NOT EXISTS feedback (
        feedback_id INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_id INTEGER,
        customer_name TEXT NOT NULL,
        rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
        comment TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (invoice_id) REFERENCES invoices (invoice_id) ON DELETE SET NULL
    )
    """)

    # 8. Audit Logs Table
    cur.execute("""
    CREATE TABLE IF NOT EXISTS audit_logs (
        log_id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        username TEXT,
        role TEXT,
        action TEXT NOT NULL,
        details TEXT,
        ip_address TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE SET NULL
    )
    """)

    # 9. System Settings Table
    cur.execute("""
    CREATE TABLE IF NOT EXISTS system_settings (
        setting_key TEXT PRIMARY KEY,
        setting_value TEXT NOT NULL,
        description TEXT,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    default_settings = [
        ('shop_name', 'Invoice Pro Retail Store', 'Display name of the retail business on bills'),
        ('shop_address', 'Colombo, Sri Lanka', 'Store address printed on receipts'),
        ('currency_symbol', 'Rs.', 'Currency prefix displayed across billing & reports'),
        ('low_stock_threshold', '15', 'Stock quantity threshold for low-stock alerts'),
        ('default_due_days', '14', 'Default payment due days for credit invoices'),
    ]
    for key, val, desc in default_settings:
        cur.execute(
            "INSERT OR IGNORE INTO system_settings (setting_key, setting_value, description) VALUES (?, ?, ?)",
            (key, val, desc)
        )

    # Seed default RBAC users if missing ('admin', 'owner', 'cashier')
    default_users = [
        ('admin', 'admin@invoicepro.com', 'admin123', 'System Administrator', 'admin'),
        ('owner', 'owner@invoicepro.com', 'owner123', 'Shop Owner', 'owner'),
        ('cashier', 'cashier@invoicepro.com', 'cashier123', 'Counter Cashier', 'cashier'),
    ]
    for uname, email, raw_pw, fname, role in default_users:
        cur.execute("SELECT user_id FROM users WHERE LOWER(username) = ?", (uname,))
        if not cur.fetchone():
            cur.execute(
                """
                INSERT INTO users (username, email, password_hash, full_name, role, is_active)
                VALUES (?, ?, ?, ?, ?, 1)
                """,
                (uname, email, generate_password_hash(raw_pw), fname, role)
            )

    # Seed default customers if empty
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

    # Seed default products if empty
    cur.execute("SELECT COUNT(*) FROM products")
    if cur.fetchone()[0] == 0:
        cur.execute("INSERT INTO products (name, sku, unit_price, cost_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ('Anchor Milk Powder 400g', 'BAR-889012', 650.00, 510.00, 120, 'Full cream milk powder, 400g tin', 'Dairy'))
        cur.execute("INSERT INTO products (name, sku, unit_price, cost_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ('Keeri Samba Rice 5kg', 'BAR-552109', 1250.00, 980.00, 85, 'Premium aged Keeri Samba rice, 5kg bag', 'Groceries'))
        cur.execute("INSERT INTO products (name, sku, unit_price, cost_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ('Watawala Ceylon Tea 200g', 'BAR-334102', 380.00, 290.00, 150, 'Pure Ceylon black tea leaves packet', 'Beverages'))
        cur.execute("INSERT INTO products (name, sku, unit_price, cost_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ('Munchee Cream Cracker 500g', 'BAR-221088', 320.00, 240.00, 200, 'Crispy family cream crackers, 500g pack', 'Bakery'))
        cur.execute("INSERT INTO products (name, sku, unit_price, cost_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ('White Crystal Sugar 1kg', 'BAR-119045', 260.00, 200.00, 180, 'Refined pure white sugar, 1kg pack', 'Groceries'))
        cur.execute("INSERT INTO products (name, sku, unit_price, cost_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ('Mysore Red Dhal 1kg', 'BAR-443210', 340.00, 260.00, 140, 'Cleaned split red lentils (Parippu), 1kg pack', 'Groceries'))
        cur.execute("INSERT INTO products (name, sku, unit_price, cost_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ('Kotmale Fresh Milk 1L', 'BAR-998124', 420.00, 330.00, 60, 'Pasteurized full cream fresh milk tetra pack', 'Dairy'))
        cur.execute("INSERT INTO products (name, sku, unit_price, cost_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ('Prima Special Flour 1kg', 'BAR-776231', 220.00, 165.00, 95, 'Enriched wheat flour for bakery and cooking', 'Groceries'))

    # Seed sample invoices if empty
    cur.execute("SELECT COUNT(*) FROM invoices")
    if cur.fetchone()[0] == 0:
        cur.execute("SELECT user_id FROM users WHERE username = 'cashier'")
        cashier_row = cur.fetchone()
        cashier_id = cashier_row[0] if cashier_row else None

        cur.execute("""
            INSERT INTO invoices (invoice_number, client_id, invoice_date, due_date, subtotal, tax_rate, tax_amount, grand_total, status, notes, created_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ('INV-2026-0001', 1, '2026-11-10', '2026-11-20', 2600.00, 0.0, 0.00, 2600.00, 'Paid', 'Cash counter POS payment received in full.', cashier_id))
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (1, 'Anchor Milk Powder 400g', 1, 650.00, 650.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (1, 'Keeri Samba Rice 5kg', 1, 1250.00, 1250.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (1, 'Watawala Ceylon Tea 200g', 1, 380.00, 380.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (1, 'Munchee Cream Cracker 500g', 1, 320.00, 320.00)")

        cur.execute("""
            INSERT INTO invoices (invoice_number, client_id, invoice_date, due_date, subtotal, tax_rate, tax_amount, grand_total, status, notes, created_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ('INV-2026-0002', 2, '2026-11-12', '2026-11-26', 1700.00, 0.0, 0.00, 1700.00, 'Unpaid', 'Home grocery delivery order.', cashier_id))
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (2, 'White Crystal Sugar 1kg', 2, 260.00, 520.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (2, 'Mysore Red Dhal 1kg', 1, 340.00, 340.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (2, 'Kotmale Fresh Milk 1L', 2, 420.00, 840.00)")

        cur.execute("""
            INSERT INTO invoices (invoice_number, client_id, invoice_date, due_date, subtotal, tax_rate, tax_amount, grand_total, status, notes, created_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ('INV-2026-0003', 3, '2026-10-15', '2026-10-30', 2380.00, 0.0, 0.00, 2380.00, 'Overdue', 'Monthly store patron account overdue.', cashier_id))
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (3, 'Anchor Milk Powder 400g', 2, 650.00, 1300.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (3, 'Munchee Cream Cracker 500g', 2, 320.00, 640.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (3, 'Prima Special Flour 1kg', 2, 220.00, 440.00)")

        cur.execute("""
            INSERT INTO invoices (invoice_number, client_id, invoice_date, due_date, subtotal, tax_rate, tax_amount, grand_total, status, notes, created_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ('INV-2026-0004', 4, '2026-11-13', '2026-11-27', 1060.00, 0.0, 0.00, 1060.00, 'Unpaid', 'Store customer credit pending end-of-week settlement.', cashier_id))
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (4, 'Kotmale Fresh Milk 1L', 1, 420.00, 420.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (4, 'Watawala Ceylon Tea 200g', 1, 380.00, 380.00)")
        cur.execute("INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total) VALUES (4, 'White Crystal Sugar 1kg', 1, 260.00, 260.00)")

    db.commit()
    db.close()


# Ensure database is initialized & migrated on startup
init_db()


# -----------------------------------------------------------------------------
# 5. Current User Loader, Context Processor & RBAC Decorators
# -----------------------------------------------------------------------------
def get_current_user():
    """Loads the logged-in User object from SQLite (cached per request in `g`)."""
    if hasattr(g, 'current_user'):
        return g.current_user

    uid = session.get('user_id')
    if not uid:
        g.current_user = AnonymousUser()
        return g.current_user

    row = query_db(
        "SELECT user_id, username, email, full_name, role, is_active FROM users WHERE user_id = ?",
        [uid],
        one=True
    )
    if not row:
        session.clear()
        g.current_user = AnonymousUser()
        return g.current_user

    user = User(
        user_id=row['user_id'],
        username=row['username'],
        email=row['email'],
        full_name=row['full_name'],
        role=row['role'],
        is_active=row['is_active']
    )
    # Keep session role synchronized with database
    session['role'] = user.role
    session['full_name'] = user.full_name
    g.current_user = user
    return user


def get_role_dashboard_url(role):
    """Returns the landing dashboard URL for a given role."""
    normalized = (role or '').strip().lower()
    if normalized == 'admin':
        return url_for('admin_dashboard')
    if normalized == 'owner':
        return url_for('owner_dashboard')
    if normalized == 'cashier':
        return url_for('cashier_pos')
    return url_for('login')


@app.context_processor
def inject_globals():
    """Makes `current_user`, `role_home_url`, and store settings available to all templates."""
    user = get_current_user()
    shop_name = 'Invoice Pro'
    shop_address = 'Colombo, Sri Lanka'
    try:
        shop_name = get_setting('shop_name', 'Invoice Pro')
        shop_address = get_setting('shop_address', 'Colombo, Sri Lanka')
    except Exception:
        pass
    return {
        'current_user': user,
        'role_home_url': get_role_dashboard_url(user.role) if user.is_authenticated else url_for('login'),
        'shop_name': shop_name,
        'shop_address': shop_address,
    }


def login_required(f):
    """Protects routes that require an active authenticated user."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_current_user()
        if not user.is_authenticated:
            flash('Please log in first to access the system.', 'warning')
            return redirect(url_for('login'))
        if not user.is_active:
            session.clear()
            flash('Your account has been deactivated. Please contact the Administrator.', 'danger')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function


def role_required(*roles):
    """
    Restricts route access strictly to users whose role is in `roles`.
    Returns HTTP 403 Forbidden with a clean error page when unauthorized.
    """
    allowed = {r.strip().lower() for r in roles}

    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user = get_current_user()
            if not user.is_authenticated:
                flash('Please log in first to access the system.', 'warning')
                return redirect(url_for('login'))
            if not user.is_active:
                session.clear()
                flash('Your account has been deactivated. Please contact the Administrator.', 'danger')
                return redirect(url_for('login'))
            if user.role not in allowed:
                log_activity(
                    'UNAUTHORIZED_ACCESS',
                    f"Blocked '{user.username}' (role={user.role}) from accessing {request.path}",
                    user=user
                )
                flash('Access denied: you do not have permission to view that page.', 'danger')
                return render_template(
                    '403.html',
                    dashboard_url=get_role_dashboard_url(user.role),
                    required_roles=sorted(allowed)
                ), 403
            return f(*args, **kwargs)
        return decorated_function
    return decorator


# -----------------------------------------------------------------------------
# 6. Authentication & Root Redirect Routes (/login, /logout, /)
# -----------------------------------------------------------------------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    """Handles user authentication and role-based dashboard redirection."""
    user = get_current_user()
    if user.is_authenticated and user.is_active:
        return redirect(get_role_dashboard_url(user.role))

    if request.method == 'POST':
        username_input = request.form.get('username', '').strip()
        password_input = request.form.get('password', '')

        row = query_db(
            "SELECT * FROM users WHERE LOWER(username) = ? OR LOWER(email) = ?",
            [username_input.lower(), username_input.lower()],
            one=True
        )

        is_valid = False
        if row and check_password_hash(row['password_hash'], password_input):
            is_valid = True

        if is_valid and row:
            if not row['is_active']:
                log_activity('LOGIN_BLOCKED', f"Deactivated user '{row['username']}' tried to log in.")
                flash('Your account is deactivated. Please contact the Administrator.', 'danger')
                return render_template('login.html')

            role = (row['role'] or 'cashier').strip().lower()
            if role not in ALLOWED_ROLES:
                role = 'cashier'

            session.clear()
            session['user_id'] = row['user_id']
            session['username'] = row['username']
            session['full_name'] = row['full_name']
            session['role'] = role

            # Clear cached anonymous user before logging
            g.pop('current_user', None)
            log_activity('LOGIN_SUCCESS', f"User '{row['username']}' logged in as '{role}'.")
            flash(f"Welcome back, {row['full_name']}!", 'success')
            return redirect(get_role_dashboard_url(role))

        log_activity('LOGIN_FAILED', f"Failed login attempt for username '{username_input}'.")
        flash('Invalid username or password. Please try again.', 'danger')

    return render_template('login.html')


@app.route('/logout')
def logout():
    """Logs the current user out and records the event."""
    user = get_current_user()
    if user.is_authenticated:
        log_activity('LOGOUT', f"User '{user.username}' signed out.", user=user)
    session.clear()
    flash('You have been signed out.', 'info')
    return redirect(url_for('login'))


@app.route('/')
@login_required
def dashboard():
    """Redirects authenticated users to their role-specific landing dashboard."""
    user = get_current_user()
    return redirect(get_role_dashboard_url(user.role))


# -----------------------------------------------------------------------------
# 7. Admin Routes (System Management Only — role == 'admin')
# -----------------------------------------------------------------------------
@app.route('/admin/dashboard')
@login_required
@role_required('admin')
def admin_dashboard():
    """Admin System Overview: users, account status, and recent audit activity."""
    total_users = query_db("SELECT COUNT(*) AS c FROM users", one=True)['c']
    active_users = query_db("SELECT COUNT(*) AS c FROM users WHERE is_active = 1", one=True)['c']
    inactive_users = query_db("SELECT COUNT(*) AS c FROM users WHERE is_active = 0", one=True)['c']
    owner_count = query_db("SELECT COUNT(*) AS c FROM users WHERE role = 'owner'", one=True)['c']
    cashier_count = query_db("SELECT COUNT(*) AS c FROM users WHERE role = 'cashier'", one=True)['c']
    admin_count = query_db("SELECT COUNT(*) AS c FROM users WHERE role = 'admin'", one=True)['c']
    logs_count = query_db("SELECT COUNT(*) AS c FROM audit_logs", one=True)['c']

    recent_logs = query_db(
        "SELECT * FROM audit_logs ORDER BY log_id DESC LIMIT 10"
    )
    recent_users = query_db(
        "SELECT user_id, username, email, full_name, role, is_active, created_at FROM users ORDER BY user_id DESC LIMIT 6"
    )

    stats = {
        'total_users': total_users,
        'active_users': active_users,
        'inactive_users': inactive_users,
        'owner_count': owner_count,
        'cashier_count': cashier_count,
        'admin_count': admin_count,
        'logs_count': logs_count,
    }
    return render_template('admin/dashboard.html', stats=stats, recent_logs=recent_logs, recent_users=recent_users, page='admin_dashboard')


@app.route('/admin/users')
@login_required
@role_required('admin')
def admin_users():
    """Admin User Management list."""
    users_list = query_db(
        "SELECT user_id, username, email, full_name, role, is_active, created_at FROM users ORDER BY user_id ASC"
    )
    return render_template('admin/users.html', users=users_list, page='admin_users')


@app.route('/admin/users/create', methods=['POST'])
@login_required
@role_required('admin')
def admin_user_create():
    """Creates a new owner or cashier user account."""
    username = request.form.get('username', '').strip().lower()
    email = request.form.get('email', '').strip().lower()
    full_name = request.form.get('full_name', '').strip()
    role = request.form.get('role', 'cashier').strip().lower()
    password = request.form.get('password', '')

    if role not in ('owner', 'cashier'):
        flash("New accounts may only be assigned the 'owner' or 'cashier' role.", 'warning')
        return redirect(url_for('admin_users'))

    if not username or not email or not full_name or len(password) < 4:
        flash('All fields are required and password must be at least 4 characters.', 'warning')
        return redirect(url_for('admin_users'))

    existing = query_db(
        "SELECT user_id FROM users WHERE LOWER(username) = ? OR LOWER(email) = ?",
        (username, email),
        one=True
    )
    if existing:
        flash('A user with that username or email already exists.', 'danger')
        return redirect(url_for('admin_users'))

    execute_db(
        """
        INSERT INTO users (username, email, password_hash, full_name, role, is_active)
        VALUES (?, ?, ?, ?, ?, 1)
        """,
        (username, email, generate_password_hash(password), full_name, role)
    )
    log_activity('USER_CREATED', f"Created user '{username}' with role '{role}'.")
    flash(f"User '{username}' ({role}) created successfully!", 'success')
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<int:user_id>/edit', methods=['POST'])
@login_required
@role_required('admin')
def admin_user_edit(user_id):
    """Updates user details and role."""
    target = query_db("SELECT * FROM users WHERE user_id = ?", [user_id], one=True)
    if not target:
        flash('User not found.', 'danger')
        return redirect(url_for('admin_users'))

    username = request.form.get('username', '').strip().lower()
    email = request.form.get('email', '').strip().lower()
    full_name = request.form.get('full_name', '').strip()
    role = request.form.get('role', target['role']).strip().lower()

    if role not in ALLOWED_ROLES:
        flash('Invalid role selected.', 'warning')
        return redirect(url_for('admin_users'))

    if user_id == get_current_user().user_id and role != 'admin':
        flash('You cannot remove your own admin role while logged in.', 'danger')
        return redirect(url_for('admin_users'))

    if not username or not email or not full_name:
        flash('Username, email, and full name are required.', 'warning')
        return redirect(url_for('admin_users'))

    conflict = query_db(
        "SELECT user_id FROM users WHERE (LOWER(username) = ? OR LOWER(email) = ?) AND user_id != ?",
        (username, email, user_id),
        one=True
    )
    if conflict:
        flash('Another user already uses that username or email.', 'danger')
        return redirect(url_for('admin_users'))

    execute_db(
        "UPDATE users SET username = ?, email = ?, full_name = ?, role = ? WHERE user_id = ?",
        (username, email, full_name, role, user_id)
    )
    log_activity('USER_UPDATED', f"Updated user #{user_id} ('{username}', role='{role}').")
    flash(f"User '{username}' updated successfully!", 'success')
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<int:user_id>/toggle-status', methods=['POST'])
@login_required
@role_required('admin')
def admin_user_toggle_status(user_id):
    """Activates or deactivates a user account."""
    target = query_db("SELECT * FROM users WHERE user_id = ?", [user_id], one=True)
    if not target:
        flash('User not found.', 'danger')
        return redirect(url_for('admin_users'))

    if user_id == get_current_user().user_id:
        flash('You cannot deactivate your own active admin account.', 'danger')
        return redirect(url_for('admin_users'))

    new_status = 0 if target['is_active'] else 1
    execute_db("UPDATE users SET is_active = ? WHERE user_id = ?", (new_status, user_id))
    state_label = 'activated' if new_status else 'deactivated'
    log_activity('USER_STATUS_CHANGED', f"User '{target['username']}' {state_label}.")
    flash(f"User '{target['username']}' has been {state_label}.", 'info')
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<int:user_id>/reset-password', methods=['POST'])
@login_required
@role_required('admin')
def admin_user_reset_password(user_id):
    """Resets a user's password."""
    target = query_db("SELECT * FROM users WHERE user_id = ?", [user_id], one=True)
    if not target:
        flash('User not found.', 'danger')
        return redirect(url_for('admin_users'))

    new_password = request.form.get('new_password', '')
    if len(new_password) < 4:
        flash('New password must be at least 4 characters.', 'warning')
        return redirect(url_for('admin_users'))

    execute_db(
        "UPDATE users SET password_hash = ? WHERE user_id = ?",
        (generate_password_hash(new_password), user_id)
    )
    log_activity('PASSWORD_RESET', f"Admin reset password for user '{target['username']}'.")
    flash(f"Password reset successfully for '{target['username']}'.", 'success')
    return redirect(url_for('admin_users'))


@app.route('/admin/settings', methods=['GET', 'POST'])
@login_required
@role_required('admin')
def admin_settings():
    """System-level configuration management for Admin."""
    if request.method == 'POST':
        allowed_keys = ['shop_name', 'shop_address', 'currency_symbol', 'low_stock_threshold', 'default_due_days']
        for key in allowed_keys:
            val = request.form.get(key, '').strip()
            if val:
                execute_db(
                    """
                    UPDATE system_settings
                    SET setting_value = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE setting_key = ?
                    """,
                    (val, key)
                )
        log_activity('SETTINGS_UPDATED', 'System configuration settings updated by Admin.')
        flash('System settings saved successfully.', 'success')
        return redirect(url_for('admin_settings'))

    settings_rows = query_db("SELECT * FROM system_settings ORDER BY setting_key ASC")
    return render_template('admin/settings.html', settings=settings_rows, page='admin_settings')


@app.route('/admin/logs')
@login_required
@role_required('admin')
def admin_logs():
    """System activity and security audit logs view."""
    role_filter = request.args.get('role', '').strip().lower()
    search = request.args.get('search', '').strip()

    sql = "SELECT * FROM audit_logs WHERE 1=1"
    params = []
    if role_filter:
        sql += " AND LOWER(role) = ?"
        params.append(role_filter)
    if search:
        sql += " AND (action LIKE ? OR details LIKE ? OR username LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%", f"%{search}%"])

    sql += " ORDER BY log_id DESC LIMIT 200"
    logs = query_db(sql, params)
    return render_template('admin/logs.html', logs=logs, role_filter=role_filter, search_query=search, page='admin_logs')


# -----------------------------------------------------------------------------
# 8. Shop Owner Dashboard & Business Management (role == 'owner')
# -----------------------------------------------------------------------------
@app.route('/owner/dashboard')
@login_required
@role_required('owner')
def owner_dashboard():
    """Owner Business Overview: daily/monthly revenue, dues, low-stock alerts, charts."""
    today_str = date.today().strftime('%Y-%m-%d')
    month_prefix = date.today().strftime('%Y-%m')
    threshold = int(get_setting('low_stock_threshold', '15') or 15)

    daily_rev = float(query_db(
        "SELECT COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status = 'Paid' AND invoice_date = ?",
        [today_str], one=True
    )['total'])
    monthly_rev = float(query_db(
        "SELECT COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status = 'Paid' AND invoice_date LIKE ?",
        [f"{month_prefix}%"], one=True
    )['total'])
    sales_amount = float(query_db(
        "SELECT COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status = 'Paid'",
        one=True
    )['total'])
    due_amount = float(query_db(
        "SELECT COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status IN ('Unpaid', 'Overdue')",
        one=True
    )['total'])
    total_invoices = int(query_db("SELECT COUNT(*) AS c FROM invoices WHERE status != 'Void'", one=True)['c'])
    total_products = int(query_db("SELECT COUNT(*) AS c FROM products", one=True)['c'])

    low_stock_products = query_db(
        "SELECT * FROM products WHERE stock <= ? ORDER BY stock ASC, name ASC",
        [threshold]
    )

    chart_data = {
        'paid': int(query_db("SELECT COUNT(*) AS c FROM invoices WHERE status = 'Paid'", one=True)['c']),
        'unpaid': int(query_db("SELECT COUNT(*) AS c FROM invoices WHERE status IN ('Unpaid', 'Sent', 'Draft', 'Pending')", one=True)['c']),
        'overdue': int(query_db("SELECT COUNT(*) AS c FROM invoices WHERE status = 'Overdue'", one=True)['c']),
        'void': int(query_db("SELECT COUNT(*) AS c FROM invoices WHERE status IN ('Void', 'Cancelled')", one=True)['c']),
    }

    recent_invoices = query_db("""
        SELECT i.*, c.name AS customer_name
        FROM invoices i
        JOIN customers c ON i.client_id = c.customer_id
        ORDER BY i.invoice_id DESC
        LIMIT 8
    """)

    stats = {
        'daily_revenue': daily_rev,
        'monthly_revenue': monthly_rev,
        'sales_amount': sales_amount,
        'due_amount': due_amount,
        'total_invoices': total_invoices,
        'total_products': total_products,
        'low_stock_count': len(low_stock_products),
        'low_stock_threshold': threshold,
    }
    return render_template(
        'owner/dashboard.html',
        stats=stats,
        low_stock_products=low_stock_products,
        chart_data=chart_data,
        recent_invoices=recent_invoices,
        page='owner_dashboard'
    )


# -----------------------------------------------------------------------------
# 9. Cashier POS, Product Lookup & Personal Shift Summary (role == 'cashier')
# -----------------------------------------------------------------------------
def _generate_next_invoice_number():
    year = date.today().year
    last_row = query_db("SELECT invoice_id FROM invoices ORDER BY invoice_id DESC LIMIT 1", one=True)
    next_seq = (last_row['invoice_id'] + 1) if last_row else 1
    candidate = f"INV-{year}-{next_seq:04d}"
    while query_db("SELECT invoice_id FROM invoices WHERE invoice_number = ?", [candidate], one=True):
        next_seq += 1
        candidate = f"INV-{year}-{next_seq:04d}"
    return candidate


def _process_pos_checkout():
    """Shared server-side checkout logic for Cashier POS."""
    user = get_current_user()
    client_id = request.form.get('client_id', '').strip()
    new_customer_name = request.form.get('new_customer_name', '').strip()
    new_customer_phone = request.form.get('new_customer_phone', '').strip()
    invoice_number = request.form.get('invoice_number', '').strip() or _generate_next_invoice_number()
    invoice_date = request.form.get('invoice_date') or date.today().strftime('%Y-%m-%d')
    default_due_days = int(get_setting('default_due_days', '14') or 14)
    due_date = request.form.get('due_date') or (date.today() + timedelta(days=default_due_days)).strftime('%Y-%m-%d')
    status = request.form.get('status', 'Paid').strip()
    if status not in ('Paid', 'Unpaid'):
        status = 'Paid'
    discount_rate = float(request.form.get('discount_rate', 0.0) or 0.0)
    discount_rate = max(0.0, min(100.0, discount_rate))
    notes = request.form.get('notes', '').strip()

    # Resolve or create customer if walk-in details entered
    if (not client_id or client_id == '__new__') and new_customer_name:
        email_slug = ''.join(ch for ch in new_customer_name.lower() if ch.isalnum()) or 'walkin'
        cust_email = f"{email_slug}@walkin.invoicepro.lk"
        client_id = execute_db(
            "INSERT INTO customers (name, email, phone, city, country) VALUES (?, ?, ?, ?, ?)",
            (new_customer_name, cust_email, new_customer_phone, 'Local', 'Sri Lanka')
        )
    elif not client_id or client_id == '__new__':
        flash('Please select a customer or enter customer name & phone.', 'warning')
        return redirect(url_for('cashier_pos'))

    # Parse submitted line items and enforce authoritative DB prices (Cashier cannot alter prices!)
    item_names = request.form.getlist('item_name[]')
    quantities = request.form.getlist('quantity[]')

    aggregated = {}
    ordered_names = []
    for i, raw_name in enumerate(item_names):
        name = raw_name.strip()
        if not name:
            continue
        try:
            qty = float(quantities[i] or 0)
        except (ValueError, IndexError):
            qty = 0
        if qty <= 0:
            flash(f"Quantity for '{name}' must be greater than zero.", 'warning')
            return redirect(url_for('cashier_pos'))
        if name not in aggregated:
            aggregated[name] = 0.0
            ordered_names.append(name)
        aggregated[name] += qty

    if not aggregated:
        flash('Please add at least one product to the cart.', 'warning')
        return redirect(url_for('cashier_pos'))

    # Validate stock & fetch authoritative unit_price BEFORE writing invoice
    parsed_items = []
    subtotal = 0.0
    for name in ordered_names:
        qty = aggregated[name]
        prod = query_db("SELECT product_id, name, unit_price, stock FROM products WHERE name = ?", [name], one=True)
        if not prod:
            flash(f"Product '{name}' not found in catalog.", 'danger')
            return redirect(url_for('cashier_pos'))
        if prod['stock'] < qty:
            flash(f"Insufficient stock for '{name}'. Available: {prod['stock']}, requested: {int(qty)}.", 'warning')
            return redirect(url_for('cashier_pos'))
        unit_price = float(prod['unit_price'])
        line_total = round(qty * unit_price, 2)
        subtotal += line_total
        parsed_items.append((prod['name'], qty, unit_price, line_total))

    subtotal = round(subtotal, 2)
    discount_amount = round(subtotal * (discount_rate / 100.0), 2)
    grand_total = max(0.0, round(subtotal - discount_amount, 2))

    # Ensure unique invoice number
    if query_db("SELECT invoice_id FROM invoices WHERE invoice_number = ?", [invoice_number], one=True):
        invoice_number = _generate_next_invoice_number()

    new_id = execute_db("""
        INSERT INTO invoices (
            invoice_number, client_id, invoice_date, due_date,
            subtotal, discount_rate, discount_amount, tax_rate, tax_amount,
            grand_total, status, notes, created_by
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, 0.0, 0.0, ?, ?, ?, ?)
    """, (
        invoice_number, client_id, invoice_date, due_date,
        subtotal, discount_rate, discount_amount,
        grand_total, status, notes, user.user_id
    ))

    for name, qty, price, line_total in parsed_items:
        execute_db("""
            INSERT INTO invoice_items (invoice_id, item_name, quantity, unit_price, total)
            VALUES (?, ?, ?, ?, ?)
        """, (new_id, name, qty, price, line_total))
        execute_db("UPDATE products SET stock = stock - ? WHERE name = ?", (qty, name))

    log_activity('POS_BILL_CREATED', f"Cashier '{user.username}' created bill {invoice_number} (Rs. {grand_total:.2f}, {status}).")
    flash(f"Customer Bill {invoice_number} generated successfully!", 'success')
    return redirect(url_for('invoice_view', invoice_id=new_id))


@app.route('/cashier/pos', methods=['GET', 'POST'])
@login_required
@role_required('cashier')
def cashier_pos():
    """Cashier Point of Sale (POS) Billing Interface."""
    if request.method == 'POST':
        return _process_pos_checkout()

    customers = query_db("SELECT * FROM customers ORDER BY name ASC")
    products = query_db("SELECT * FROM products ORDER BY name ASC")
    next_invoice_number = _generate_next_invoice_number()
    today_date = date.today().strftime('%Y-%m-%d')
    due_days = int(get_setting('default_due_days', '14') or 14)
    default_due_date = (date.today() + timedelta(days=due_days)).strftime('%Y-%m-%d')

    return render_template(
        'cashier/pos.html',
        customers=customers,
        products=products,
        next_invoice_number=next_invoice_number,
        today_date=today_date,
        due_date=default_due_date,
        page='cashier_pos'
    )


@app.route('/cashier/products')
@login_required
@role_required('cashier')
def cashier_products():
    """Cashier Read-Only Product Lookup (prices and available stock only)."""
    search = request.args.get('search', '').strip()
    if search:
        all_products = query_db(
            "SELECT product_id, name, sku, unit_price, stock, description, category FROM products WHERE name LIKE ? OR sku LIKE ? OR category LIKE ? ORDER BY name ASC",
            [f"%{search}%", f"%{search}%", f"%{search}%"]
        )
    else:
        all_products = query_db(
            "SELECT product_id, name, sku, unit_price, stock, description, category FROM products ORDER BY name ASC"
        )
    return render_template('products.html', products=all_products, search_query=search, page='cashier_products')


@app.route('/cashier/shift')
@login_required
@role_required('cashier')
def cashier_shift():
    """Cashier Personal Shift Summary: only invoices created by this cashier today."""
    user = get_current_user()
    today_str = date.today().strftime('%Y-%m-%d')

    shift_invoices = query_db("""
        SELECT i.*, c.name AS customer_name, c.phone AS customer_phone
        FROM invoices i
        JOIN customers c ON i.client_id = c.customer_id
        WHERE i.created_by = ? AND i.invoice_date = ?
        ORDER BY i.invoice_id DESC
    """, (user.user_id, today_str))

    paid_total = sum(float(inv['grand_total']) for inv in shift_invoices if inv['status'] == 'Paid')
    unpaid_total = sum(float(inv['grand_total']) for inv in shift_invoices if inv['status'] in ('Unpaid', 'Overdue'))
    bill_count = len([inv for inv in shift_invoices if inv['status'] not in ('Void', 'Cancelled')])

    summary = {
        'today_date': today_str,
        'bill_count': bill_count,
        'paid_total': paid_total,
        'unpaid_total': unpaid_total,
        'total_billed': paid_total + unpaid_total,
    }
    return render_template('cashier/shift.html', invoices=shift_invoices, summary=summary, page='cashier_shift')


# -----------------------------------------------------------------------------
# 10. Invoices Routes (Role-Separated)
# -----------------------------------------------------------------------------
@app.route('/invoices')
@login_required
@role_required('owner')
def invoices():
    """Owner Invoice Management: lists all bills with status filters & search."""
    status_filter = request.args.get('status', '').strip()
    search = request.args.get('search', '').strip()

    sql = """
        SELECT i.*, c.name AS customer_name, c.email AS customer_email, u.username AS cashier_username
        FROM invoices i
        JOIN customers c ON i.client_id = c.customer_id
        LEFT JOIN users u ON i.created_by = u.user_id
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
@role_required('cashier')
def invoice_create():
    """POS billing route restricted strictly to Cashier."""
    if request.method == 'POST':
        return _process_pos_checkout()
    return redirect(url_for('cashier_pos'))


@app.route('/invoices/<int:invoice_id>')
@login_required
@role_required('owner', 'cashier')
def invoice_view(invoice_id):
    """
    Printable receipt/invoice view.
    - Shop Owner can view any invoice.
    - Cashier can ONLY view invoices created by themselves on the current day.
    """
    user = get_current_user()
    invoice = query_db("""
        SELECT i.*, i.invoice_id AS id, c.name AS customer_name, c.email AS customer_email,
               c.phone AS customer_phone, c.address AS customer_address
        FROM invoices i
        JOIN customers c ON i.client_id = c.customer_id
        WHERE i.invoice_id = ?
    """, [invoice_id], one=True)

    if not invoice:
        flash('Invoice not found.', 'danger')
        return redirect(get_role_dashboard_url(user.role))

    if user.role == 'cashier':
        today_str = date.today().strftime('%Y-%m-%d')
        if invoice['created_by'] != user.user_id or invoice['invoice_date'] != today_str:
            log_activity('UNAUTHORIZED_INVOICE_VIEW', f"Cashier '{user.username}' attempted to view invoice #{invoice_id}.")
            flash('Access denied: you can only view bills you generated today.', 'danger')
            return render_template('403.html', dashboard_url=get_role_dashboard_url(user.role)), 403

    items = query_db("SELECT * FROM invoice_items WHERE invoice_id = ?", [invoice_id])
    return render_template(
        'invoice_view.html',
        invoice=invoice,
        items=items,
        page='cashier_shift' if user.role == 'cashier' else 'invoices'
    )


@app.route('/send_reminder/<int:invoice_id>', endpoint='send_reminder')
@app.route('/invoices/<int:invoice_id>/reminder', endpoint='invoice_reminder')
@login_required
@role_required('owner')
def send_reminder(invoice_id):
    """Owner-only: Sends/logs a payment reminder for an Unpaid or Overdue bill."""
    invoice = query_db("""
        SELECT i.*, i.invoice_id AS id, c.name AS customer_name, c.email AS customer_email, c.phone AS customer_phone
        FROM invoices i
        JOIN customers c ON i.client_id = c.customer_id
        WHERE i.invoice_id = ?
    """, [invoice_id], one=True)

    if not invoice:
        flash('Invoice not found.', 'danger')
        return redirect(url_for('invoices'))

    if invoice['status'] not in ['Unpaid', 'Overdue']:
        flash("Payment reminders can only be sent for Unpaid or Overdue invoices.", 'warning')
        return redirect(url_for('invoice_view', invoice_id=invoice_id))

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

    log_activity('REMINDER_SENT', f"Sent payment reminder for {invoice['invoice_number']} to {invoice['customer_name']}.")
    flash("Payment reminder sent successfully to the customer!", "success")
    return redirect(url_for('invoice_view', invoice_id=invoice_id))


@app.route('/invoices/<int:invoice_id>/status/<status>')
@login_required
@role_required('owner')
def invoice_status(invoice_id, status):
    """Owner-only: Quick status update helper (Paid, Unpaid, Overdue)."""
    if status in ['Paid', 'Unpaid', 'Overdue']:
        inv = query_db("SELECT invoice_number, status FROM invoices WHERE invoice_id = ?", [invoice_id], one=True)
        if inv and inv['status'] not in ('Void', 'Cancelled'):
            execute_db("UPDATE invoices SET status = ? WHERE invoice_id = ?", (status, invoice_id))
            log_activity('INVOICE_STATUS_UPDATED', f"Changed {inv['invoice_number']} status from '{inv['status']}' to '{status}'.")
            flash(f"Bill status updated to '{status}'.", 'success')
        elif inv:
            flash('Voided bills cannot change payment status.', 'warning')
    return redirect(request.referrer or url_for('invoices'))


@app.route('/invoices/<int:invoice_id>/void', methods=['POST'])
@login_required
@role_required('owner')
def invoice_void(invoice_id):
    """Owner-only: Voids/cancels a bill and restores its deducted product stock."""
    inv = query_db("SELECT * FROM invoices WHERE invoice_id = ?", [invoice_id], one=True)
    if not inv:
        flash('Invoice not found.', 'danger')
        return redirect(url_for('invoices'))

    if inv['status'] in ('Void', 'Cancelled'):
        flash(f"Bill {inv['invoice_number']} is already voided.", 'warning')
        return redirect(request.referrer or url_for('invoices'))

    items = query_db("SELECT item_name, quantity FROM invoice_items WHERE invoice_id = ?", [invoice_id])
    for item in items:
        execute_db("UPDATE products SET stock = stock + ? WHERE name = ?", (item['quantity'], item['item_name']))

    execute_db("UPDATE invoices SET status = 'Void' WHERE invoice_id = ?", [invoice_id])
    log_activity('INVOICE_VOIDED', f"Voided bill {inv['invoice_number']} (Rs. {inv['grand_total']:.2f}) and restored stock.")
    flash(f"Bill {inv['invoice_number']} has been voided and item stock restored.", 'info')
    return redirect(request.referrer or url_for('invoices'))


@app.route('/invoices/<int:invoice_id>/delete')
@login_required
@role_required('owner')
def invoice_delete(invoice_id):
    """Owner-only: Deletes an invoice."""
    inv = query_db("SELECT invoice_number FROM invoices WHERE invoice_id = ?", [invoice_id], one=True)
    execute_db("DELETE FROM invoices WHERE invoice_id = ?", [invoice_id])
    if inv:
        log_activity('INVOICE_DELETED', f"Deleted bill {inv['invoice_number']}.")
    flash('Customer bill deleted successfully.', 'info')
    return redirect(url_for('invoices'))


# -----------------------------------------------------------------------------
# 11. Products / Inventory Routes
# -----------------------------------------------------------------------------
@app.route('/products')
@login_required
@role_required('owner', 'cashier')
def products():
    """
    Products view:
    - Shop Owner sees full Inventory CRUD (add, edit, delete, cost prices).
    - Cashier sees Read-Only Product Lookup (prices & stock only, no edit/delete).
    """
    search = request.args.get('search', '').strip()
    if search:
        all_products = query_db(
            "SELECT * FROM products WHERE name LIKE ? OR sku LIKE ? OR category LIKE ? ORDER BY name ASC",
            [f"%{search}%", f"%{search}%", f"%{search}%"]
        )
    else:
        all_products = query_db("SELECT * FROM products ORDER BY name ASC")
    user = get_current_user()
    active_page = 'cashier_products' if user.role == 'cashier' else 'products'
    return render_template('products.html', products=all_products, search_query=search, page=active_page)


@app.route('/products/add', methods=['POST'])
@login_required
@role_required('owner')
def product_add():
    """Owner-only: Adds a new product to inventory."""
    name = request.form.get('name', '').strip()
    sku = request.form.get('sku', '').strip()
    price = float(request.form.get('unit_price', 0.0) or 0.0)
    cost_price = float(request.form.get('cost_price', 0.0) or 0.0)
    stock = int(request.form.get('stock', 0) or 0)
    desc = request.form.get('description', '').strip()
    category = request.form.get('category', 'General').strip()

    if name:
        execute_db(
            "INSERT INTO products (name, sku, unit_price, cost_price, stock, description, category) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (name, sku, price, cost_price, stock, desc, category)
        )
        log_activity('PRODUCT_ADDED', f"Added product '{name}' (Price: Rs. {price:.2f}, Stock: {stock}).")
        flash(f"Product '{name}' added successfully!", 'success')
    return redirect(url_for('products'))


@app.route('/products/<int:product_id>/edit', methods=['POST'])
@login_required
@role_required('owner')
def product_edit(product_id):
    """Owner-only: Updates an existing product's details."""
    name = request.form.get('name', '').strip()
    sku = request.form.get('sku', '').strip()
    price = float(request.form.get('unit_price', 0.0) or 0.0)
    cost_price = float(request.form.get('cost_price', 0.0) or 0.0)
    stock = int(request.form.get('stock', 0) or 0)
    desc = request.form.get('description', '').strip()
    category = request.form.get('category', 'General').strip()

    if name:
        execute_db(
            "UPDATE products SET name=?, sku=?, unit_price=?, cost_price=?, stock=?, description=?, category=? WHERE product_id=?",
            (name, sku, price, cost_price, stock, desc, category, product_id)
        )
        log_activity('PRODUCT_UPDATED', f"Updated product #{product_id} '{name}' (Price: Rs. {price:.2f}, Stock: {stock}).")
        flash(f"Product '{name}' updated successfully!", 'success')
    else:
        flash('Product name is required.', 'warning')
    return redirect(url_for('products'))


@app.route('/products/<int:product_id>/delete')
@login_required
@role_required('owner')
def product_delete(product_id):
    """Owner-only: Deletes a product from the catalog."""
    prod = query_db("SELECT name FROM products WHERE product_id = ?", [product_id], one=True)
    execute_db("DELETE FROM products WHERE product_id = ?", [product_id])
    if prod:
        log_activity('PRODUCT_DELETED', f"Deleted product '{prod['name']}'.")
    flash('Product removed.', 'info')
    return redirect(url_for('products'))


# -----------------------------------------------------------------------------
# 12. Customers Routes (Owner Only)
# -----------------------------------------------------------------------------
@app.route('/customers')
@login_required
@role_required('owner')
def customers():
    """Owner-only: Displays all registered customers."""
    all_customers = query_db("SELECT * FROM customers ORDER BY name ASC")
    return render_template('customers.html', customers=all_customers, page='customers')


@app.route('/customers/add', methods=['POST'])
@login_required
@role_required('owner')
def customer_add():
    """Owner-only: Registers a new customer."""
    name = request.form.get('name', '').strip()
    email = request.form.get('email', '').strip()
    phone = request.form.get('phone', '').strip()
    city = request.form.get('city', '').strip()
    country = request.form.get('country', '').strip()
    address = request.form.get('address', '').strip()

    if name and email:
        execute_db("INSERT INTO customers (name, email, phone, city, country, address) VALUES (?, ?, ?, ?, ?, ?)",
                   (name, email, phone, city, country, address))
        log_activity('CUSTOMER_ADDED', f"Registered customer '{name}'.")
        flash(f"Customer '{name}' registered successfully!", 'success')
    return redirect(url_for('customers'))


@app.route('/customers/<int:customer_id>/edit', methods=['POST'])
@login_required
@role_required('owner')
def customer_edit(customer_id):
    """Owner-only: Updates an existing customer's details."""
    name = request.form.get('name', '').strip()
    email = request.form.get('email', '').strip()
    phone = request.form.get('phone', '').strip()
    city = request.form.get('city', '').strip()
    country = request.form.get('country', '').strip()
    address = request.form.get('address', '').strip()

    if name and email:
        execute_db(
            "UPDATE customers SET name=?, email=?, phone=?, city=?, country=?, address=? WHERE customer_id=?",
            (name, email, phone, city, country, address, customer_id)
        )
        log_activity('CUSTOMER_UPDATED', f"Updated customer #{customer_id} '{name}'.")
        flash(f"Customer '{name}' updated successfully!", 'success')
    else:
        flash('Name and email are required.', 'warning')
    return redirect(url_for('customers'))


@app.route('/customers/<int:customer_id>/delete')
@login_required
@role_required('owner')
def customer_delete(customer_id):
    """Owner-only: Deletes a customer if they do not have linked invoices."""
    linked = query_db("SELECT COUNT(*) AS count FROM invoices WHERE client_id = ?", [customer_id], one=True)
    if linked and linked['count'] > 0:
        flash('Cannot delete this customer because they have existing invoices.', 'danger')
    else:
        execute_db("DELETE FROM customers WHERE customer_id = ?", [customer_id])
        log_activity('CUSTOMER_DELETED', f"Deleted customer #{customer_id}.")
        flash('Customer removed.', 'info')
    return redirect(url_for('customers'))


# -----------------------------------------------------------------------------
# 13. Financial Reports & Profit/Loss Analytics (Owner Only)
# -----------------------------------------------------------------------------
@app.route('/reports/financial')
@login_required
@role_required('owner')
def financial_report():
    """Owner-only: Financial report with sales, dues, voided bills, COGS, and gross profit."""
    paid_row = query_db("SELECT COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status = 'Paid'", one=True)
    pending_row = query_db("SELECT COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status IN ('Sent', 'Pending', 'Unpaid', 'Draft')", one=True)
    overdue_row = query_db("SELECT COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status = 'Overdue'", one=True)
    void_row = query_db("SELECT COALESCE(SUM(grand_total), 0) AS total FROM invoices WHERE status IN ('Void', 'Cancelled')", one=True)

    # Calculate COGS across Paid invoices by matching invoice_items to products.cost_price
    cogs_row = query_db("""
        SELECT COALESCE(SUM(ii.quantity * COALESCE(p.cost_price, 0)), 0) AS total_cost
        FROM invoice_items ii
        JOIN invoices i ON ii.invoice_id = i.invoice_id
        LEFT JOIN products p ON ii.item_name = p.name
        WHERE i.status = 'Paid'
    """, one=True)

    total_sales = float(paid_row['total'])
    pending_amount = float(pending_row['total'])
    overdue_amount = float(overdue_row['total'])
    voided_amount = float(void_row['total'])
    total_cogs = float(cogs_row['total_cost'])
    gross_profit = round(total_sales - total_cogs, 2)

    all_invoices = query_db("""
        SELECT i.invoice_id, i.invoice_number, i.invoice_date, i.due_date,
               i.subtotal, i.discount_amount, i.grand_total, i.status,
               c.name AS customer_name, u.username AS cashier_username
        FROM invoices i
        JOIN customers c ON i.client_id = c.customer_id
        LEFT JOIN users u ON i.created_by = u.user_id
        ORDER BY i.invoice_id DESC
    """)

    return render_template(
        'reports/financial.html',
        total_sales=total_sales,
        pending_amount=pending_amount,
        overdue_amount=overdue_amount,
        voided_amount=voided_amount,
        total_cogs=total_cogs,
        gross_profit=gross_profit,
        all_invoices=all_invoices,
        page='reports'
    )


@app.route('/reports/financial/export')
@login_required
@role_required('owner')
def financial_report_export():
    """Owner-only: Exports financial sales history as a downloadable CSV."""
    rows = query_db("""
        SELECT i.invoice_number, c.name AS customer_name, i.invoice_date, i.due_date,
               i.subtotal, i.discount_amount, i.grand_total, i.status
        FROM invoices i
        JOIN customers c ON i.client_id = c.customer_id
        ORDER BY i.invoice_id DESC
    """)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Bill #', 'Customer', 'Bill Date', 'Due Date', 'Subtotal (Rs.)', 'Discount (Rs.)', 'Grand Total (Rs.)', 'Status'])
    for r in rows:
        writer.writerow([
            r['invoice_number'], r['customer_name'], r['invoice_date'], r['due_date'],
            f"{r['subtotal']:.2f}", f"{(r['discount_amount'] or 0):.2f}", f"{r['grand_total']:.2f}", r['status']
        ])
    log_activity('FINANCIAL_REPORT_EXPORTED', 'Owner exported financial report CSV.')
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=invoice_pro_financial_report.csv'}
    )


# -----------------------------------------------------------------------------
# 14. Error Handlers
# -----------------------------------------------------------------------------
@app.errorhandler(403)
def forbidden_error(e):
    user = get_current_user()
    dash_url = get_role_dashboard_url(user.role) if user.is_authenticated else url_for('login')
    return render_template('403.html', dashboard_url=dash_url), 403


# -----------------------------------------------------------------------------
# 15. Application Entry Point
# -----------------------------------------------------------------------------
if __name__ == '__main__':
    init_db()
    print("=======================================================")
    print("  Invoice Pro - RBAC Retail Billing System             ")
    print("  Access in browser: http://127.0.0.1:5000             ")
    print("  Default Accounts:                                    ")
    print("    Admin   : admin / admin123                         ")
    print("    Owner   : owner / owner123                         ")
    print("    Cashier : cashier / cashier123                     ")
    print("=======================================================")
    app.run(debug=True, port=5000)
