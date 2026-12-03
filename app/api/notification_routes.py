"""Notifications for the signed-in user.

Only rows addressed to the user, or to everyone (user_id NULL, such as the daily brief), are returned.
Read state is kept in the browser; the `sent` column belongs to the e-mail digest.
"""
from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required

from app.db.services.alert_service import list_notifications_for_user

notification_bp = Blueprint('notifications', __name__, url_prefix='/api/notifications')

MAX_LIMIT = 200


@notification_bp.route('/', methods=['GET'])
@login_required
def api_list_notifications():
    try:
        limit = max(1, min(int(request.args.get('limit', 100)), MAX_LIMIT))
    except ValueError:
        limit = 100
    return jsonify({'notifications': list_notifications_for_user(current_user.id, limit)})
