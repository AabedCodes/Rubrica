"""Web API errors: one fixed code per response, never request text (01-interfaces.md §10.1)."""

from fastapi.responses import JSONResponse

STATUS = {
    "invalid_request": 400,
    "deadline_passed": 400,
    "unauthenticated": 401,
    "invalid_credentials": 401,
    "totp_invalid": 401,
    "reauth_required": 401,
    "csrf_invalid": 403,
    "forbidden": 403,
    "not_found": 404,
    "rate_limited": 429,
    "internal": 500,
}


class ApiError(Exception):
    """Raise ApiError("not_found") in any route or dependency."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
        self.status = STATUS[code]


def error_response(code: str) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=STATUS[code])
