from fastapi import Request, status
from fastapi.responses import JSONResponse


class ResourceNotFoundError(Exception):
    def __init__(self, resource_name: str, resource_id: int):
        self.resource_name = resource_name
        self.resource_id = resource_id


async def resource_not_found_handler(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, ResourceNotFoundError):
        message = f"{exc.resource_name} with ID {exc.resource_id} does not exist."
    else:
        message = "Requested resource does not exist."
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content={
            "error": "Not Found",
            "message": message,
        },
    )


async def integrity_error_handler(request: Request, exc: Exception) -> JSONResponse:
    detail = str(getattr(exc, "orig", exc))
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={
            "error": "Database Constraint Violation",
            "message": detail[:300],
        },
    )
