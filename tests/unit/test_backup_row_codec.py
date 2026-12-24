from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from scripts.backup_row_codec import decode, encode


@pytest.mark.parametrize("value", [None, "中文\n'\\\u0000", 0, -10, 18446744073709551615,
                                    1.2345678901234567, Decimal("123456789.000001"),
                                    b"\x00\xff", date(2026, 12, 22),
                                    datetime(2026, 12, 22, 1, 2, 3, 123456),
                                    timedelta(days=-2, seconds=3, microseconds=1)])
def test_backup_types_survive_json_roundtrip(value):
    import json

    result = decode(json.loads(json.dumps(encode(value))))
    assert result == value
    assert type(result) is type(value)


def test_unknown_backup_type_is_rejected():
    with pytest.raises(TypeError):
        encode(object())
