class ScoreError(Exception):
    """A result that can't be right. The message is shown to whoever entered it."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message
