from dataclasses import dataclass, field
import secrets
from threading import RLock
import time

TTL = 1800


class SessionError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


@dataclass
class Session:
    token: str
    index: object
    expires_at: float
    version: int = 1
    searches: list = field(default_factory=list)
    replacements: list = field(default_factory=list)


class SessionStore:
    def __init__(self, starter, max_sessions=8, clock=time.time):
        self.starter, self.max_sessions, self.clock = starter, max_sessions, clock
        self.sessions = {}
        self.lock = RLock()

    def get(self, token, create=False):
        with self.lock:
            now = self.clock()
            self.sessions = {key: value for key, value in self.sessions.items() if value.expires_at > now}
            if token in self.sessions:
                return self.sessions[token], False
            if not create:
                raise SessionError(401, 'This temporary session expired. Reload to start with the sample collection.')
            if len(self.sessions) >= self.max_sessions:
                raise SessionError(503, 'The free demo is at capacity. Please return later.')
            session = Session(secrets.token_urlsafe(32), self.starter, now + TTL)
            self.sessions[session.token] = session
            return session, True

    def reserve(self, session, kind):
        with self.lock:
            now = self.clock()
            history = getattr(session, kind)
            history[:] = [stamp for stamp in history if stamp > now - 60]
            if len(history) >= (3 if kind == 'replacements' else 30):
                raise SessionError(429, 'This session is busy. Wait a minute before trying again.')
            history.append(now)

    def replace(self, session, index, version):
        with self.lock:
            if session.expires_at <= self.clock():
                raise SessionError(401, 'This session expired while indexing. Reload to start again.')
            if session.version != version:
                raise SessionError(409, 'Your collection changed in another tab. Reload before replacing it.')
            session.index = index
            session.version += 1
