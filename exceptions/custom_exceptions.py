class ServiceUnavailableError(Exception):
    """
    Raised when external service (Vision API) is unavailable
    """
    pass


class InvalidURLError(Exception):
    """
    Raised when a user-supplied URL is rejected (bad scheme, private address,
    unreachable, too large, or not an image).
    """
    pass


class ProviderError(Exception):
    """
    Raised when the configured LLM provider is unreachable or returns an
    error (network failure, auth failure, model not found, timeout).
    Maps to a retryable 503.
    """
    pass


class AnalysisError(Exception):
    """
    Raised when the LLM responded but the output could not be turned into a
    valid extraction (non-JSON output, or JSON that fails schema validation).
    Maps to a 502 — the upstream answered, but unusably.
    """
    def __init__(self, message: str, details: str = ""):
        super().__init__(message)
        self.details = details
