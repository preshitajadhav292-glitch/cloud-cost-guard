"""Borrowing the role that a user made for us in their own AWS account."""

from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import settings
from app.models import AwsConnection

HOME_REGION = "ap-south-1"
AWS_CONFIG = Config(
    connect_timeout=5, read_timeout=20, retries={"mode": "standard", "max_attempts": 4}
)
_TEMPLATE = Path(__file__).with_name("scan-role.yaml")


class RoleProblem(Exception):
    """The role cannot be used. The message is shown to the user."""


def scan_role_template(connection: AwsConnection) -> str:
    return (
        _TEMPLATE.read_text()
        .replace("{external_id}", connection.external_id)
        .replace("{scanner_principal_arn}", settings.scanner_principal_arn)
    )


def _assume(role_arn: str, **external_id: str) -> dict:
    sts = boto3.client("sts", region_name=HOME_REGION, config=AWS_CONFIG)
    return sts.assume_role(
        RoleArn=role_arn,
        RoleSessionName="cloud-cost-guard-scan",
        DurationSeconds=3600,
        **external_id,
    )["Credentials"]


def _is_refusal(error: ClientError) -> bool:
    return error.response["Error"]["Code"] in ("AccessDenied", "AccessDeniedException")


def open_scan_session(connection: AwsConnection) -> boto3.Session:
    """Get a temporary pass, valid for one hour, to look around one AWS account."""
    try:
        credentials = _assume(connection.scan_role_arn, ExternalId=connection.external_id)
    except ClientError as error:
        if not _is_refusal(error):
            raise
        raise RoleProblem(
            "AWS did not let us use this role. Check that the stack finished, "
            "that the ARN is correct, and that you used the role file from this page."
        ) from error
    return boto3.Session(
        aws_access_key_id=credentials["AccessKeyId"],
        aws_secret_access_key=credentials["SecretAccessKey"],
        aws_session_token=credentials["SessionToken"],
        region_name=HOME_REGION,
    )


def check_role_needs_external_id(connection: AwsConnection) -> None:
    """A role that opens without the code could be used through us by a stranger. Refuse it."""
    try:
        _assume(connection.scan_role_arn)
    except ClientError as error:
        if _is_refusal(error):
            return
        raise
    raise RoleProblem(
        "This role does not check your code, so it is not safe to use. "
        "Please create it again with the role file from this page."
    )
