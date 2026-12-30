import os
import re


def _usd(name, default):
    try:
        return max(0.0, float(os.environ.get(name, "").replace(",", ".") or default))
    except ValueError:
        return float(default)


PUBLIC_URL = os.environ.get("PUBLIC_URL", "https://pano.example.com").rstrip("/")
DATABASE_URL = os.environ.get("DATABASE_URL", "")
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
WEB_DIR = os.environ.get("WEB_DIR", "/srv/web")
FILES_DIR = os.environ.get("FILES_DIR", "/veri")
SESSION_DAYS = 30
# Language used when none is known (command line, notification to a person whose language is unknown): en, tr, de, es, fr
LANG = os.environ.get("DEFAULT_LANG", "").strip().lower()[:2]
LANG = LANG if LANG in ("en", "tr", "de", "es", "fr") else "en"

# Claude: the app runs only with a valid Claude (Anthropic) API key; without one it shows the lock screen.
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
CLAUDE_API_URL = "https://api.anthropic.com"  # fixed: cannot be redirected to another provider or a proxy
# Fake API for tests only. No address is accepted other than a dotless name (the service name inside compose).
_test = os.environ.get("TEST_CLAUDE_URL", "").strip()
if _test and re.fullmatch(r"http://[a-z0-9-]+(:\d+)?", _test):
    CLAUDE_API_URL = _test
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "").strip() or "claude-opus-5-6"
CLAUDE_USER_USD = _usd("CLAUDE_USER_USD", 10)    # monthly limit per person
CLAUDE_TOTAL_USD = _usd("CLAUDE_TOTAL_USD", 20)  # total for everyone

# Due-date reminders go out once a day after this hour, in this time zone (IANA name, e.g. Europe/Berlin).
TIMEZONE = os.environ.get("TIMEZONE", "").strip() or "UTC"
try:
    REMINDER_HOUR = min(23, max(0, int(os.environ.get("REMINDER_HOUR", "") or 9)))
except ValueError:
    REMINDER_HOUR = 9
