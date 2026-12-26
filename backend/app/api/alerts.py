import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.auth import CurrentUser, Message, UserOut
from app.database import Db
from app.models import Alert, User

router = APIRouter()


class SettingsIn(BaseModel):
    alerts_enabled: bool


class UnsubscribeIn(BaseModel):
    token: uuid.UUID


@router.patch("/me")
def change_settings(body: SettingsIn, user: CurrentUser, db: Db) -> UserOut:
    user.alerts_enabled = body.alerts_enabled
    db.commit()
    return UserOut.model_validate(user)


@router.post("/alerts/unsubscribe")
def unsubscribe(body: UnsubscribeIn, db: Db) -> Message:
    """Works without logging in. All that the link in an email can do is stop the emails."""
    alert = db.get(Alert, body.token)
    if not alert:
        raise HTTPException(400, "This link does not work. Log in to change your emails.")
    db.get(User, alert.user_id).alerts_enabled = False
    db.commit()
    return Message(message="We will not email you about waste any more.")
