"""
Dataset adapters, by name. An adapter is a function `read(path)` that yields
canonical `Pair`s. Register a new one here (see README.md).
"""
from facility_dedupe_evaluation.adapters import (
    canonical_csv,
    pairs_geo,
)

ADAPTERS = {
    'canonical_csv': canonical_csv.read,
    'pairs_geo': pairs_geo.read,
}
