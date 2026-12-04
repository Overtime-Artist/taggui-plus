"""The optional LM Studio API token, kept in the OS password store like the
wiki API keys (never in QSettings).

Earlier versions saved the token in QSettings under ``lm_studio_api_token``;
it is moved to the password store the first time it is read.
"""

from utils import credentials
from utils.settings import get_settings

LM_STUDIO_CREDENTIALS_SITE = 'lm_studio'
_LEGACY_SETTINGS_KEY = 'lm_studio_api_token'


def _migrate_legacy_token():
    settings = get_settings()
    if not settings.contains(_LEGACY_SETTINGS_KEY):
        return
    legacy_token = str(settings.value(_LEGACY_SETTINGS_KEY, '') or '').strip()
    if legacy_token:
        if not credentials.is_store_available():
            # Keep using it from the settings until it can be moved.
            return
        if credentials.get_site_secret(LM_STUDIO_CREDENTIALS_SITE) is None:
            try:
                credentials.set_site_secret(LM_STUDIO_CREDENTIALS_SITE,
                                            legacy_token)
            except Exception:
                return
    settings.remove(_LEGACY_SETTINGS_KEY)


def get_saved_token() -> str:
    """The saved token, or an empty string if none is saved."""
    _migrate_legacy_token()
    token = credentials.get_site_secret(LM_STUDIO_CREDENTIALS_SITE)
    if token:
        return token
    return str(get_settings().value(_LEGACY_SETTINGS_KEY, '') or '').strip()


def save_token(token: str):
    """Raises ``RuntimeError`` if the token could not be saved."""
    credentials.set_site_secret(LM_STUDIO_CREDENTIALS_SITE, token)
    get_settings().remove(_LEGACY_SETTINGS_KEY)


def remove_token() -> bool:
    """Returns False if the token could not be removed."""
    get_settings().remove(_LEGACY_SETTINGS_KEY)
    return credentials.delete_site_credentials(LM_STUDIO_CREDENTIALS_SITE)
