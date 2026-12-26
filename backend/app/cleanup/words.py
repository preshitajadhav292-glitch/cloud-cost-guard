"""What each cleanup does, and how we say it."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CleanupWords:
    action: str
    button: str
    ask: str
    approve: str
    done: str
    can_undo: bool
    undo: str


# Oversized servers are missing on purpose: making one smaller needs downtime, so it is advice only.
CLEANUPS = {
    "idle_ec2": CleanupWords(
        action="stop_instance",
        button="Stop it",
        ask="Stop server",
        approve="Approve and stop the server",
        done="Stopped server",
        can_undo=True,
        undo="Yes. Start it again any time in AWS. Its disk still costs money, its public IP "
        "may change, and anything on temporary (instance store) disks is lost.",
    ),
    "unattached_ebs": CleanupWords(
        action="delete_volume",
        button="Delete it",
        ask="Delete disk",
        approve="Approve and delete the disk",
        done="Deleted disk",
        can_undo=False,
        undo="No. Everything on this disk is lost for good.",
    ),
    "unused_eip": CleanupWords(
        action="release_address",
        button="Release it",
        ask="Release IP address",
        approve="Approve and release the address",
        done="Released IP address",
        can_undo=False,
        undo="Treat it as no. You will probably not get the same address back.",
    ),
    "old_snapshot": CleanupWords(
        action="delete_snapshot",
        button="Delete it",
        ask="Delete snapshot",
        approve="Approve and delete the snapshot",
        done="Deleted snapshot",
        can_undo=False,
        undo="No. You cannot restore from it afterwards.",
    ),
}
