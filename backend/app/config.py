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


settings = Settings()
