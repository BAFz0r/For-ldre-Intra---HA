class FskintraError(Exception):
    """Base error."""

class FskintraAuthenticationError(FskintraError):
    """Credentials or authentication flow failed."""

class FskintraConnectionError(FskintraError):
    """Network communication failed."""

class FskintraParsingError(FskintraError):
    """Remote response could not be parsed."""
