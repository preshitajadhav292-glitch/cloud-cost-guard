from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.auth import CurrentUser
from app.database import Db
from app.models import AwsConnection, Finding, User, UserSavings
from app.services.rupees import latest_rate, to_rupees


def check_admin(user: CurrentUser) -> None:
    if user.role != "admin":
        raise HTTPException(403, "This page is only for admins.")


router = APIRouter(prefix="/admin", dependencies=[Depends(check_admin)])


class TotalsOut(BaseModel):
    """Totals only. Nothing in here says which person or AWS account a number came from."""

    users: int
    waste_rupees_per_month: int
    waste_is_upper_bound: bool
    saved_rupees_so_far: int
    saving_rupees_per_month: int
    saving_is_upper_bound: bool
    cleanups: int


@router.get("/totals")
def totals(db: Db) -> TotalsOut:
    """Real people only: accounts marked as internal, such as our own, are left out."""
    is_real = User.is_internal.is_(False)

    users = db.scalar(select(func.count()).where(is_real, User.email_verified_at.is_not(None)))

    # The same item can be saved more than once, for example after someone connects their AWS
    # account again. Only its newest entry counts, so nothing is added up twice.
    newest = (
        select(Finding.status, Finding.monthly_cost_usd, Finding.is_upper_bound)
        .join(AwsConnection, AwsConnection.id == Finding.connection_id)
        .join(User, User.id == AwsConnection.user_id)
        .where(is_real)
        .distinct(AwsConnection.aws_account_id, Finding.region, Finding.resource_id)
        .order_by(
            AwsConnection.aws_account_id,
            Finding.region,
            Finding.resource_id,
            Finding.last_seen_at.desc(),
        )
        .subquery()
    )
    # Something the person needs is not waste.
    waste_usd, waste_is_upper_bound = db.execute(
        select(
            func.coalesce(func.sum(newest.c.monthly_cost_usd), 0),
            func.coalesce(func.bool_or(newest.c.is_upper_bound), False),
        ).where(newest.c.status != "dismissed")
    ).one()

    cleanups, now_usd, so_far_usd, saving_is_upper_bound = db.execute(
        select(
            func.coalesce(func.sum(UserSavings.cleanups), 0),
            func.coalesce(func.sum(UserSavings.now_usd_month), 0),
            func.coalesce(func.sum(UserSavings.so_far_usd), 0),
            func.coalesce(func.bool_or(UserSavings.is_upper_bound), False),
        )
        .join(User, User.id == UserSavings.user_id)
        .where(is_real)
    ).one()

    rate = latest_rate(db)
    return TotalsOut(
        users=users,
        waste_rupees_per_month=to_rupees(waste_usd, rate),
        waste_is_upper_bound=waste_is_upper_bound,
        saved_rupees_so_far=to_rupees(so_far_usd, rate),
        saving_rupees_per_month=to_rupees(now_usd, rate),
        saving_is_upper_bound=saving_is_upper_bound,
        cleanups=cleanups,
    )
