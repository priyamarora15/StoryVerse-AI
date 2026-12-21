class StoryVerseError(Exception):
    """Base domain exception for StoryVerse AI."""

    def __init__(self, message: str, code: str = "internal_error", status_code: int = 500) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class NotFoundError(StoryVerseError):
    def __init__(self, message: str = "Resource not found") -> None:
        super().__init__(message, code="not_found", status_code=404)


class ValidationError(StoryVerseError):
    def __init__(self, message: str = "Invalid request") -> None:
        super().__init__(message, code="validation_error", status_code=422)


class NarrativeConstraintError(ValidationError):
    """Raised when a model state patch violates an in-world narrative prerequisite."""

    def __init__(
        self,
        message: str,
        *,
        missing_item: str | None = None,
        held_by: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = "narrative_constraint"
        self.missing_item = missing_item
        self.held_by = held_by


class SemanticConsistencyError(ValidationError):
    """Raised when generated narrative contradicts the validated story state."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.code = "semantic_consistency_error"


class ConflictError(StoryVerseError):
    def __init__(self, message: str = "Concurrent modification conflict") -> None:
        super().__init__(message, code="conflict", status_code=409)


class ProviderError(StoryVerseError):
    def __init__(self, message: str = "AI provider request failed") -> None:
        super().__init__(message, code="provider_error", status_code=502)


class ProviderTimeoutError(StoryVerseError):
    def __init__(self, message: str = "AI provider request timed out") -> None:
        super().__init__(message, code="provider_timeout", status_code=504)
