import datetime
import logging
from typing import (
    NamedTuple,
    Optional,
)

from sqlalchemy import (
    select,
    true,
)
from sqlalchemy.orm import joinedload

from galaxy.model.base import SharedModelMapping
from galaxy.util import now

log = logging.getLogger(__name__)


class SessionValidationResult(NamedTuple):
    is_valid: bool
    changed: bool


class GalaxySessionManager:
    """Manages GalaxySession."""

    def __init__(self, model: SharedModelMapping):
        self.model = model
        self.sa_session = model.context

    def get_session_from_session_key(self, session_key: str):
        """Returns GalaxySession if session_key is valid."""
        # going through self.model since this can be used by Galaxy or Toolshed despite
        # type annotations
        stmt = (
            select(self.model.GalaxySession)
            .where(self.model.GalaxySession.session_key == session_key)
            .where(self.model.GalaxySession.is_valid == true())
            .options(joinedload(self.model.GalaxySession.user))
            .limit(1)
        )
        return self.sa_session.scalars(stmt).first()

    def validate_and_touch_session(
        self,
        galaxy_session,
        session_duration_minutes: int,
        current_time: Optional[datetime.datetime] = None,
    ) -> SessionValidationResult:
        """Validates the inactivity duration and touches the session if valid."""
        if not galaxy_session.is_valid:
            return SessionValidationResult(is_valid=False, changed=False)

        if current_time is None:
            current_time = now()

        if session_duration_minutes > 0:
            if galaxy_session.last_action:
                expiration_time = galaxy_session.last_action + datetime.timedelta(minutes=session_duration_minutes)
            else:
                expiration_time = current_time

            if expiration_time < current_time:
                galaxy_session.is_valid = False
                return SessionValidationResult(is_valid=False, changed=True)
            else:
                galaxy_session.last_action = current_time
                return SessionValidationResult(is_valid=True, changed=True)
        else:
            if galaxy_session.last_action is None:
                galaxy_session.last_action = current_time
                return SessionValidationResult(is_valid=True, changed=True)

            time_diff = current_time - galaxy_session.last_action
            if time_diff >= datetime.timedelta(minutes=5):
                galaxy_session.last_action = current_time
                return SessionValidationResult(is_valid=True, changed=True)
            else:
                return SessionValidationResult(is_valid=True, changed=False)
