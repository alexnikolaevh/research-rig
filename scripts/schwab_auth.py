"""One-time (weekly) Schwab login. Opens a browser, writes the token file from .env settings.

    uv run python scripts/schwab_auth.py
"""

from pathlib import Path

from schwab import auth

from research_rig.config import get_settings

s = get_settings()
if not (s.schwab_app_key and s.schwab_app_secret):
    raise SystemExit("Set SCHWAB_APP_KEY and SCHWAB_APP_SECRET in .env first.")
Path(s.schwab_token_path).parent.mkdir(parents=True, exist_ok=True)

client = auth.client_from_login_flow(
    s.schwab_app_key, s.schwab_app_secret, s.schwab_callback_url, s.schwab_token_path
)
resp = client.get_quote("SPY")
print("Token saved to", s.schwab_token_path, "| test quote status:", resp.status_code)
