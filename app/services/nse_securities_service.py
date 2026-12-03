"""
NSE Securities Management - handles loading and managing NSE stocks in database
"""
import logging
from typing import List, Dict

logger = logging.getLogger(__name__)


class NSESecuritiesService:
    """Service for managing NSE securities in the database"""

    @staticmethod
    def get_available_securities(db_connection, limit: int = None) -> List[Dict[str, str]]:
        """
        Get list of available NSE securities from database.

        Args:
            db_connection: Database connection
            limit: Maximum number to return (None for all)

        Returns:
            List of securities
        """
        try:
            cursor = db_connection.cursor()

            query = 'SELECT scrip_code, company_name, security_id FROM stock_quotes'
            if limit:
                query += f' LIMIT {limit}'

            cursor.execute(query)
            rows = cursor.fetchall()

            securities = [
                {
                    'scrip_code': row[0],
                    'company_name': row[1],
                    'security_id': row[2]
                }
                for row in rows
            ]

            return securities

        except Exception as e:
            logger.error(f"Error getting available securities: {e}")
            return []

    @staticmethod
    def search_securities(db_connection, query: str) -> List[Dict[str, str]]:
        """
        Search for securities by company name or code.

        Args:
            db_connection: Database connection
            query: Search query

        Returns:
            List of matching securities
        """
        try:
            cursor = db_connection.cursor()
            search_pattern = f"%{query}%"

            cursor.execute('''
                SELECT scrip_code, company_name, security_id 
                FROM stock_quotes 
                WHERE UPPER(company_name) LIKE UPPER(?) 
                   OR UPPER(scrip_code) LIKE UPPER(?)
                LIMIT 10
            ''', (search_pattern, search_pattern))

            rows = cursor.fetchall()

            securities = [
                {
                    'scrip_code': row[0],
                    'company_name': row[1],
                    'security_id': row[2]
                }
                for row in rows
            ]

            return securities

        except Exception as e:
            logger.error(f"Error searching securities: {e}")
            return []

    @staticmethod
    def get_security_count(db_connection) -> int:
        """Get total count of securities in database"""
        try:
            cursor = db_connection.cursor()
            cursor.execute('SELECT COUNT(*) FROM stock_quotes')
            count = cursor.fetchone()[0]
            return count
        except Exception as e:
            logger.error(f"Error getting security count: {e}")
            return 0

