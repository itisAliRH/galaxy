import datetime
import uuid

import requests

from sqlalchemy import select

from galaxy.model import GalaxySession
from galaxy.util import now
from galaxy_test.driver import integration_util


class TestSessionLifecycleTimeoutEnabled(integration_util.IntegrationTestCase):
    @classmethod
    def handle_galaxy_config_kwds(cls, config):
        super().handle_galaxy_config_kwds(config)
        # Enable session duration: 1 minute
        config["session_duration"] = 1

    def test_session_lifecycle_timeout(self):
        # Retrieve or create a test user
        user = self._app.model.session.scalars(select(self._app.model.User)).first()
        assert user is not None

        # Create a database session manually
        session_key = str(uuid.uuid4()).replace("-", "")
        db_session = GalaxySession(
            is_valid=True,
            user=user,
            session_key=session_key,
        )
        db_session.last_action = now()
        self._app.model.session.add(db_session)
        self._app.model.session.commit()

        # Set the cookie in the interactor
        encoded_guid = self._app.security.encode_guid(session_key)
        if isinstance(encoded_guid, bytes):
            encoded_guid = encoded_guid.decode("utf-8")
        self.galaxy_interactor.cookies = requests.cookies.cookiejar_from_dict(
            {"galaxysession": encoded_guid}
        )

        # 1. Verify a FastAPI request resolves the session and updates last_action
        # Let's set last_action to 10 seconds ago
        original_last_action = now() - datetime.timedelta(seconds=10)
        db_session.last_action = original_last_action
        self._app.model.session.add(db_session)
        self._app.model.session.commit()

        response = self._get("users/current", anon=True)
        self._assert_status_code_is_ok(response)

        self._app.model.session.refresh(db_session)
        assert db_session.last_action > original_last_action

        # 2. Expired session cannot access and gets marked invalid
        # Set last_action to 2 minutes ago (expired)
        db_session.last_action = now() - datetime.timedelta(minutes=2)
        self._app.model.session.add(db_session)
        self._app.model.session.commit()

        response = self._get("users", anon=True)
        assert response.status_code in (401, 403)

        self._app.model.session.refresh(db_session)
        assert db_session.is_valid is False


class TestSessionLifecycleTimeoutDisabled(integration_util.IntegrationTestCase):
    @classmethod
    def handle_galaxy_config_kwds(cls, config):
        super().handle_galaxy_config_kwds(config)
        config["session_duration"] = 0

    def test_session_lifecycle_no_timeout(self):
        # Retrieve or create a test user
        user = self._app.model.session.scalars(select(self._app.model.User)).first()
        assert user is not None

        # Create a database session manually
        session_key = str(uuid.uuid4()).replace("-", "")
        db_session = GalaxySession(
            is_valid=True,
            user=user,
            session_key=session_key,
        )
        db_session.last_action = now()
        self._app.model.session.add(db_session)
        self._app.model.session.commit()

        # Set the cookie in the interactor
        encoded_guid = self._app.security.encode_guid(session_key)
        if isinstance(encoded_guid, bytes):
            encoded_guid = encoded_guid.decode("utf-8")
        self.galaxy_interactor.cookies = requests.cookies.cookiejar_from_dict(
            {"galaxysession": encoded_guid}
        )

        # 1. Stale write throttle (5 minutes)
        # Set last_action to 3 minutes ago.
        current_time = now()
        db_session.last_action = current_time - datetime.timedelta(minutes=3)
        self._app.model.session.add(db_session)
        self._app.model.session.commit()

        response = self._get("users/current", anon=True)
        self._assert_status_code_is_ok(response)

        # last_action should NOT have been updated
        self._app.model.session.refresh(db_session)
        assert (db_session.last_action - (current_time - datetime.timedelta(minutes=3))).total_seconds() < 1.0

        # Set last_action to 6 minutes ago.
        db_session.last_action = current_time - datetime.timedelta(minutes=6)
        self._app.model.session.add(db_session)
        self._app.model.session.commit()

        response = self._get("users/current", anon=True)
        self._assert_status_code_is_ok(response)

        # last_action should be updated
        self._app.model.session.refresh(db_session)
        assert (now() - db_session.last_action).total_seconds() < 10.0

        # 2. Legacy authenticated request
        # Reset last_action to 6 minutes ago
        db_session.last_action = current_time - datetime.timedelta(minutes=6)
        self._app.model.session.add(db_session)
        self._app.model.session.commit()

        # Call legacy route (root)
        response = self._get("/root", anon=True)
        self._assert_status_code_is_ok(response)

        # last_action should be updated by legacy request
        self._app.model.session.refresh(db_session)
        assert (now() - db_session.last_action).total_seconds() < 10.0
