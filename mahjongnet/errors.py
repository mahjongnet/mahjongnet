class ServiceError(Exception):
    """Something the person asked for can't be done. The message is shown to them."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


class NotAllowed(ServiceError):
    """Something that only others may do. An admin of the server can, once they've confirmed that they want to use their powers."""

    def __init__(self, message: str):
        super().__init__(message, 403)


class ScoreError(ServiceError):
    """A result that can't be right."""
