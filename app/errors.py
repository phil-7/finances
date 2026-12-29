class NotFoundError(Exception):
    """The requested record does not exist. Returned to the client as a 404."""


class InvalidInputError(Exception):
    """The request breaks a business rule. Returned to the client as a 400."""
