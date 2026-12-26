"""Borrowing the roles that a user made for us in their own AWS account."""

import json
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


class RoleProblem(Exception):
    """The role cannot be used. The message is shown to the user."""


def _template(file: str, external_id: str, principal_arn: str) -> str:
    return (
        Path(__file__)
        .with_name(file)
        .read_text()
        .replace("{external_id}", external_id)
        .replace("{principal_arn}", principal_arn)
    )


def scan_role_template(connection: AwsConnection) -> str:
    return _template("scan-role.yaml", connection.external_id, settings.scanner_principal_arn)


def scan_role_command(connection: AwsConnection) -> str:
    """Creates the scan role when pasted into AWS CloudShell, then shows the account number.

    Running it again updates the same role. The code is passed separately as well, because
    AWS otherwise keeps the old code when it updates a role.
    """
    return f"""cat > scan-role.yaml <<'END'
{scan_role_template(connection).rstrip()}
END
aws cloudformation deploy --region {HOME_REGION} --stack-name cloud-cost-guard \\
  --template-file scan-role.yaml --capabilities CAPABILITY_NAMED_IAM \\
  --parameter-overrides ExternalId={connection.external_id} &&
  echo "Done. Your AWS account number is $(aws sts get-caller-identity --query Account --output text)"
"""


def cleanup_role_template(connection: AwsConnection) -> str:
    return _template(
        "cleanup-role.yaml", connection.cleanup_external_id, settings.cleanup_principal_arn
    )


def _assume(role_arn: str, seconds: int = 900, **options: str) -> dict:
    sts = boto3.client("sts", region_name=HOME_REGION, config=AWS_CONFIG)
    return sts.assume_role(
        RoleArn=role_arn, RoleSessionName="cloud-cost-guard", DurationSeconds=seconds, **options
    )["Credentials"]


def _is_refusal(error: ClientError) -> bool:
    return error.response["Error"]["Code"] in ("AccessDenied", "AccessDeniedException")


def _open_session(role_arn: str, external_id: str, **options) -> boto3.Session:
    try:
        credentials = _assume(role_arn, ExternalId=external_id, **options)
    except ClientError as error:
        if not _is_refusal(error):
            raise
        raise RoleProblem(
            "AWS did not let us use this role. If you just created it, wait a minute and try again. "
            "If not, check what you typed, then create the role again with the steps on this page."
        ) from error
    return boto3.Session(
        aws_access_key_id=credentials["AccessKeyId"],
        aws_secret_access_key=credentials["SecretAccessKey"],
        aws_session_token=credentials["SessionToken"],
        region_name=HOME_REGION,
    )


def open_scan_session(connection: AwsConnection) -> boto3.Session:
    """Get a temporary pass, valid for one hour, to look around one AWS account."""
    return _open_session(connection.scan_role_arn, connection.external_id, seconds=3600)


def open_cleanup_session(
    connection: AwsConnection, actions: list[str], resource: str = "*"
) -> boto3.Session:
    """Get a 15 minute pass that allows only these actions, on only this resource."""
    limit = {
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Action": actions, "Resource": resource}],
    }
    return _open_session(
        connection.cleanup_role_arn, connection.cleanup_external_id, Policy=json.dumps(limit)
    )


def check_role_needs_external_id(role_arn: str) -> None:
    """A role that opens without the code could be used through us by a stranger. Refuse it."""
    try:
        _assume(role_arn)
    except ClientError as error:
        if _is_refusal(error):
            return
        raise
    raise RoleProblem(
        "This role does not check your code, so it is not safe to use. "
        "Please create it again with the steps on this page."
    )
