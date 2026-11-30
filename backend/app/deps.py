from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from .auth import user_by_token
from .database import get_db
from .models import StaffRole, StaffUser


def bearer(authorization: str = Header(default="")) -> str:
    return authorization.removeprefix("Bearer ").strip()


def current_staff(token: str = Depends(bearer), db: Session = Depends(get_db)) -> StaffUser:
    user = user_by_token(db, token)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Tizimga qayta kiring")
    return user


def require_role(*roles: StaffRole):
    def checker(user: StaffUser = Depends(current_staff)) -> StaffUser:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu amal uchun huquqingiz yo'q")
        return user

    return checker


require_admin = require_role(StaffRole.ADMIN)
require_washer = require_role(StaffRole.WASHER, StaffRole.ADMIN)
require_courier = require_role(StaffRole.COURIER, StaffRole.ADMIN)
