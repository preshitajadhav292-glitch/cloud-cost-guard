from pydantic import SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Read from environment variables, so no secret is ever written in the code."""

    db_host: str = "localhost"
    db_port: int = 5432
    db_user: str
    db_password: SecretStr
    db_name: str

    frontend_origin: str
    cookie_secure: bool = True  # only the laptop setup turns this off, because it has no HTTPS

    # The same value is set in Netlify. With it, only requests from our website get in.
    # Empty on the laptop, where there is no Netlify.
    netlify_proxy_secret: SecretStr = SecretStr("")
    api_docs: bool = False  # the /docs page, only for the laptop

    # The pretend AWS is in use, so every page and email must say that the numbers are not real.
    sample_data: bool = False

    smtp_host: str
    smtp_port: int = 587
    smtp_tls: bool = True
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    email_from: str

    # The one identity that users allow to borrow their scan role.
    scanner_principal_arn: str
    # A different identity, for the cleanup role. Leave it empty to run without cleanup.
    cleanup_principal_arn: str = ""


settings = Settings()
