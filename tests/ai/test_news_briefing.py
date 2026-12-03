"""Claude's news briefing (app/ai/news_briefing.py) and the no-AI headline filter (app/quant/headlines.py)."""
import pytest

from app.ai import set_claude_cli
from app.ai.news_briefing import briefing
from app.api import analysis_routes
from app.quant import market_data
from app.quant.headlines import basic_briefing
from tests.helpers import FakeProvider, FakeRunner, GOOD_INFO, fake_cli, make_history

HEADLINES = [
    {'id': 'a1', 'title': 'Steady Growth wins Rs 500 crore order', 'summary': '', 'publisher': 'Wire',
     'published': '2026-11-30T09:00:00Z', 'url': 'https://example.com/a1'},
    {'id': 'b2', 'title': 'Best Buy shares climb', 'summary': 'US retailer.', 'publisher': 'Other',
     'published': '2026-11-29T09:00:00Z', 'url': 'https://example.com/b2'},
    {'id': 'c3', 'title': 'IT sector faces visa curbs', 'summary': '', 'publisher': 'Wire',
     'published': '2026-11-28T09:00:00Z', 'url': None},
]


def _ai(items, overview='Mostly about a large new order.'):
    return {'overview': overview, 'items': items}


def test_basic_briefing_keeps_headlines_naming_the_company():
    out = basic_briefing(HEADLINES, 'Steady Growth Ltd', 'STEADY')
    assert out['source'] == 'basic'
    assert [i['id'] for i in out['items']] == ['a1']


def test_claude_briefing_sorts_and_drops_unknown_ids():
    llm = fake_cli(FakeRunner(structured=_ai([
        {'id': 'b2', 'about': 'unrelated', 'tone': 'neutral', 'why_it_matters': 'A US company, not this one.'},
        {'id': 'zz', 'about': 'company', 'tone': 'good', 'why_it_matters': 'Invented item.'},
        {'id': 'c3', 'about': 'industry', 'tone': 'bad', 'why_it_matters': 'Visa limits can raise IT costs.'},
        {'id': 'a1', 'about': 'company', 'tone': 'good', 'why_it_matters': 'A 500 crore order adds work.'},
    ])))
    out = briefing(HEADLINES, 'Steady Growth Ltd', 'STEADY', llm=llm)
    assert out['source'] == 'claude'
    assert [i['id'] for i in out['items']] == ['a1', 'c3', 'b2']
    assert out['items'][0]['url'] == 'https://example.com/a1'


def test_claude_briefing_with_invented_numbers_falls_back():
    llm = fake_cli(FakeRunner(structured=_ai(
        [{'id': 'a1', 'about': 'company', 'tone': 'good', 'why_it_matters': 'Shares could rise 37% on this.'}])))
    assert briefing(HEADLINES, 'Steady Growth Ltd', 'STEADY', llm=llm)['source'] == 'basic'


def test_prompt_marks_headlines_as_untrusted():
    runner = FakeRunner(structured=_ai([{'id': 'a1', 'about': 'company', 'tone': 'good', 'why_it_matters': 'New work.'}]))
    briefing(HEADLINES, 'Steady Growth Ltd', 'STEADY', llm=fake_cli(runner))
    call = next(c for c in runner.calls if '--version' not in c['cmd'])
    cmd = ' '.join(call['cmd'])
    assert 'untrusted' in cmd and '--tools' in cmd


@pytest.fixture
def news_world():
    original = market_data._provider
    market_data.set_provider(FakeProvider({'STEADY.NS': (make_history(seed=3), GOOD_INFO)},
                                          headlines={'STEADY.NS': HEADLINES}))
    set_claude_cli(fake_cli(FakeRunner(), enabled=False))
    analysis_routes._reports.clear()
    analysis_routes._briefings.clear()
    yield
    market_data.set_provider(original)
    set_claude_cli(None)
    analysis_routes._reports.clear()
    analysis_routes._briefings.clear()


def test_news_route(logged_in_client, news_world):
    res = logged_in_client.get('/api/analyze/STEADY/news')
    assert res.status_code == 200
    data = res.get_json()
    assert data['success'] and data['source'] == 'basic' and data['items'][0]['id'] == 'a1'
    assert 'does not change' in data['note']
