"""Request and response models for /admin."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints
from pydantic.alias_generators import to_camel

AssignableRole = Literal["analyst", "reviewer"]


class UserAdminView(BaseModel):
    """What the Users page needs. Field names are camelCase on the wire, matching the frontend types."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: int
    name: str
    email: str
    role: str | None
    status: str
    requested_at: datetime
    reason: str
    decided_by: str | None = None  # the deciding admin's name
    decided_at: datetime | None = None
    rejection_reason: str | None = None
    deactivated_at: datetime | None = None


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: AssignableRole


class RejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=500)]


class ChangeRoleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: AssignableRole
