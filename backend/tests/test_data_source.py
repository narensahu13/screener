from __future__ import annotations

from app.config import Settings
from app.data.mock import MockSource
from app.data.source import create_data_source


def test_create_data_source_defaults_to_mock() -> None:
    source = create_data_source(Settings(data_source="mock"))
    assert isinstance(source, MockSource)


def test_create_data_source_falls_back_when_angelone_creds_missing() -> None:
    source = create_data_source(
        Settings(
            data_source="angelone",
            angel_api_key="",
            angel_client_code="",
            angel_password="",
            angel_totp_secret="",
        )
    )
    assert isinstance(source, MockSource)


def test_create_data_source_falls_back_when_upstox_token_missing() -> None:
    source = create_data_source(Settings(data_source="upstox", upstox_access_token=""))
    assert isinstance(source, MockSource)
