import datetime

from galaxy.managers.session import GalaxySessionManager
from galaxy.model import GalaxySession
from galaxy.util import now
from .base import BaseTestCase


class TestGalaxySessionManager(BaseTestCase):

    def set_up_managers(self):
        super().set_up_managers()
        self.session_manager = GalaxySessionManager(self.app.model)

    def test_validate_and_touch_session(self):
        # We need a test user
        user = self.user_manager.create(email="user@session.test", username="sessionuser", password="password")

        # Helper to create a galaxy session
        def create_session(is_valid=True, last_action=None):
            session = GalaxySession(
                is_valid=is_valid,
                user=user,
            )
            session.last_action = last_action
            self.trans.sa_session.add(session)
            self.trans.sa_session.commit()
            return session

        current_time = now()

        # 1. An expired session is invalidated.
        # Suppose duration is 20 minutes, last_action is 25 minutes ago.
        last_action = current_time - datetime.timedelta(minutes=25)
        session = create_session(is_valid=True, last_action=last_action)
        result = self.session_manager.validate_and_touch_session(
            session, session_duration_minutes=20, current_time=current_time
        )
        assert result.is_valid is False
        assert result.changed is True
        assert session.is_valid is False

        # 2. A valid session with session_duration > 0 is touched immediately.
        # Suppose duration is 20 minutes, last_action is 5 minutes ago.
        last_action = current_time - datetime.timedelta(minutes=5)
        session = create_session(is_valid=True, last_action=last_action)
        result = self.session_manager.validate_and_touch_session(
            session, session_duration_minutes=20, current_time=current_time
        )
        assert result.is_valid is True
        assert result.changed is True
        assert session.last_action == current_time

        # 3. With timeout disabled (duration=0), last_action is refreshed only when at least five minutes stale.
        # Stale case: last_action is 6 minutes ago.
        last_action = current_time - datetime.timedelta(minutes=6)
        session = create_session(is_valid=True, last_action=last_action)
        result = self.session_manager.validate_and_touch_session(
            session, session_duration_minutes=0, current_time=current_time
        )
        assert result.is_valid is True
        assert result.changed is True
        assert session.last_action == current_time

        # 4. A recent session is not written again (not changed).
        # Suppose last_action is 4 minutes ago.
        last_action = current_time - datetime.timedelta(minutes=4)
        session = create_session(is_valid=True, last_action=last_action)
        result = self.session_manager.validate_and_touch_session(
            session, session_duration_minutes=0, current_time=current_time
        )
        assert result.is_valid is True
        assert result.changed is False
        assert session.last_action == last_action  # remains unchanged

        # 5. A legacy row with last_action=None is initialized.
        session = create_session(is_valid=True, last_action=None)
        result = self.session_manager.validate_and_touch_session(
            session, session_duration_minutes=0, current_time=current_time
        )
        assert result.is_valid is True
        assert result.changed is True
        assert session.last_action == current_time

        # 6. An already-invalid session remains invalid.
        # Even if duration is 0 and it has valid last_action, if is_valid is False, it remains False.
        session = create_session(is_valid=False, last_action=current_time)
        result = self.session_manager.validate_and_touch_session(
            session, session_duration_minutes=0, current_time=current_time
        )
        assert result.is_valid is False
        assert result.changed is False
        assert session.is_valid is False
