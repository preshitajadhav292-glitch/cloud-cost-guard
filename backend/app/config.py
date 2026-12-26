from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Read from environment variables, so no secret is ever written in the code."""

    # A wrong setting must not write the other ones, with their secrets, into the log.
    model_config = SettingsConfigDict(hide_input_in_errors=True)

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

    # Our free host blocks normal email ports, so the live site sends through Gmail's web address.
    # Make the values with backend/dev/gmail_login.py. Without them, the mail server below is used.
    gmail_client_id: str = ""
    gmail_client_secret: SecretStr = SecretStr("")
    gmail_refresh_token: SecretStr = SecretStr("")

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_tls: bool = True
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    email_from: str

    # Where our public keys are published. A user's AWS checks our passes against them, so this
    # address can never change: every role that users have made for us names it.
    aws_issuer: str
    # The private keys that sign the passes. Each worker gets only its own, and the API gets none.
    # The pretend AWS does not check signatures, so with sample data they may stay empty.
    scan_key: SecretStr = SecretStr("")
    cleanup_key: SecretStr = SecretStr("")
    cleanup_available: bool = False


settings = Settings()
