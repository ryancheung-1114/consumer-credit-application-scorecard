"""Resolve the staff demo credential without logging or displaying secret values."""
from collections.abc import Mapping

KEY = "RISK_PASSWORD"


def read_password(settings, env):
    # The app's TOML is authoritative. Permit the common [secrets] wrapper only
    # when it is the sole definition. Never search unrelated service credentials.
    wrapped = settings.get("secrets")
    has_wrapper = isinstance(wrapped, Mapping) and KEY in wrapped
    if KEY in settings and has_wrapper:
        return None, "RC05"
    if KEY in settings:
        value = settings[KEY]
    elif has_wrapper:
        value = wrapped[KEY]
    elif KEY in env:
        value = env[KEY]
    else:
        return None, "RC01"
    if not isinstance(value, str):
        return None, "RC02"
    if len(value.strip()) < 16:
        return None, "RC03"
    return value, None
