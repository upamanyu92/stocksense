from typing import List, Dict, Any, Optional
from app.db.session_manager import get_session_manager

ALERT_TABLE_SCHEMA = {
    'id': 'INTEGER PRIMARY KEY AUTOINCREMENT',
}


def list_alerts(symbol: Optional[str] = None) -> List[Dict[str, Any]]:
    db = get_session_manager()
    if symbol:
        return db.fetch_all('SELECT * FROM alerts WHERE symbol = ?', (symbol,))
    return db.fetch_all('SELECT * FROM alerts')


def insert_notification(alert_id: Optional[int], user_id: Optional[int], symbol: str, message: str, meta: Optional[str] = None) -> int:
    db = get_session_manager()
    sql = '''INSERT INTO notifications (alert_id, user_id, symbol, message, meta, sent) VALUES (?, ?, ?, ?, ?, 0)'''
    db.insert(sql, (alert_id, user_id, symbol, message, meta))
    row = db.fetch_one('SELECT last_insert_rowid() AS id')
    return row['id'] if row else -1


def list_notifications(sent: Optional[int] = None) -> List[Dict[str, Any]]:
    db = get_session_manager()
    if sent is None:
        return db.fetch_all('SELECT * FROM notifications ORDER BY created_at DESC')
    return db.fetch_all('SELECT * FROM notifications WHERE sent = ? ORDER BY created_at DESC', (sent,))


def mark_notification_sent(notification_id: int):
    db = get_session_manager()
    db.update('UPDATE notifications SET sent = 1 WHERE id = ?', (notification_id,))



def list_notifications_for_user(user_id: int, limit: int = 100) -> List[Dict[str, Any]]:
    """Notifications addressed to this user plus those for everyone (user_id NULL, such as the daily brief)."""
    db = get_session_manager()
    return db.fetch_all(
        'SELECT id, symbol, message, created_at FROM notifications '
        'WHERE user_id = ? OR user_id IS NULL ORDER BY created_at DESC, id DESC LIMIT ?',
        (user_id, limit))
