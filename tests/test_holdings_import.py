"""
Broker holdings statements: account details above the table, ISINs instead of symbols, and what you own on a date
rather than a list of trades. The names and numbers below are made up.
"""
import io

import openpyxl
import pytest

from app.services.portfolio_service import PortfolioService

HEADER = ('Stock Name', 'ISIN', 'Quantity', 'Average buy price', 'Buy value', 'Closing price', 'Closing value',
          'Unrealised P&L')
FOUND = {'INE000A01011': 'ALPHA', 'INE000B01012': 'BETA', 'INE000C01013': 'GAMMA.BO'}


def statement(as_on, holdings):
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in [('Name', 'Test Person'), ('Unique Client Code', '0000000000'), (),
                (f'Holdings statement for stocks as on {as_on}',), (), ('Summary',), ('Invested Value', 1000.0), (),
                HEADER, *holdings]:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def upload(client, body):
    return client.post('/api/portfolio/import/xlsx', data={'file': (io.BytesIO(body), 'holdings.xlsx')},
                       content_type='multipart/form-data')


@pytest.fixture()
def resolver(monkeypatch):
    calls = []

    def fake(isins):
        calls.append(list(isins))
        return {i: FOUND[i] for i in isins if i in FOUND}
    monkeypatch.setattr(PortfolioService, '_resolve_isins', staticmethod(fake))
    return calls


def holdings(client):
    return {h['stock_symbol']: h for h in client.get('/api/portfolio/holdings').get_json()['holdings']}


def test_heading_row_is_found_below_account_details():
    rows = list(openpyxl.load_workbook(io.BytesIO(statement('27-03-2026', [])), read_only=True).active
                .iter_rows(values_only=True))
    idx, header, fmt = PortfolioService._find_header(rows)
    assert (idx, fmt) == (8, 'holdings_statement')
    assert header[:3] == ['stock name', 'isin', 'quantity']
    assert PortfolioService._statement_date(rows[:idx]) == '2026-03-27'


def test_holdings_statement_imports_each_holding_once(logged_in_client, resolver):
    body = statement('27-03-2026', [
        ('ALPHA LTD', 'INE000A01011', 10.0, 100.0, 1000.0, 110.0, 1100.0, 100.0),
        ('BETA LTD', 'INE000B01012', 5.0, 40.0, 200.0, 38.0, 190.0, -10.0),
        ('GAMMA LTD', 'INE000C01013', 2000.0, 0.5, 1000.0, 0.4, 800.0, -200.0),
        ('UNKNOWN AGRO LTD', 'INE000Z01019', 50.0, 1.0, 50.0, 1.0, 50.0, 0.0),
    ])
    data = upload(logged_in_client, body).get_json()
    assert data['success'] is True and data['kind'] == 'holdings' and data['as_of'] == '2026-03-27'
    assert data['imported'] == 3
    assert len(data['errors']) == 1 and 'UNKNOWN AGRO LTD' in data['errors'][0]['error']
    held = holdings(logged_in_client)
    assert held['ALPHA']['quantity'] == 10 and held['ALPHA']['avg_buy_price'] == 100
    assert held['GAMMA.BO']['quantity'] == 2000      # listed only on BSE
    assert 'TCS' in held                             # holdings added another way are left alone


def test_a_newer_statement_replaces_the_previous_one(logged_in_client, resolver):
    upload(logged_in_client, statement('27-03-2026', [
        ('ALPHA LTD', 'INE000A01011', 10.0, 100.0, 1000.0, 110.0, 1100.0, 100.0),
        ('BETA LTD', 'INE000B01012', 5.0, 40.0, 200.0, 38.0, 190.0, -10.0),
    ]))
    data = upload(logged_in_client, statement('30-04-2026', [
        ('ALPHA LTD', 'INE000A01011', 12.0, 101.0, 1212.0, 110.0, 1320.0, 108.0),
    ])).get_json()
    assert data['imported'] == 1
    held = holdings(logged_in_client)
    assert held['ALPHA']['quantity'] == 12            # not 22
    assert 'BETA' not in held                         # sold since the last statement
    assert 'TCS' in held


def test_statement_with_no_matched_holdings_fails_without_touching_anything(logged_in_client, resolver):
    upload(logged_in_client, statement('27-03-2026', [('ALPHA LTD', 'INE000A01011', 10.0, 100.0, 0, 0, 0, 0)]))
    data = upload(logged_in_client, statement('30-04-2026', [
        ('UNKNOWN AGRO LTD', 'INE000Z01019', 50.0, 1.0, 50.0, 1.0, 50.0, 0.0),
    ])).get_json()
    assert data['success'] is False
    assert holdings(logged_in_client)['ALPHA']['quantity'] == 10


def test_isin_symbols_reads_equity_and_etf_lists(tmp_path):
    from app.quant.screen.nse import NSEArchives
    (tmp_path / 'EQUITY_L.csv').write_text(
        'SYMBOL,NAME OF COMPANY, SERIES, DATE OF LISTING, PAID UP VALUE, MARKET LOT, ISIN NUMBER, FACE VALUE\n'
        'ALPHA,Alpha Ltd,EQ,01-JAN-2000,1,1,INE000A01011,1\n')
    (tmp_path / 'eq_etfseclist.csv').write_text(
        'Symbol,Underlying Asset,SecurityName,DateofListing,MarketLot,ISINNumber,FaceValue\n'
        'GOLDX,Gold,Gold ETF,01-Jan-2020,1,INF000X01010,1\n')
    assert NSEArchives(cache_dir=str(tmp_path)).isin_symbols() == {'INE000A01011': 'ALPHA', 'INF000X01010': 'GOLDX'}
