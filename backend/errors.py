class ApiError(Exception):
    """An error the user should see. It reaches the frontend as {"detail": message}."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message
