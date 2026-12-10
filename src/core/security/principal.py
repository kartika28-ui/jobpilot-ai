"""The authenticated caller, as resolved from a bearer token."""

from pydantic import BaseModel, ConfigDict

from src.core.security.tokens import Role


class Principal(BaseModel):
    model_config = ConfigDict(frozen=True)

    candidate_id: str
    email: str
    role: Role
