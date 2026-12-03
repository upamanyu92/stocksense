"""
Pages that are not Home, Portfolio, Learn or Screener: Markets (all stocks), notifications and the admin page.
Also tells every template whether the signed-in user is an admin, so the menu can show the admin link.
"""
from flask import Blueprint, redirect, render_template, url_for
from flask_login import current_user, login_required

dashboard_bp = Blueprint('dashboard', __name__)


def _is_admin() -> bool:
    if not current_user.is_authenticated:
        return False
    try:
        from app.db.services.user_service import UserService
        user = UserService.get_by_id(current_user.id)
        return bool(user and user.is_admin)
    except Exception:
        return False


@dashboard_bp.app_context_processor
def inject_is_admin():
    return {'is_admin': _is_admin()}


@dashboard_bp.route('/dashboard')
@login_required
def user_dashboard():
    """The old Operations page; its watchlist is on Home and its worker controls are on the admin page."""
    return redirect(url_for('dashboard.admin_page') if _is_admin() else url_for('premium_dashboard.premium_dashboard'))


@dashboard_bp.route('/admin')
@login_required
def admin_page():
    if not _is_admin():
        return redirect(url_for('premium_dashboard.premium_dashboard'))
    return render_template('admin.html')


@dashboard_bp.route('/stocks')
@login_required
def stocks_list():
    return render_template('stocks_list.html', username=current_user.username)


@dashboard_bp.route('/notifications')
@login_required
def notifications_page():
    return render_template('notifications.html', username=current_user.username)
