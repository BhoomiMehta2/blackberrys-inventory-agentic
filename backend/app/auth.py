"""Passwords, JWT tokens, and role checks."""

import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import User

# Local demo secret. Set JWT_SECRET in the environment to override it.
JWT_SECRET = os.environ.get("JWT_SECRET", "blackberrys-dev-secret")
JWT_HOURS = 12
bearer = HTTPBearer(auto_error=False)

# analyst: read. manager: stock edits and sales. admin: also create and delete.
READ_ROLES = ("analyst", "manager", "admin")
EDIT_ROLES = ("manager", "admin")
ADMIN_ROLES = ("admin",)


def hash_password(password: str, salt: Optional[str] = None) -> str:
    """Hash a password with PBKDF2. A new salt is used when none is passed."""
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    salt, digest = stored.split("$", 1)
    check = hash_password(password, salt).split("$", 1)[1]
    return secrets.compare_digest(check, digest)


def create_token(user: User) -> str:
    payload = {
        "sub": user.username,
        "role": user.role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_HOURS),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    """Load the user from the token. Role is read from the database, not trusted from the token alone."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=401, detail="Login required")
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Login required")
    user = db.query(User).filter(User.username == payload.get("sub")).first()
    if user is None:
        raise HTTPException(status_code=401, detail="Login required")
    return user


def require_roles(*roles: str):
    """Build a dependency that rejects users whose role is not in the list."""

    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Not allowed for this role")
        return user

    return checker
