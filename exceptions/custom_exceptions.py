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
