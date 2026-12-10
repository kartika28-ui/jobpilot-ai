"""The candidate identity record (database-design.md §3.1 `candidates`).

Only the fields auth needs exist so far: email login, password hash and
role. Profile and preferences fields are added by the task that first
needs them.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from src.core.security.tokens import Role

__all__ = ["Candidate", "CandidateStatus", "Role"]


class CandidateStatus(StrEnum):
    ACTIVE = "active"
    DELETION_REQUESTED = "deletion_requested"
    DELETED = "deleted"


class Candidate(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    email_login: str
    password_hash: str
    role: Role
    status: CandidateStatus
    created_at: datetime
    updated_at: datetime
