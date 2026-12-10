from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.exceptions import (
    AIServiceError,
    DocumentParsingError,
    FileSizeError,
    InputValidationError,
    NoExtractableTextError,
    ProcessingError,
    UnsupportedFileTypeError,
    UnsupportedInputTypeError,
    URLFetchError
)


# Single source of truth: application exception -> HTTP status code.
# More specific classes must come before their parent classes.
ERROR_STATUS_CODES: dict[type[Exception], int] = {
    UnsupportedFileTypeError: 415,
    FileSizeError: 413,
    InputValidationError: 400,
    UnsupportedInputTypeError: 501,
    DocumentParsingError: 422,
    NoExtractableTextError: 422,
    AIServiceError: 502,
    URLFetchError: 422,
}


def get_status_code(error: Exception) -> int:

    # Walk the class hierarchy: EmptyInputError -> InputValidationError -> 400
    for error_class in type(error).__mro__:
        if error_class in ERROR_STATUS_CODES:
            return ERROR_STATUS_CODES[error_class]

    return 500


async def application_error_handler(
    request: Request,
    error: Exception
) -> JSONResponse:

    status_code = get_status_code(error)

    # Do not expose internal details for unexpected processing failures.
    detail = (
        str(error)
        if status_code != 500
        else "The analysis could not be completed"
    )

    return JSONResponse(
        status_code=status_code,
        content={"detail": detail}
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(InputValidationError, application_error_handler)
    app.add_exception_handler(ProcessingError, application_error_handler)
