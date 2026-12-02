"""Every page shares one theme (theme.css) and, when signed in, one top bar."""
import pytest

pytestmark = pytest.mark.ui

THEME = b'css/theme.css'
APPBAR = b'class="appbar"'
SIGNED_IN_PAGES = ['/learn', '/stocks', '/dashboard', '/notifications']


@pytest.mark.parametrize('path', SIGNED_IN_PAGES)
def test_signed_in_pages_share_theme_and_top_bar(logged_in_client, path):
    res = logged_in_client.get(path)
    assert res.status_code == 200, path
    html = res.data
    assert THEME in html
    assert APPBAR in html
    assert html.count(b'class="appbar"') == 1           # no second, page-specific header
    assert b'aria-current="page"' in html                # current page highlighted (or bell for notifications)
    assert b'favicon.svg' in html


def test_main_dashboard_loads_theme_before_its_own_css(logged_in_client):
    html = logged_in_client.get('/premium').get_data(as_text=True)
    assert html.index('css/theme.css') < html.index('css/premium.css')
    assert 'All stocks' in html and 'Operations' in html   # links to the other pages


@pytest.mark.parametrize('path', ['/login', '/register'])
def test_auth_pages_use_theme_without_top_bar(client, path):
    html = client.get(path).data
    assert THEME in html
    assert b'auth-card' in html
    assert APPBAR not in html


def test_login_keeps_next_and_redirects_there(client):
    html = client.get('/login?next=/learn').get_data(as_text=True)
    assert 'action="/login?next=/learn"' in html
    assert 'action="/login"' in client.get('/login').get_data(as_text=True)   # no empty next=
    res = client.post('/login?next=/learn', data={'username': 'demo', 'password': 'password'})
    assert res.status_code in (302, 303)
    assert res.headers['Location'].endswith('/learn')


def test_login_ignores_offsite_next(client):
    res = client.post('/login?next=https://evil.example/', data={'username': 'demo', 'password': 'password'})
    assert res.headers['Location'].endswith('/premium')
