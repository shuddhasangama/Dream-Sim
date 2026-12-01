"""Strict, shared page-number validation for request query strings."""


def page_number(raw: str) -> int:
    if type(raw) is not str or not 1 <= len(raw) <= 5 or not raw.isascii() or not raw.isdecimal():
        raise ValueError('Invalid page.')
    page = int(raw)
    if not 1 <= page <= 10000:
        raise ValueError('Invalid page.')
    return page
