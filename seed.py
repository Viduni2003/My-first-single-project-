#!/usr/bin/env python3
"""
Database Seed Script for Invoice Pro (RBAC Edition).
Initializes the schema and ensures default 'admin', 'owner', and 'cashier' accounts exist.
"""

from app import app, init_db, query_db

if __name__ == '__main__':
    init_db()
    with app.app_context():
        users = query_db("SELECT user_id, username, email, full_name, role, is_active FROM users ORDER BY user_id ASC")
        print("Database initialized and seeded successfully!")
        print("Available accounts:")
        for u in users:
            status = "Active" if u['is_active'] else "Inactive"
            print(f"  - [{u['role']}] {u['username']} ({u['email']}) - {status}")
