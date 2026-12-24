"""Lossless types for offline logical backups; no credentials or database side effects."""

from datetime import date, datetime, timedelta
from decimal import Decimal


def encode(value):
    if isinstance(value, bytes):
        return ["bytes", value.hex()]
    if isinstance(value, datetime):
        return ["datetime", value.isoformat(sep=" ")]
    if isinstance(value, date):
        return ["date", value.isoformat()]
    if isinstance(value, timedelta):
        return ["timedelta", (value.days * 86400 + value.seconds) * 1000000 + value.microseconds]
    if isinstance(value, Decimal):
        return ["decimal", str(value)]
    if value is None or isinstance(value, (str, int, float)):
        return ["scalar", value]
    raise TypeError(f"Unsupported backup type: {type(value).__name__}")


def decode(value):
    tag, payload = value
    decoders = {
        "bytes": bytes.fromhex,
        "datetime": datetime.fromisoformat,
        "date": date.fromisoformat,
        "timedelta": lambda n: timedelta(microseconds=n),
        "decimal": Decimal,
        "scalar": lambda item: item,
    }
    return decoders[tag](payload)
