"""Tunable settings."""

from pydantic import BaseModel, ConfigDict, Field


class Config(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # Two passes with different chunk sizes, so stale reply-buffer bytes cannot agree.
    pass_chunks: tuple[int, int] = (32, 29)
    write_chunk: int = Field(default=16, ge=1, le=32)
    verify_window: int = Field(default=16, ge=3, le=32)
    reply_delay: float = Field(default=0.05, ge=0)
    write_delay: float = Field(default=0.1, ge=0)  # the firmware waits 15 ms per EEPROM page
    factory_delay: float = Field(default=2.0, ge=0)  # factory mode entry saves several words
    read_retries: int = Field(default=25, ge=1)  # long replies often repeat a byte
