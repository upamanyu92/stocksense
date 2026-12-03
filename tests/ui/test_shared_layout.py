"""Every page shares one theme (theme.css) and, when signed in, one shell: side rail, top bar, tab bar."""
import pytest

pytestmark = pytest.mark.ui

THEME = b'css/theme.css'
SHELL = b'class="shell"'
TOPBAR = b'class="topbar"'
SIGNED_IN_PAGES = ['/premium', '/portfolio', '/learn', '/screener', '/stocks', '/notifications']


@pytest.mark.parametrize('path', SIGNED_IN_PAGES)
def test_signed_in_pages_share_theme_and_shell(logged_in_client, path):
    res = logged_in_client.get(path)
    assert res.status_code == 200, path
    html = res.data
    assert THEME in html
    assert html.count(SHELL) == 1 and html.count(TOPBAR) == 1   # no second, page-specific header
    assert b'data-theme-toggle' in html                         # light/dark switch on every page
    assert b'aria-current="page"' in html                       # current page highlighted (or bell for notifications)
    assert b'img/brand/favicon-32.png' in html
    assert b'bootstrap' not in html.lower()                     # one design system, no second framework


def test_theme_is_chosen_before_first_paint(logged_in_client):
    html = logged_in_client.get('/premium').get_data(as_text=True)
    assert html.index("localStorage.getItem('ss-theme')") < html.index('css/theme.css')


def test_navigation_lists_every_page_once(logged_in_client):
    html = logged_in_client.get('/premium').get_data(as_text=True)
    rail = html[html.index('class="rail"'):html.index('class="main-col"')]
    rail = rail[rail.index('<nav>'):rail.index('</nav>')]
    for href in ('/premium', '/portfolio', '/learn', '/screener', '/stocks'):
        assert rail.count(f'href="{href}"') == 1, href
    assert 'Operations' not in html and 'Data Hub' not in html


def test_old_dashboard_redirects_home(logged_in_client):
    res = logged_in_client.get('/dashboard')
    assert res.status_code in (302, 303)


@pytest.mark.parametrize('path', ['/login', '/register'])
def test_auth_pages_use_theme_without_top_bar(client, path):
    html = client.get(path).data
    assert THEME in html
    assert b'auth-card' in html
    assert SHELL not in html and TOPBAR not in html
    assert b'img/brand/stocksense-landscape.webp' in html
    assert b'data-theme-toggle' in html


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


def test_register_sends_signed_in_users_home(logged_in_client):
    res = logged_in_client.get('/register')
    assert res.status_code in (302, 303)
    assert res.headers['Location'].endswith('/premium')
