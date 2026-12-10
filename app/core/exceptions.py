class InputValidationError(Exception):
    pass


class UnsupportedFileTypeError(InputValidationError):
    pass


class FileSizeError(InputValidationError):
    pass


class EmptyInputError(InputValidationError):
    pass


class InvalidURLError(InputValidationError):
    pass


class InvalidContentError(InputValidationError):
    pass


class ProcessingError(Exception):
    pass


class DocumentParsingError(ProcessingError):
    pass


class NoExtractableTextError(ProcessingError):
    pass


class UnsupportedInputTypeError(ProcessingError):
    pass


class AIServiceError(ProcessingError):
    pass


class URLFetchError(ProcessingError):
    pass