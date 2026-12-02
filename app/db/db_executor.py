from typing import List, Dict, Any, Optional
from app.utils.util import get_db_connection
from app.db.data_models import StockQuote
from app.db.services.stock_quote_service import StockQuoteService

def fetch_one(query: str, args: tuple = ()) -> Optional[Dict[str, Any]]:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(query, args)
        row = cursor.fetchone()
        if row:
            return dict(row)
        return None
    except Exception as e:
        print(f"An error occurred while fetching one: {e}")
        return None
    finally:
        conn.close()

def fetch_all(query: str, args: tuple = ()) -> List[Dict[str, Any]]:
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(query, args)
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    except Exception as e:
        print(f"An error occurred while fetching all: {e}")
        return []
    finally:
        conn.close()

def fetch_quotes_batch(limit: int, offset: int) -> List[StockQuote]:
    """Fetch a batch of stock quotes using the service layer"""
    return StockQuoteService.get_batch(limit, offset)
