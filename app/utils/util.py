import sqlite3
from app.config_settings import Config

def get_db_connection() -> sqlite3.Connection:
    Config.ensure_directories()
    conn = sqlite3.connect(Config.DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn
