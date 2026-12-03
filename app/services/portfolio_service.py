"""
Portfolio management service - handles holdings CRUD, transaction history,
P&L calculations, asset allocation, XLSX import, and AI analysis.
"""
import io
import json
import logging
import re
import uuid
from datetime import datetime
from typing import Dict, Any, List, Optional

from app.db.session_manager import get_session_manager

logger = logging.getLogger(__name__)

HEADER_SCAN_ROWS = 40          # broker statements put account details above the column headings
HOLDINGS_SOURCE = 'holdings_statement'
AS_ON = re.compile(r'as on\s+(\d{1,2}[-/ ](?:\d{1,2}|[A-Za-z]{3,9})[-/ ]\d{4})', re.I)


class PortfolioService:
    """Service for portfolio management operations."""

    # ------------------------------------------------------------------ #
    #  Holdings CRUD
    # ------------------------------------------------------------------ #

    @staticmethod
    def get_holdings(user_id: int) -> List[Dict[str, Any]]:
        """Get all portfolio holdings for a user."""
        db = get_session_manager()
        return db.fetch_all(
            '''SELECT id, user_id, stock_symbol, company_name, quantity,
                      avg_buy_price, current_value, invested_value,
                      pnl, pnl_percent, updated_at
               FROM portfolio_holdings
               WHERE user_id = ?
               ORDER BY stock_symbol''',
            (user_id,),
        )

    @staticmethod
    def upsert_holding(
        user_id: int,
        stock_symbol: str,
        company_name: str,
        quantity: float,
        avg_buy_price: float,
        current_value: float = 0.0,
    ) -> Optional[int]:
        """Insert or update a holding."""
        db = get_session_manager()
        invested = quantity * avg_buy_price
        total_current = quantity * current_value if current_value else 0.0
        pnl = total_current - invested
        pnl_pct = (pnl / invested * 100) if invested else 0.0

        existing = db.fetch_one(
            'SELECT id FROM portfolio_holdings WHERE user_id = ? AND stock_symbol = ?',
            (user_id, stock_symbol),
        )

        if existing:
            db.update(
                '''UPDATE portfolio_holdings
                   SET company_name = ?, quantity = ?, avg_buy_price = ?,
                       current_value = ?, invested_value = ?,
                       pnl = ?, pnl_percent = ?, updated_at = datetime('now')
                   WHERE id = ?''',
                (company_name, quantity, avg_buy_price,
                 total_current, invested, pnl, round(pnl_pct, 2),
                 existing['id']),
            )
            return existing['id']
        else:
            return db.insert(
                '''INSERT INTO portfolio_holdings
                   (user_id, stock_symbol, company_name, quantity, avg_buy_price,
                    current_value, invested_value, pnl, pnl_percent)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (user_id, stock_symbol, company_name, quantity, avg_buy_price,
                 total_current, invested, pnl, round(pnl_pct, 2)),
            )

    @staticmethod
    def delete_holding(user_id: int, holding_id: int) -> bool:
        """Delete a holding. Returns False if the holding doesn't exist."""
        db = get_session_manager()
        existing = db.fetch_one(
            'SELECT id FROM portfolio_holdings WHERE id = ? AND user_id = ?',
            (holding_id, user_id),
        )
        if not existing:
            return False
        return db.delete(
            'DELETE FROM portfolio_holdings WHERE id = ? AND user_id = ?',
            (holding_id, user_id),
        )

    # ------------------------------------------------------------------ #
    #  Transactions
    # ------------------------------------------------------------------ #

    @staticmethod
    def add_transaction(
        user_id: int,
        stock_symbol: str,
        transaction_type: str,
        quantity: float,
        price: float,
        transaction_date: str,
        company_name: str = '',
        fees: float = 0.0,
        notes: str = '',
        source: str = 'manual',
        import_batch_id: str = None,
    ) -> Optional[int]:
        """Record a portfolio transaction and update the holding."""
        db = get_session_manager()
        total_value = quantity * price

        txn_id = db.insert(
            '''INSERT INTO portfolio_transactions
               (user_id, stock_symbol, company_name, transaction_type,
                quantity, price, total_value, fees, notes,
                transaction_date, source, import_batch_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (user_id, stock_symbol, company_name, transaction_type,
             quantity, price, total_value, fees, notes,
             transaction_date, source, import_batch_id),
        )

        # Recalculate holding from all transactions
        PortfolioService._recalculate_holding(user_id, stock_symbol, company_name)
        return txn_id

    @staticmethod
    def get_transactions(
        user_id: int,
        stock_symbol: str = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        """Get transaction history."""
        db = get_session_manager()
        if stock_symbol:
            return db.fetch_all(
                '''SELECT * FROM portfolio_transactions
                   WHERE user_id = ? AND stock_symbol = ?
                   ORDER BY transaction_date DESC LIMIT ? OFFSET ?''',
                (user_id, stock_symbol, limit, offset),
            )
        return db.fetch_all(
            '''SELECT * FROM portfolio_transactions
               WHERE user_id = ?
               ORDER BY transaction_date DESC LIMIT ? OFFSET ?''',
            (user_id, limit, offset),
        )

    @staticmethod
    def delete_transaction(user_id: int, transaction_id: int) -> bool:
        """Delete a transaction and recalculate holding."""
        db = get_session_manager()
        txn = db.fetch_one(
            'SELECT stock_symbol, company_name FROM portfolio_transactions WHERE id = ? AND user_id = ?',
            (transaction_id, user_id),
        )
        if not txn:
            return False

        db.delete(
            'DELETE FROM portfolio_transactions WHERE id = ? AND user_id = ?',
            (transaction_id, user_id),
        )
        PortfolioService._recalculate_holding(user_id, txn['stock_symbol'], txn['company_name'] or '')
        return True

    # ------------------------------------------------------------------ #
    #  Portfolio Summary & Analytics
    # ------------------------------------------------------------------ #

    @staticmethod
    def get_portfolio_summary(user_id: int) -> Dict[str, Any]:
        """Get aggregate portfolio metrics."""
        db = get_session_manager()
        row = db.fetch_one(
            '''SELECT COALESCE(SUM(invested_value), 0) as total_invested,
                      COALESCE(SUM(current_value), 0) as total_current,
                      COALESCE(SUM(pnl), 0) as total_pnl,
                      COUNT(*) as holdings_count
               FROM portfolio_holdings WHERE user_id = ?''',
            (user_id,),
        )
        total_invested = row['total_invested'] if row else 0
        total_current = row['total_current'] if row else 0
        total_pnl = row['total_pnl'] if row else 0
        pnl_pct = (total_pnl / total_invested * 100) if total_invested else 0

        return {
            'total_invested': round(total_invested, 2),
            'total_current_value': round(total_current, 2),
            'total_pnl': round(total_pnl, 2),
            'pnl_percent': round(pnl_pct, 2),
            'holdings_count': row['holdings_count'] if row else 0,
        }

    @staticmethod
    def refresh_prices(user_id: int, provider=None) -> Dict[str, Any]:
        """
        Price every holding at its latest close and store value and P&L, so the summary, allocation, risk meter
        and AI review all use today's prices. Holdings with no price data keep their last stored value and are
        returned with ``price_available: False``.
        """
        from app.quant.market_data import get_provider
        from app.quant.quotes import snapshots

        db = get_session_manager()
        holdings = PortfolioService.get_holdings(user_id)
        quotes = snapshots(provider or get_provider(), [h['stock_symbol'] for h in holdings])
        out = []
        for h in holdings:
            q = quotes.get(str(h['stock_symbol']).strip().upper()) or {}
            qty = float(h['quantity'] or 0)
            invested = float(h['invested_value'] or 0)
            item = dict(h)
            item.update({'price': q.get('price'), 'day_change_pct': q.get('change_pct'), 'as_of': q.get('as_of'),
                         'spark': q.get('spark', []), 'price_available': bool(q.get('available'))})
            if q.get('available'):
                value = qty * q['price']
                pnl = value - invested
                pnl_pct = (pnl / invested * 100) if invested else 0.0
                db.update(
                    '''UPDATE portfolio_holdings
                       SET current_value = ?, pnl = ?, pnl_percent = ?, updated_at = datetime('now')
                       WHERE id = ? AND user_id = ?''',
                    (round(value, 2), round(pnl, 2), round(pnl_pct, 2), h['id'], user_id),
                )
                item.update({'current_value': round(value, 2), 'pnl': round(pnl, 2), 'pnl_percent': round(pnl_pct, 2)})
            out.append(item)
        return {'holdings': out, 'summary': PortfolioService.get_portfolio_summary(user_id)}

    @staticmethod
    def get_asset_allocation(user_id: int) -> List[Dict[str, Any]]:
        """Calculate asset allocation by stock."""
        db = get_session_manager()
        holdings = db.fetch_all(
            '''SELECT stock_symbol, company_name, invested_value, current_value
               FROM portfolio_holdings
               WHERE user_id = ? AND invested_value > 0
               ORDER BY invested_value DESC''',
            (user_id,),
        )
        total = sum(h['invested_value'] for h in holdings)
        if total == 0:
            return []

        return [
            {
                'stock_symbol': h['stock_symbol'],
                'company_name': h['company_name'],
                'invested_value': round(h['invested_value'], 2),
                'current_value': round(h['current_value'], 2),
                'allocation_percent': round(h['invested_value'] / total * 100, 2),
            }
            for h in holdings
        ]

    @staticmethod
    def get_top_gainers_losers(user_id: int, limit: int = 5) -> Dict[str, List]:
        """Get top gainers and losers in the portfolio."""
        db = get_session_manager()
        gainers = db.fetch_all(
            '''SELECT stock_symbol, company_name, pnl, pnl_percent
               FROM portfolio_holdings
               WHERE user_id = ? AND pnl > 0
               ORDER BY pnl_percent DESC LIMIT ?''',
            (user_id, limit),
        )
        losers = db.fetch_all(
            '''SELECT stock_symbol, company_name, pnl, pnl_percent
               FROM portfolio_holdings
               WHERE user_id = ? AND pnl < 0
               ORDER BY pnl_percent ASC LIMIT ?''',
            (user_id, limit),
        )
        return {'gainers': gainers, 'losers': losers}

    # ------------------------------------------------------------------ #
    #  XLSX / CSV Import
    # ------------------------------------------------------------------ #

    @staticmethod
    def import_xlsx(user_id: int, file_bytes: bytes, filename: str) -> Dict[str, Any]:
        """
        Parse and import an XLSX brokerage statement.
        Returns import summary with errors.
        """
        try:
            import openpyxl
        except ImportError:
            return {'success': False, 'error': 'openpyxl is not installed'}

        batch_id = str(uuid.uuid4())
        db = get_session_manager()

        # Create import log
        db.insert(
            '''INSERT INTO portfolio_imports
               (user_id, batch_id, filename, file_type, status)
               VALUES (?, ?, ?, 'xlsx', 'processing')''',
            (user_id, batch_id, filename),
        )

        try:
            wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
            ws = wb.active
            if ws is None:
                PortfolioService._fail_import(batch_id, 'No active worksheet found')
                return {'success': False, 'error': 'No active worksheet found', 'batch_id': batch_id}

            rows = list(ws.iter_rows(values_only=True))
            if len(rows) < 2:
                PortfolioService._fail_import(batch_id, 'File has no data rows')
                return {'success': False, 'error': 'File has no data rows', 'batch_id': batch_id}

            header_idx, header, broker_format = PortfolioService._find_header(rows)
            if broker_format == 'holdings_statement':
                result = PortfolioService._import_holdings(user_id, rows, header_idx, header, batch_id)
                wb.close()
                return result

            mapping = PortfolioService._get_column_mapping(header, broker_format)
            if not mapping:
                PortfolioService._fail_import(batch_id, f'Could not detect column mapping for format: {broker_format}')
                return {
                    'success': False,
                    'error': f'Unrecognized column layout. Detected format: {broker_format}',
                    'batch_id': batch_id,
                }

            imported = 0
            skipped = 0
            errors = []

            data_rows = rows[header_idx + 1:]
            for row_idx, row in enumerate(data_rows, start=header_idx + 2):
                try:
                    parsed = PortfolioService._parse_row(row, mapping, broker_format)
                    if parsed is None:
                        skipped += 1
                        continue

                    PortfolioService.add_transaction(
                        user_id=user_id,
                        stock_symbol=parsed['symbol'],
                        transaction_type=parsed['type'],
                        quantity=parsed['quantity'],
                        price=parsed['price'],
                        transaction_date=parsed['date'],
                        company_name=parsed.get('company', ''),
                        fees=parsed.get('fees', 0.0),
                        source='xlsx_import',
                        import_batch_id=batch_id,
                    )
                    imported += 1
                except Exception as e:
                    errors.append({'row': row_idx, 'error': str(e)})

            wb.close()

            # Update import log
            db.update(
                '''UPDATE portfolio_imports
                   SET broker_format = ?, total_rows = ?, imported_rows = ?,
                       skipped_rows = ?, error_rows = ?, errors = ?,
                       status = 'completed', completed_at = datetime('now')
                   WHERE batch_id = ?''',
                (broker_format, len(data_rows), imported, skipped, len(errors),
                 json.dumps(errors) if errors else None, batch_id),
            )

            return {
                'success': True,
                'batch_id': batch_id,
                'broker_format': broker_format,
                'total_rows': len(data_rows),
                'imported': imported,
                'skipped': skipped,
                'errors': errors,
            }

        except Exception as e:
            logger.error(f"XLSX import error: {e}", exc_info=True)
            PortfolioService._fail_import(batch_id, str(e))
            return {'success': False, 'error': str(e), 'batch_id': batch_id}

    @staticmethod
    def import_csv(user_id: int, csv_content: str, filename: str = 'import.csv') -> Dict[str, Any]:
        """Parse and import a CSV brokerage statement."""
        import csv as csv_module

        batch_id = str(uuid.uuid4())
        db = get_session_manager()

        db.insert(
            '''INSERT INTO portfolio_imports
               (user_id, batch_id, filename, file_type, status)
               VALUES (?, ?, ?, 'csv', 'processing')''',
            (user_id, batch_id, filename),
        )

        try:
            reader = csv_module.DictReader(io.StringIO(csv_content))
            header = [h.strip().lower() for h in (reader.fieldnames or [])]
            broker_format = PortfolioService._detect_broker_format(header)
            mapping = PortfolioService._get_column_mapping(header, broker_format)

            if not mapping:
                PortfolioService._fail_import(batch_id, 'Unrecognized CSV layout')
                return {'success': False, 'error': 'Unrecognized CSV layout', 'batch_id': batch_id}

            imported = 0
            skipped = 0
            errors = []
            total_rows = 0

            for row_idx, row in enumerate(reader, start=2):
                total_rows += 1
                try:
                    values = tuple(row.values())
                    parsed = PortfolioService._parse_row(values, mapping, broker_format)
                    if parsed is None:
                        skipped += 1
                        continue

                    PortfolioService.add_transaction(
                        user_id=user_id,
                        stock_symbol=parsed['symbol'],
                        transaction_type=parsed['type'],
                        quantity=parsed['quantity'],
                        price=parsed['price'],
                        transaction_date=parsed['date'],
                        company_name=parsed.get('company', ''),
                        fees=parsed.get('fees', 0.0),
                        source='csv_import',
                        import_batch_id=batch_id,
                    )
                    imported += 1
                except Exception as e:
                    errors.append({'row': row_idx, 'error': str(e)})

            db.update(
                '''UPDATE portfolio_imports
                   SET broker_format = ?, total_rows = ?, imported_rows = ?,
                       skipped_rows = ?, error_rows = ?, errors = ?,
                       status = 'completed', completed_at = datetime('now')
                   WHERE batch_id = ?''',
                (broker_format, total_rows, imported, skipped, len(errors),
                 json.dumps(errors) if errors else None, batch_id),
            )

            return {
                'success': True,
                'batch_id': batch_id,
                'broker_format': broker_format,
                'imported': imported,
                'skipped': skipped,
                'errors': errors,
            }

        except Exception as e:
            logger.error(f"CSV import error: {e}", exc_info=True)
            PortfolioService._fail_import(batch_id, str(e))
            return {'success': False, 'error': str(e), 'batch_id': batch_id}

    @staticmethod
    def get_import_history(user_id: int, limit: int = 20) -> List[Dict[str, Any]]:
        """Get import history for a user."""
        db = get_session_manager()
        return db.fetch_all(
            '''SELECT * FROM portfolio_imports
               WHERE user_id = ?
               ORDER BY created_at DESC LIMIT ?''',
            (user_id, limit),
        )

    # ------------------------------------------------------------------ #
    #  Internal helpers
    # ------------------------------------------------------------------ #

    @staticmethod
    def _recalculate_holding(user_id: int, stock_symbol: str, company_name: str):
        """Recalculate a holding from all transactions."""
        db = get_session_manager()
        txns = db.fetch_all(
            '''SELECT transaction_type, quantity, price
               FROM portfolio_transactions
               WHERE user_id = ? AND stock_symbol = ?
               ORDER BY transaction_date''',
            (user_id, stock_symbol),
        )

        total_qty = 0.0
        total_cost = 0.0

        for t in txns:
            qty = float(t['quantity'])
            price = float(t['price'])
            if t['transaction_type'] in ('BUY', 'BONUS'):
                total_cost += qty * price
                total_qty += qty
            elif t['transaction_type'] == 'SELL':
                if total_qty > 0:
                    avg = total_cost / total_qty
                    total_cost -= qty * avg
                total_qty -= qty
            elif t['transaction_type'] == 'SPLIT':
                if total_qty > 0:
                    total_qty *= qty  # qty is split ratio

        if total_qty <= 0:
            # Remove holding if fully sold
            db.delete(
                'DELETE FROM portfolio_holdings WHERE user_id = ? AND stock_symbol = ?',
                (user_id, stock_symbol),
            )
            return

        avg_buy = total_cost / total_qty if total_qty else 0
        invested = total_qty * avg_buy

        existing = db.fetch_one(
            'SELECT id FROM portfolio_holdings WHERE user_id = ? AND stock_symbol = ?',
            (user_id, stock_symbol),
        )

        if existing:
            db.update(
                '''UPDATE portfolio_holdings
                   SET company_name = ?, quantity = ?, avg_buy_price = ?,
                       invested_value = ?, updated_at = datetime('now')
                   WHERE id = ?''',
                (company_name, total_qty, round(avg_buy, 4), round(invested, 2), existing['id']),
            )
        else:
            db.insert(
                '''INSERT INTO portfolio_holdings
                   (user_id, stock_symbol, company_name, quantity,
                    avg_buy_price, invested_value)
                   VALUES (?, ?, ?, ?, ?, ?)''',
                (user_id, stock_symbol, company_name,
                 total_qty, round(avg_buy, 4), round(invested, 2)),
            )

    @staticmethod
    def _find_header(rows: List[tuple]) -> tuple:
        """(row index, lower-cased header, format) of the first recognised heading row in the first rows."""
        for idx, row in enumerate(rows[:HEADER_SCAN_ROWS]):
            header = [str(c).strip().lower() if c is not None else '' for c in row]
            fmt = PortfolioService._detect_broker_format(header)
            if fmt != 'unknown':
                return idx, header, fmt
        header = [str(c).strip().lower() if c is not None else '' for c in rows[0]] if rows else []
        return 0, header, 'unknown'

    @staticmethod
    def _statement_date(rows: List[tuple]) -> str:
        """The 'as on DD-MM-YYYY' date written above a holdings statement, else today."""
        for row in rows:
            for cell in row:
                m = AS_ON.search(str(cell)) if cell is not None else None
                if m:
                    parsed = PortfolioService._parse_date(m.group(1).replace('/', '-'))
                    if re.match(r'^\d{4}-\d{2}-\d{2}$', parsed):
                        return parsed
        return datetime.now().strftime('%Y-%m-%d')

    @staticmethod
    def _resolve_isins(isins: List[str]) -> Dict[str, str]:
        """ISIN -> stored symbol: the bare NSE symbol, or SYMBOL.BO for stocks listed only on BSE."""
        from app.quant.screen.nse import NSEArchives
        try:
            nse = NSEArchives().isin_symbols()
        except Exception as exc:
            logger.warning('NSE ISIN list unavailable: %s', exc)
            nse = {}
        out: Dict[str, str] = {}
        for isin in isins:
            if isin in nse:
                out[isin] = nse[isin]
                continue
            try:
                import yfinance as yf
                quotes = yf.Search(isin, max_results=5).quotes or []
            except Exception as exc:
                logger.info('Yahoo ISIN search failed for %s: %s', isin, exc)
                continue
            symbols = [str(q.get('symbol') or '').upper() for q in quotes]
            nse_hit = next((x for x in symbols if x.endswith('.NS')), None)
            bse_hit = next((x for x in symbols if x.endswith('.BO')), None)
            if nse_hit:
                out[isin] = nse_hit[:-3]
            elif bse_hit:
                out[isin] = bse_hit
        return out

    @staticmethod
    def _import_holdings(user_id: int, rows: List[tuple], header_idx: int, header: List[str],
                         batch_id: str) -> Dict[str, Any]:
        """
        Import a holdings statement (what you own on a date, not a list of trades).

        Each holding becomes one BUY at the average buy price, dated the statement date. A new statement replaces
        the holdings from the previous one, so importing it twice does not double anything; holdings added by
        hand or from trade files are left alone.
        """
        def col(names):
            return next((header.index(n) for n in names if n in header), None)

        c_name = col(['stock name', 'company name', 'scrip name', 'security name', 'name', 'instrument'])
        c_isin = col(['isin', 'isin code', 'isin no'])
        c_sym = col(['symbol', 'tradingsymbol', 'trading symbol'])
        c_qty = col(['quantity', 'qty', 'quantity available', 'total quantity', 'shares'])
        c_avg = col(['average buy price', 'average price', 'avg. price', 'avg price', 'avg. cost', 'average cost'])

        def cell(row, i):
            return row[i] if i is not None and i < len(row) else None

        as_of = PortfolioService._statement_date(rows[:header_idx])
        items, skipped, errors = [], 0, []
        for row_no, row in enumerate(rows[header_idx + 1:], start=header_idx + 2):
            name = str(cell(row, c_name) or '').strip()
            isin = str(cell(row, c_isin) or '').strip().upper()
            try:
                qty = abs(float(cell(row, c_qty)))
                avg = abs(float(cell(row, c_avg)))
            except (TypeError, ValueError):
                skipped += 1          # blank lines, totals and notes under the table
                continue
            if qty == 0 or not (isin or cell(row, c_sym)):
                skipped += 1
                continue
            items.append({'row': row_no, 'name': name, 'isin': isin,
                          'symbol': str(cell(row, c_sym) or '').strip().upper(), 'qty': qty, 'avg': avg})

        need = sorted({i['isin'] for i in items if not i['symbol'] and i['isin']})
        found = PortfolioService._resolve_isins(need) if need else {}
        ready = []
        for i in items:
            i['symbol'] = i['symbol'] or found.get(i['isin'], '')
            if i['symbol']:
                ready.append(i)
            else:
                errors.append({'row': i['row'], 'error': f"{i['name'] or i['isin']} ({i['isin']}): no NSE or BSE "
                                                         'symbol found for this ISIN; add it by hand'})

        db = get_session_manager()
        if not ready:
            message = 'No holdings in this statement could be matched to a stock symbol.'
            PortfolioService._fail_import(batch_id, message)
            return {'success': False, 'error': message, 'batch_id': batch_id, 'errors': errors}

        previous = db.fetch_all(
            'SELECT DISTINCT stock_symbol FROM portfolio_transactions WHERE user_id = ? AND source = ?',
            (user_id, HOLDINGS_SOURCE),
        )
        db.delete('DELETE FROM portfolio_transactions WHERE user_id = ? AND source = ?', (user_id, HOLDINGS_SOURCE))

        imported = 0
        for i in ready:
            try:
                PortfolioService.add_transaction(
                    user_id=user_id, stock_symbol=i['symbol'], transaction_type='BUY', quantity=i['qty'],
                    price=i['avg'], transaction_date=as_of, company_name=i['name'],
                    notes=f"Holdings statement as on {as_of}" + (f", ISIN {i['isin']}" if i['isin'] else ''),
                    source=HOLDINGS_SOURCE, import_batch_id=batch_id,
                )
                imported += 1
            except Exception as exc:
                logger.warning('Holding row %s failed: %s', i['row'], exc)
                errors.append({'row': i['row'], 'error': f"{i['name'] or i['symbol']}: could not be saved"})

        now = {i['symbol'] for i in ready}
        for p in previous:          # holdings that were in the last statement but not in this one
            sym = p['stock_symbol']
            if sym not in now:
                held = db.fetch_one('SELECT company_name FROM portfolio_holdings WHERE user_id = ? AND stock_symbol = ?',
                                    (user_id, sym))
                PortfolioService._recalculate_holding(user_id, sym, (held or {}).get('company_name') or '')

        db.update(
            '''UPDATE portfolio_imports
               SET broker_format = ?, total_rows = ?, imported_rows = ?,
                   skipped_rows = ?, error_rows = ?, errors = ?,
                   status = 'completed', completed_at = datetime('now')
               WHERE batch_id = ?''',
            ('holdings_statement', len(items) + skipped, imported, skipped, len(errors),
             json.dumps(errors) if errors else None, batch_id),
        )
        return {
            'success': True, 'batch_id': batch_id, 'broker_format': 'holdings_statement', 'kind': 'holdings',
            'as_of': as_of, 'total_rows': len(items), 'imported': imported, 'skipped': skipped, 'errors': errors,
        }

    @staticmethod
    def _detect_broker_format(header: List[str]) -> str:
        """Detect broker format from header columns."""
        header_set = set(header)

        # Holdings statement (Groww, Zerodha Console, most brokers): what you own on a date, keyed by ISIN
        if header_set & {'isin', 'isin code', 'isin no'} and header_set & {
                'quantity', 'qty', 'quantity available', 'total quantity', 'shares'} and header_set & {
                'average buy price', 'average price', 'avg. price', 'avg price', 'avg. cost', 'average cost'}:
            return 'holdings_statement'

        # Zerodha / Kite
        if 'instrument' in header_set or 'tradingsymbol' in header_set:
            return 'zerodha'

        # Groww
        if 'scrip name' in header_set or 'folio no' in header_set:
            return 'groww'

        # Angel One / Angel Broking
        if 'scrip code' in header_set and 'company' in header_set:
            return 'angel'

        # ICICI Direct
        if 'stock code' in header_set and 'action' in header_set:
            return 'icici'

        # CAMS / Karvy mutual fund statements
        if 'scheme name' in header_set or 'folio no.' in header_set:
            return 'mutual_fund'

        # Generic format: must have symbol + quantity + price
        symbol_cols = {'symbol', 'ticker', 'stock', 'stock_symbol', 'scrip'}
        qty_cols = {'quantity', 'qty', 'units', 'shares'}
        price_cols = {'price', 'rate', 'avg_price', 'buy_price', 'nav'}

        if header_set & symbol_cols and header_set & qty_cols and header_set & price_cols:
            return 'generic'

        return 'unknown'

    @staticmethod
    def _get_column_mapping(header: List[str], broker_format: str) -> Optional[Dict[str, int]]:
        """Map logical column names to indices based on broker format."""
        def find_col(names):
            for name in names:
                if name in header:
                    return header.index(name)
            return None

        if broker_format == 'zerodha':
            return {
                'symbol': find_col(['tradingsymbol', 'instrument', 'symbol']),
                'type': find_col(['trade_type', 'type', 'transaction type']),
                'quantity': find_col(['quantity', 'qty']),
                'price': find_col(['price', 'avg. price', 'average price']),
                'date': find_col(['trade_date', 'date', 'order execution time']),
                'company': find_col(['company', 'name']),
            }

        if broker_format == 'groww':
            return {
                'symbol': find_col(['symbol', 'scrip name', 'stock symbol']),
                'type': find_col(['type', 'transaction type', 'action']),
                'quantity': find_col(['quantity', 'qty', 'units']),
                'price': find_col(['price', 'rate', 'avg. price']),
                'date': find_col(['date', 'trade date']),
                'company': find_col(['scrip name', 'company', 'name']),
            }

        if broker_format == 'angel':
            return {
                'symbol': find_col(['scrip code', 'symbol', 'scrip']),
                'type': find_col(['action', 'type', 'buy/sell']),
                'quantity': find_col(['quantity', 'qty']),
                'price': find_col(['price', 'rate']),
                'date': find_col(['date', 'trade date']),
                'company': find_col(['company', 'scrip name']),
            }

        if broker_format == 'icici':
            return {
                'symbol': find_col(['stock code', 'symbol']),
                'type': find_col(['action', 'buy/sell']),
                'quantity': find_col(['quantity', 'qty']),
                'price': find_col(['price', 'rate']),
                'date': find_col(['date', 'trade date']),
                'company': find_col(['stock name', 'company']),
            }

        if broker_format == 'mutual_fund':
            return {
                'symbol': find_col(['scheme name', 'fund name', 'scheme']),
                'type': find_col(['transaction type', 'type', 'transaction']),
                'quantity': find_col(['units', 'quantity']),
                'price': find_col(['nav', 'price', 'rate']),
                'date': find_col(['date', 'transaction date', 'trade date']),
                'company': find_col(['scheme name', 'fund name']),
                'fees': find_col(['stamp duty', 'stt', 'charges']),
            }

        if broker_format == 'generic':
            return {
                'symbol': find_col(['symbol', 'ticker', 'stock', 'stock_symbol', 'scrip']),
                'type': find_col(['type', 'transaction_type', 'action', 'trade_type', 'buy/sell']),
                'quantity': find_col(['quantity', 'qty', 'units', 'shares']),
                'price': find_col(['price', 'rate', 'avg_price', 'buy_price', 'nav']),
                'date': find_col(['date', 'transaction_date', 'trade_date']),
                'company': find_col(['company', 'company_name', 'name']),
                'fees': find_col(['fees', 'charges', 'brokerage']),
            }

        return None

    @staticmethod
    def _parse_row(row: tuple, mapping: Dict[str, Optional[int]], broker_format: str) -> Optional[Dict[str, Any]]:
        """Parse a single data row using column mapping."""
        def get_val(key):
            idx = mapping.get(key)
            if idx is None or idx >= len(row):
                return None
            return row[idx]

        symbol = get_val('symbol')
        if not symbol or str(symbol).strip() == '':
            return None

        symbol = str(symbol).strip().upper()
        quantity = get_val('quantity')
        price = get_val('price')

        if quantity is None or price is None:
            return None

        try:
            quantity = abs(float(quantity))
            price = abs(float(price))
        except (ValueError, TypeError):
            return None

        if quantity == 0:
            return None

        # Determine transaction type
        raw_type = get_val('type')
        txn_type = 'BUY'
        if raw_type:
            raw_type_upper = str(raw_type).strip().upper()
            if raw_type_upper in ('SELL', 'S', 'REDEMPTION', 'SWITCH OUT'):
                txn_type = 'SELL'
            elif raw_type_upper in ('DIVIDEND', 'DIV'):
                txn_type = 'DIVIDEND'

        # Parse date
        raw_date = get_val('date')
        txn_date = datetime.now().strftime('%Y-%m-%d')
        if raw_date:
            txn_date = PortfolioService._parse_date(raw_date)

        company = get_val('company') or ''
        fees = 0.0
        raw_fees = get_val('fees')
        if raw_fees:
            try:
                fees = abs(float(raw_fees))
            except (ValueError, TypeError):
                fees = 0.0

        return {
            'symbol': symbol,
            'type': txn_type,
            'quantity': quantity,
            'price': price,
            'date': txn_date,
            'company': str(company).strip(),
            'fees': fees,
        }

    @staticmethod
    def _parse_date(raw_date) -> str:
        """Parse various date formats to YYYY-MM-DD."""
        if isinstance(raw_date, datetime):
            return raw_date.strftime('%Y-%m-%d')

        date_str = str(raw_date).strip()
        formats = [
            '%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y', '%m/%d/%Y',
            '%Y/%m/%d', '%d-%b-%Y', '%d %b %Y', '%d-%B-%Y',
            '%Y-%m-%d %H:%M:%S', '%d-%m-%Y %H:%M:%S',
        ]
        for fmt in formats:
            try:
                return datetime.strptime(date_str, fmt).strftime('%Y-%m-%d')
            except ValueError:
                continue
        return date_str

    @staticmethod
    def _fail_import(batch_id: str, error: str):
        """Mark an import as failed."""
        db = get_session_manager()
        db.update(
            '''UPDATE portfolio_imports
               SET status = 'failed', errors = ?, completed_at = datetime('now')
               WHERE batch_id = ?''',
            (json.dumps([{'error': error}]), batch_id),
        )


# ------------------------------------------------------------------ #
#  Backward-compatible module-level functions
# ------------------------------------------------------------------ #
