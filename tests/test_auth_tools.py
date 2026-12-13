import pytest

from hakeem.auth import AuthenticationError, authenticate_bearer, authenticate_websocket, issue_token
from hakeem.config import Settings
from hakeem.tools import safe_calculate, ToolError


def test_token_issue_and_verify():
    settings = Settings(api_key="a-long-local-test-key")
    token, lifetime = issue_token(settings.api_key, "phone-1", settings)
    principal = authenticate_bearer("Bearer " + token, settings)
    assert lifetime == 3600
    assert principal.user_id == "local"
    assert principal.device_id == "phone-1"
    with pytest.raises(AuthenticationError):
        authenticate_bearer("Bearer " + token + "bad", settings)
    with pytest.raises(AuthenticationError):
        authenticate_websocket(settings.api_key, "phone-1", settings)


def test_calculator_only_accepts_arithmetic():
    assert safe_calculate("2 + 3 * 4") == 14
    assert safe_calculate("(10 - 2) / 4") == 2
    with pytest.raises(ToolError):
        safe_calculate("__import__('os').system('id')")
    with pytest.raises(ToolError):
        safe_calculate("2 ** 100")
