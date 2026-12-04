"""Small parsing helpers shared by adapters."""
import csv
from typing import Iterator, Optional

from facility_dedupe_evaluation.harness.schema import (
    CONFIRMED,
    REJECTED,
    SchemaError,
)

_LABELS = {'CONFIRMED': CONFIRMED, 'REJECTED': REJECTED,
           '1': CONFIRMED, '0': REJECTED}
_TRUE = {'1', 'true', 't', 'yes', 'y'}
_FALSE = {'0', 'false', 'f', 'no', 'n', ''}


def read_csv(path: str) -> Iterator[dict]:
    with open(path, newline='', encoding='utf-8') as f:
        yield from csv.DictReader(f)


def text(value: Optional[str]) -> str:
    return (value or '').strip()


def optional_text(value: Optional[str]) -> Optional[str]:
    value = text(value)
    return value or None


def optional_float(value: Optional[str]) -> Optional[float]:
    value = text(value)
    return float(value) if value else None


def label(value: Optional[str]) -> int:
    key = text(value).upper()
    if key not in _LABELS:
        raise SchemaError(
            f'unknown label {value!r}: expected CONFIRMED/REJECTED or 1/0')
    return _LABELS[key]


def flag(value: Optional[str]) -> bool:
    key = text(value).lower()
    if key in _TRUE:
        return True
    if key in _FALSE:
        return False
    raise SchemaError(f'not a boolean: {value!r}')
