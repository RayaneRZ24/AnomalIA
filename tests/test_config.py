import pytest
from pydantic import ValidationError

from smartops.config import Settings


def test_signing_key_is_optional_validated_and_redacted():
    options = {"_env_file": None, "database_url": "postgresql+psycopg://test:test@localhost/test"}
    assert Settings(**options, cursor_signing_key="").cursor_signing_key is None
    with pytest.raises(ValidationError):
        Settings(**options, cursor_signing_key="short")
    key = "test-only-signing-key-not-for-production"
    configured = Settings(**options, cursor_signing_key=key)
    assert configured.cursor_signing_key.get_secret_value() == key
    assert key not in repr(configured)
