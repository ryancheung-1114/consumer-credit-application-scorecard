"""Exercise validation separately from Streamlit with disposable test values."""
import secrets
from staff_access import KEY, read_password

password = secrets.token_hex(8)
assert len(password) == 16
assert read_password({KEY: password}, {}) == (password, None)
assert read_password({"secrets": {KEY: password}}, {}) == (password, None)
assert read_password({}, {KEY: password}) == (password, None)
assert read_password({KEY: password}, {KEY: "old"}) == (password, None)
for settings, code in [
    ({}, "RC01"),
    ({"risk_password": password}, "RC01"),
    ({"other": {KEY: password}}, "RC01"),
    ({KEY: 1234567890123456}, "RC02"),
    ({KEY: False}, "RC02"),
    ({KEY: password[:15]}, "RC03"),
    ({KEY: " " * 16}, "RC03"),
    ({KEY: password, "secrets": {KEY: password}}, "RC05"),
]:
    assert read_password(settings, {}) == (None, code)
assert read_password({KEY: ""}, {KEY: password}) == (None, "RC03")
print("PASS: staff secret validation, missing keys, TOML types and 16-character boundary")
