"""Domain errors. Routes translate these into HTTP status codes."""


class ContextIQError(Exception):
    status_code = 400

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class NotFoundError(ContextIQError):
    status_code = 404


class FileTooLargeError(ContextIQError):
    status_code = 413


class UnsupportedFileError(ContextIQError):
    status_code = 415


class UnprocessableDocumentError(ContextIQError):
    status_code = 422


class DependencyUnavailableError(ContextIQError):
    """Embedding model, LLM or database is unavailable."""

    status_code = 503
