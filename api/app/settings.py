"""Configuration from environment / .env file (see .env.example)."""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BASE_DIR.parent
load_dotenv(os.environ.get('VISIONTEAM_ENV', '/etc/visionteam/visionteam.env'))


def _bool(name, default):
    return os.environ.get(name, str(default)).strip().lower() in ('1', 'true', 'yes', 'on')


DATABASE_URL = os.environ.get('DATABASE_URL', 'mysql+pymysql://visionteam:visionteam@127.0.0.1/visionteam?charset=utf8mb4')
UPLOAD_DIR = Path(os.environ.get('UPLOAD_DIR', '/var/lib/visionteam/uploads'))
BRAND_DIR = Path(os.environ.get('BRAND_DIR', '/var/lib/visionteam/brands'))
SQL_DIR = REPO_DIR / 'sql'
INTAKE_ROUTING_DIR = Path(os.environ.get('INTAKE_ROUTING_DIR', '/etc/visionteam/intake'))   # <slug>.json: website name -> username
COOKIE_SECURE = _bool('COOKIE_SECURE', True)          # false only for local testing over http
SESSION_DAYS = int(os.environ.get('SESSION_DAYS', '30'))
MAX_UPLOAD_MB = int(os.environ.get('MAX_UPLOAD_MB', '10'))      # chat photos
DOC_MAX_MB = int(os.environ.get('DOC_MAX_MB', '15'))            # documents
PRACTICE_TZ_DEFAULT = 'Europe/Brussels'

SMTP_HOST = os.environ.get('SMTP_HOST', '')
SMTP_PORT = int(os.environ.get('SMTP_PORT', '587'))
SMTP_USER = os.environ.get('SMTP_USER', '')
SMTP_PASSWORD = os.environ.get('SMTP_PASSWORD', '')
SMTP_FROM = os.environ.get('SMTP_FROM', '')            # e.g. "Vision Team <noreply@yourdomain>"
SMTP_SSL = _bool('SMTP_SSL', False)                    # true for port 465

VAPID_PRIVATE_KEY_FILE = os.environ.get('VAPID_PRIVATE_KEY_FILE', '')
VAPID_PUBLIC_KEY = os.environ.get('VAPID_PUBLIC_KEY', '')
VAPID_SUBJECT = os.environ.get('VAPID_SUBJECT', 'https://visionteam.be')
