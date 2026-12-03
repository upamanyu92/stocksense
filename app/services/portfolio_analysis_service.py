"""
Portfolio write-ups: calculations from ``app/quant/portfolio.py``, words from Claude (``app/ai/portfolio_commentary.py``).

Claude only explains facts the app has already calculated; without the CLI, or if Claude writes a number it was
not given, the deterministic template is used. Results are cached for an hour.
"""
import logging
from datetime import datetime, timedelta
from typing import Any, Dict

from app.ai import portfolio_commentary
from app.db.session_manager import get_session_manager
from app.quant import portfolio as portfolio_facts
from app.services.portfolio_service import PortfolioService

logger = logging.getLogger(__name__)


class PortfolioAnalysisService:
    """Calculated portfolio facts, explained by Claude when available."""

    @staticmethod
    def analyze_portfolio(
        user_id: int,
        analysis_type: str = 'summary',
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """Calculate the portfolio facts, then have Claude explain them (template text without the CLI)."""
        db = get_session_manager()

        # Check cache (1-hour expiry)
        if not force_refresh:
            cached = db.fetch_one(
                '''SELECT content, model_used, created_at
                   FROM portfolio_analysis
                   WHERE user_id = ? AND analysis_type = ?
                     AND expires_at > datetime('now')
                   ORDER BY created_at DESC LIMIT 1''',
                (user_id, analysis_type),
            )
            if cached:
                return {
                    'success': True,
                    'analysis': cached['content'],
                    'model_used': cached['model_used'],
                    'cached': True,
                    'generated_at': cached['created_at'],
                }

        # Get portfolio data
        holdings = PortfolioService.get_holdings(user_id)
        summary = PortfolioService.get_portfolio_summary(user_id)
        allocation = PortfolioService.get_asset_allocation(user_id)

        if not holdings:
            return {
                'success': True,
                'analysis': 'No portfolio holdings found. Add holdings or import a brokerage statement to get an analysis.',
                'model_used': 'none',
                'cached': False,
            }

        facts = portfolio_facts.facts(holdings, summary, allocation)
        analysis_text = portfolio_commentary.write(facts, analysis_type)
        model_used = 'claude_cli' if analysis_text else 'template'
        if not analysis_text:
            analysis_text = portfolio_facts.template_text(facts, analysis_type)

        # Cache the result
        expires_at = (datetime.now() + timedelta(hours=1)).isoformat()
        db.insert(
            '''INSERT INTO portfolio_analysis
               (user_id, analysis_type, content, model_used, confidence, expires_at)
               VALUES (?, ?, ?, ?, ?, ?)''',
            (user_id, analysis_type, analysis_text, model_used, None, expires_at),
        )

        return {
            'success': True,
            'analysis': analysis_text,
            'model_used': model_used,
            'facts': facts,
            'cached': False,
            'generated_at': datetime.now().isoformat(),
        }

    @staticmethod
    def get_model_status() -> Dict[str, Any]:
        """Availability of the local Claude CLI (the only LLM backend)."""
        from app.ai import get_claude_cli

        cli = get_claude_cli().status()
        return {
            'claude_cli': {
                'available': cli['available'],
                'model': cli['model'],
                'version': cli['version'],
                'detail': cli['detail'],
            },
            'active_model': 'claude_cli' if cli['available'] else 'none',
        }
