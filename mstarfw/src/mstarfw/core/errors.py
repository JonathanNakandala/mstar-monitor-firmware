"""Exceptions. Everything the library raises on purpose derives from MstarfwError."""


class MstarfwError(Exception):
    """Base class."""


class FormatError(MstarfwError):
    """The bytes do not have the expected structure."""


class BoundsError(FormatError):
    """A read or a slice would leave its buffer."""


class ChecksumError(FormatError):
    """A stored checksum does not match."""


class RefusedError(MstarfwError):
    """The operation is refused on purpose (protected region, overwrite, signature, size limit)."""


class UnsupportedError(MstarfwError):
    """A known but unimplemented variant."""


class GuardError(RefusedError):
    """An edit's expected-old-bytes guard did not match what the image holds (nothing was changed)."""
