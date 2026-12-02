"""Safe readers for JSON request bodies.

`request.get_json(silent=True) or {}` is not enough: a body of `"x"`, `5` or `[1]` is valid JSON and truthy, so
the next `.get(...)` raised and the visitor saw a 500. And a number where text was expected broke `.strip()`.
"""
from flask import request


def json_body():
    """The JSON body if it is an object, otherwise {} (never a list, string or number)."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def text(data, key, default=""):
    """data[key] as stripped text. Anything that is not a string (number, list, object, null) counts as empty."""
    value = data.get(key) if isinstance(data, dict) else None
    return value.strip() if isinstance(value, str) else default


def raw_text(data, key):
    """Like text() but untouched: for passwords, where spaces are part of the value."""
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, str) else ""
