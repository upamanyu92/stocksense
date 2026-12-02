"""
Create the initial admin user.

Usage:
    ADMIN_PASSWORD='choose-a-strong-one' python scripts/create_admin.py
    python scripts/create_admin.py          # prompts for the password

ADMIN_USERNAME and ADMIN_EMAIL are optional. The password is never printed.
"""
import getpass
import os
import sys

from app.services.auth_service import User


def create_default_user():
    """Create the admin user if it doesn't exist."""
    username = os.environ.get("ADMIN_USERNAME", "admin")
    email = os.environ.get("ADMIN_EMAIL", "admin@stocksense.local")
    password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
    if len(password) < 12:
        sys.exit("Password must be at least 12 characters.")

    if User.get_by_username(username):
        print(f"User '{username}' already exists.")
        return

    user = User.create_admin_user(username, password, email)
    if user:
        print(f"Admin user '{username}' created ({email}).")
    else:
        sys.exit("Failed to create admin user.")


if __name__ == "__main__":
    create_default_user()
