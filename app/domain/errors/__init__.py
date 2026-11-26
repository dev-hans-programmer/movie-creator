from collections.abc import Mapping
from types import MappingProxyType


class AppError(Exception):
    code = "INTERNAL_ERROR"
    public_message = "An internal error occurred"
    retryable = False

    def __init__(self, *, metadata: Mapping[str, object] | None = None) -> None:
        super().__init__(self.public_message)
        self.metadata = MappingProxyType(dict(metadata or {}))


class ApplicationError(AppError):
    pass


class ResourceNotFoundError(ApplicationError):
    code = "RESOURCE_NOT_FOUND"
    public_message = "The requested resource was not found"


class InvalidInputError(ApplicationError):
    code = "INVALID_INPUT"
    public_message = "The supplied input is invalid"


class InfrastructureError(AppError):
    pass


class DatabaseError(InfrastructureError):
    code = "DATABASE_ERROR"
