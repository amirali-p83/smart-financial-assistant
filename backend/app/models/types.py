import uuid
from datetime import datetime
from enum import Enum as PyEnum

from sqlalchemy import DateTime, Enum, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

ENUM_LENGTH = 24


def enum_type(enum_cls: type[PyEnum]) -> Enum:
    """Store enum *values* as VARCHAR (CHECK constraints are created by the migration)."""
    return Enum(
        enum_cls,
        native_enum=False,
        length=ENUM_LENGTH,
        create_constraint=False,
        validate_strings=True,
        values_callable=lambda members: [member.value for member in members],
    )


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )


def created_at_column() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
