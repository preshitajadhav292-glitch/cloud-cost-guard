"""The history of everything that changed. The database refuses to edit or delete it."""

import uuid

from sqlalchemy.orm import Session

from app.models import AuditEntry


def record(
    db: Session,
    user_id: uuid.UUID,
    actor: str,
    event: str,
    subject_id: uuid.UUID,
    **details: str | None,
) -> None:
    """Saved together with the change itself: both happen, or neither does.

    Entries outlive the user, so never put a person's name or email in the details.
    """
    db.add(
        AuditEntry(
            user_id=user_id, actor=actor, event=event, subject_id=subject_id, details=details
        )
    )


def describe(entry: AuditEntry) -> str:
    facts = entry.details
    account = f"AWS account {facts.get('account')}"
    thing = facts.get("name") or facts.get("resource_id")
    if facts.get("name"):
        thing = f"{thing} ({facts['resource_id']})"
    match entry.event:
        case "account.connected":
            return f"Connected {account} with a read-only role"
        case "account.disconnected":
            return f"Disconnected {account}"
        case "user.deleted":
            return "Deleted the Cloud Cost Guard account"
        case "cleanup_role.on":
            return f"Switched cleanup on for {account}"
        case "cleanup_role.off":
            return f"Switched cleanup off for {account}"
        case "cleanup.approved":
            return f"Approved: {facts['ask']} {thing}"
        case "cleanup.cancelled":
            return f"Cancelled: {facts['ask']} {thing}"
        case "cleanup.succeeded":
            return f"{facts['done']} {thing}"
        case "cleanup.failed":
            return f"Did not {facts['ask'].lower()} {thing}. {facts['error']}"
        case "saving.ended":
            return f"{thing} is running again, so its saving stopped"
    return entry.event
