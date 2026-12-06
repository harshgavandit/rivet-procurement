"""Escaping for user-supplied PostgreSQL search text."""


def like(text):
    """Match user search text literally inside an ILIKE pattern."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
