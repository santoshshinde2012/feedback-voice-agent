"""Domain and application errors. Adapters translate these, they do not invent parallel ones."""


class FeedbackError(Exception):
    """Base error for expected failures."""


class NotFoundError(FeedbackError):
    """A session id is not in the store."""


class StorageUnavailable(FeedbackError):
    """The report store cannot accept operations."""


class LiveNotConfigured(FeedbackError):
    """A live call was requested without the provider it needs."""

    def __init__(self, missing: str) -> None:
        self.missing = missing
        super().__init__(missing)


class IsolatorUnavailable(FeedbackError):
    """A Krisp backend was selected but cannot run."""


class ChatUnavailable(FeedbackError):
    """The chat provider failed or returned an unusable response."""


class ExtractionError(FeedbackError):
    """Structured feedback could not be read from the model output."""


class OfferRejected(FeedbackError):
    """A WebRTC offer or patch could not be accepted."""

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)
