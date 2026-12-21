"""Short-lived, password-bound challenges shared by all API workers."""

import logging
import secrets
from hashlib import sha256
from hmac import new
from time import time

from sqlalchemy import Column, Integer, String, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .config import settings
from .db import Base, SessionLocal
from .email_service import EmailDeliveryError
from .models import User

logger = logging.getLogger(__name__)


class PasswordRecovery(Base):
    __tablename__ = "password_recovery"

    user_id = Column(Integer, primary_key=True)
    code_digest = Column(String(64))
    token_digest = Column(String(64))
    attempts = Column(Integer, nullable=False)
    expires = Column(Integer, nullable=False)
    next_request = Column(Integer, nullable=False)


def _digest(user, purpose, value):
    message = f"recovery:{purpose}:{user.id}:{user.email}:{user.password_hash}:{value}"
    return new(settings.jwt_secret.encode(), message.encode(), sha256).hexdigest()


class OTPStore:
    def deliver(self, email, send):
        # This task runs after the generic response and owns its database session.
        with SessionLocal() as db:
            user = db.query(User).filter(User.email == email).first()
            if user is None:
                return
            now = int(time())
            code = str(100000 + secrets.randbelow(900000))
            digest = _digest(user, "code", code)
            values = dict(code_digest=digest, token_digest=None, attempts=5, expires=now + 600, next_request=now + 120)
            insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
            stmt = insert(PasswordRecovery.__table__).values(user_id=user.id, **values)
            result = db.execute(
                stmt.on_conflict_do_update(
                    index_elements=["user_id"], set_=values, where=PasswordRecovery.next_request <= now
                )
            )
            issued = result.rowcount == 1
            db.commit()
            if not issued:
                return
            try:
                send(email, code)
            except EmailDeliveryError:
                logger.warning("Password recovery email delivery failed.")
                db.execute(
                    update(PasswordRecovery).where(PasswordRecovery.code_digest == digest).values(code_digest=None)
                )
                db.commit()

    def verify(self, db, user, code):
        token = secrets.token_urlsafe(32)
        now = int(time())
        digest = _digest(user, "code", code)
        challenge = update(PasswordRecovery).where(
            PasswordRecovery.user_id == user.id,
            PasswordRecovery.expires > now,
            PasswordRecovery.attempts > 0,
            PasswordRecovery.code_digest.is_not(None),
        )
        matched = db.execute(
            challenge.where(PasswordRecovery.code_digest == digest).values(
                token_digest=_digest(user, "token", token),
                code_digest=None,
                attempts=0,
                expires=now + 300,
                next_request=now + 300,
            )
        ).rowcount
        if not matched:
            db.execute(
                challenge.where(PasswordRecovery.code_digest != digest).values(attempts=PasswordRecovery.attempts - 1)
            )
        db.commit()
        return token if matched == 1 else None

    def consume(self, db, user, token):
        # The caller commits this compare-and-clear together with the password change.
        result = db.execute(
            update(PasswordRecovery)
            .where(
                PasswordRecovery.user_id == user.id,
                PasswordRecovery.expires > int(time()),
                PasswordRecovery.token_digest == _digest(user, "token", token),
            )
            .values(token_digest=None, expires=0)
        )
        return result.rowcount == 1


otp_store = OTPStore()
