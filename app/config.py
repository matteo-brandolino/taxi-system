"""Settings of the API, read from the environment variables."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Otherwise an error shows the values it received, and the password is one of them
    model_config = SettingsConfigDict(hide_input_in_errors=True)

    # No default values: if a variable is missing, the API does not start
    postgres_host: str
    postgres_port: int
    postgres_user: str
    postgres_password: SecretStr  # printed as **********, also in the logs
    postgres_db: str
