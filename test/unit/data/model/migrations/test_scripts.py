import random

import pytest

from galaxy.model.migrations.exceptions import (
    DatabaseDoesNotExistError,
    DatabaseNotInitializedError,
)
from galaxy.model.migrations.scripts import (
    LegacyManageDb,
    verify_database_is_initialized,
)


@pytest.fixture(autouse=True)
def set_db_urls(monkeypatch):
    # Do not try to access galaxy config; values not needed.
    def no_config_call(self):
        self.gxy_url = "a string"
        self.tsi_url = "a string"

    monkeypatch.setattr(LegacyManageDb, "_load_db_urls", no_config_call)


class TestLegacyManageDb:
    @pytest.mark.parametrize("arg_name", LegacyManageDb.LEGACY_CONFIG_FILE_ARG_NAMES)
    def test_rename_config_arg(self, arg_name):
        # `-c|--config|__config-file` should be renamed to `--galaxy-config`
        argv = ["caller", "--alembic-config", "path-to-alembic", arg_name, "path-to-galaxy", "upgrade", "--version=abc"]
        LegacyManageDb().rename_config_argument(argv)
        assert argv == [
            "caller",
            "--alembic-config",
            "path-to-alembic",
            "--galaxy-config",
            "path-to-galaxy",
            "upgrade",
            "--version=abc",
        ]

    def test_rename_config_arg_reordered_args(self):
        # `-c|--config|__config-file` should be renamed to `--galaxy-config`
        argv = ["caller", "--alembic-config", "path-to-alembic", "upgrade", "--version=abc", "-c", "path-to-galaxy"]
        LegacyManageDb().rename_config_argument(argv)
        assert argv == [
            "caller",
            "--alembic-config",
            "path-to-alembic",
            "upgrade",
            "--version=abc",
            "--galaxy-config",
            "path-to-galaxy",
        ]


def test_verify_database_is_init_raises_error_if_no_database():
    nonexistant_path = str(random.random())[2:]
    db_url = f"sqlite:////{nonexistant_path}"
    with pytest.raises(DatabaseDoesNotExistError):
        verify_database_is_initialized(db_url)


def test_verify_database_is_init_raises_error_if_database_not_initialized(sqlite_memory_url):
    with pytest.raises(DatabaseNotInitializedError):
        verify_database_is_initialized(sqlite_memory_url)


def test_delete_galaxy_sessions_cutoff():
    import datetime

    from galaxy.model.scripts.delete_galaxy_sessions import _get_default_max_update_time

    # 1. January date: 2026-01-15 -> should return 2025-12-16 (30 days ago)
    jan_date = datetime.date(2026, 1, 15)
    cutoff = _get_default_max_update_time(jan_date)
    assert cutoff == datetime.date(2025, 12, 16)

    # 2. March 31: 2026-03-31 -> should return 2026-03-01 (30 days ago)
    march_31 = datetime.date(2026, 3, 31)
    cutoff = _get_default_max_update_time(march_31)
    assert cutoff == datetime.date(2026, 3, 1)

    # 3. Leap year: 2024-03-01 -> should return 2024-01-31 (30 days ago, since 2024 is leap year, Feb has 29 days)
    leap_date = datetime.date(2024, 3, 1)
    cutoff = _get_default_max_update_time(leap_date)
    assert cutoff == datetime.date(2024, 1, 31)

    # 4. Standard 30-day cutoff check
    some_date = datetime.date(2026, 6, 23)
    cutoff = _get_default_max_update_time(some_date)
    assert cutoff == datetime.date(2026, 5, 24)
