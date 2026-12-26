"""Borrowing the roles that a user made for us in their own AWS account."""

import json
import logging
from pathlib import Path

import boto3
from botocore import UNSIGNED
from botocore.config import Config
from botocore.exceptions import ClientError

from app.aws import passes
from app.models import AwsConnection

log = logging.getLogger(__name__)

HOME_REGION = "ap-south-1"
AWS_CONFIG = Config(
    connect_timeout=5, read_timeout=20, retries={"mode": "standard", "max_attempts": 4}
)


class RoleProblem(Exception):
    """The role cannot be used. The message is shown to the user."""


def _template(file: str, code: str, job: passes.Job) -> str:
    return (
        Path(__file__)
        .with_name(file)
        .read_text()
        .replace("{code}", code)
        .replace("{issuer}", passes.issuer(job))
        .replace("{issuer_name}", passes.issuer(job).removeprefix("https://"))
        .replace("{audience}", passes.AUDIENCE)
    )


def scan_role_template(connection: AwsConnection) -> str:
    return _template("scan-role.yaml", connection.external_id, "scan")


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
    return _template("cleanup-role.yaml", connection.cleanup_external_id, "cleanup")


def _assume(role_arn: str, code: str, job: passes.Job, seconds: int = 900, **options: str) -> dict:
    # We have no AWS account and no AWS keys. The pass alone proves who we are.
    sts = boto3.client(
        "sts", region_name=HOME_REGION, config=AWS_CONFIG.merge(Config(signature_version=UNSIGNED))
    )
    return sts.assume_role_with_web_identity(
        RoleArn=role_arn,
        RoleSessionName="cloud-cost-guard",
        WebIdentityToken=passes.sign(job, code),
        DurationSeconds=seconds,
        **options,
    )["Credentials"]


def _open_session(role_arn: str, code: str, job: passes.Job, **options) -> boto3.Session:
    try:
        credentials = _assume(role_arn, code, job, **options)
    except ClientError as error:
        # AWS says InvalidIdentityToken when the account was never told about our public keys.
        if error.response["Error"]["Code"] not in ("AccessDenied", "InvalidIdentityToken"):
            raise
        log.warning("AWS refused our pass: %s", error)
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
    return _open_session(connection.scan_role_arn, connection.external_id, "scan", seconds=3600)


def open_cleanup_session(
    connection: AwsConnection, actions: list[str], resource: str = "*"
) -> boto3.Session:
    """Get a 15 minute pass that allows only these actions, on only this resource."""
    limit = {
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Action": actions, "Resource": resource}],
    }
    return _open_session(
        connection.cleanup_role_arn,
        connection.cleanup_external_id,
        "cleanup",
        Policy=json.dumps(limit),
    )


def check_role_needs_code(role_arn: str, job: passes.Job) -> None:
    """A role that opens with any code could be used through us by a stranger. Refuse it."""
    try:
        _assume(role_arn, "not-the-right-code", job)
    except ClientError as error:
        if error.response["Error"]["Code"] == "AccessDenied":
            return
        raise
    raise RoleProblem(
        "This role does not check your code, so it is not safe to use. "
        "Please create it again with the steps on this page."
    )
