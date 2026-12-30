from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=2000)]
Money = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,19}$")]
MAX_BIGINT = 9223372036854775807


class WalkupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    venue_id: Annotated[int, Field(gt=0, le=MAX_BIGINT, strict=True)]
    valid_from: date
    valid_to: date
    multiplier: Annotated[Decimal, Field(ge=1, le=10, max_digits=6, decimal_places=3)] | None
    reason: Reason

    @model_validator(mode="after")
    def valid_range(self):
        if self.valid_from > self.valid_to:
            raise ValueError("valid_from must not exceed valid_to")
        if (self.valid_to - self.valid_from).days > 365:
            raise ValueError("Rule duration cannot exceed 366 days")
        return self


class OverrideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    show_id: Annotated[int, Field(gt=0, le=MAX_BIGINT, strict=True)]
    gross_paise: Money | None
    net_paise: Money | None
    reason: Reason

    @model_validator(mode="after")
    def valid_money(self):
        if (self.gross_paise is None) != (self.net_paise is None):
            raise ValueError("Supply both amounts, or null for both to clear")
        if self.gross_paise is not None:
            gross, net = int(self.gross_paise), int(self.net_paise)
            if gross > MAX_BIGINT or net > gross:
                raise ValueError("Amounts must fit signed bigint; net cannot exceed gross")
        return self


class ShowStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    show_id: Annotated[int, Field(gt=0, le=MAX_BIGINT, strict=True)]
    status: Literal["scheduled", "cancelled"]
    reason: Reason
