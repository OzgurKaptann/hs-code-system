"""
Application-level exception types.

Define domain exceptions here so routers can catch specific errors
and return appropriate HTTP responses without leaking internal details.
"""

from fastapi import HTTPException, status


class HsCodeNotFoundError(Exception):
    """Raised when a requested HS code node does not exist."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(f"HS code not found: {code}")


class ClassificationRequestNotFoundError(Exception):
    """Raised when a classification request ID does not exist."""

    def __init__(self, request_id: str):
        self.request_id = request_id
        super().__init__(f"Classification request not found: {request_id}")


class ClassificationAlreadyConfirmedError(Exception):
    """Raised when trying to modify a request that is already confirmed."""

    def __init__(self, request_id: str):
        self.request_id = request_id
        super().__init__(f"Classification request already confirmed: {request_id}")


class InvalidIntegrationKeyError(Exception):
    """Raised when the nopCommerce integration API key is invalid."""
    pass


class ClassificationEngineError(Exception):
    """
    Raised when the classification engine encounters an unrecoverable error.
    Should be caught at the router level and returned as 500.
    """
    pass


# ---------------------------------------------------------------
# HTTP exception factories — use these in routers for consistency
# ---------------------------------------------------------------

def http_not_found(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def http_conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def http_unauthorized(detail: str = "Invalid or missing API key") -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


def http_bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def http_service_unavailable(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=detail)
