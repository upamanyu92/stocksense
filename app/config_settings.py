import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

class Config:
    # Base paths
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    # Database
    DB_DIR = os.path.join(BASE_DIR, 'app', 'db')
    DB_PATH = os.path.join(DB_DIR, 'stock_predictions.db')

    # Model paths
    MODEL_DIR = os.path.join(BASE_DIR, 'model', 'saved_models')

    # Debug mode
    DEBUG = os.getenv('DEBUG', 'False').lower() == 'true'

    # Flask settings
    FLASK_HOST = '0.0.0.0'  # nosec B104 – intentional: containerised deployment requires all-interface binding
    FLASK_PORT = int(os.getenv('FLASK_PORT', 5005))
    CLAUDE_MODEL = os.getenv('CLAUDE_MODEL', 'sonnet')

    @classmethod
    def ensure_directories(cls):
        """Ensure all required directories exist."""
        os.makedirs(cls.DB_DIR, exist_ok=True)
        os.makedirs(cls.MODEL_DIR, exist_ok=True)

    @classmethod
    def check_llm(cls) -> bool:
        """Log whether the local Claude CLI is ready. Never raises."""
        import logging
        try:
            from app.ai import get_claude_cli
            status = get_claude_cli().status()
            if status['available']:
                logging.info(f"Claude CLI ready: {status['detail']}")
            else:
                logging.warning(f"Claude CLI not available ({status['detail']}). "
                                "AI explanations will use built-in templates.")
            return status['available']
        except Exception as e:
            logging.warning(f"Claude CLI check failed: {e}")
            return False
