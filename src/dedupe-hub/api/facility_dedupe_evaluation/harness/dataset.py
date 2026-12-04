"""
Load a source file through an adapter and resolve the facility key the
splits group on.

Facility-key rules (the report records which one applied):
1. Every pair has a `facility_id`: use it ("provided").
2. Some pairs have one and some don't: fail. Mixing real IDs and derived
   keys would split one facility into two groups.
3. No pair has one and there are merge rows: fail. A merge row joins two
   facilities, and the derived key can only name the canonical one.
4. No pair has one and there are no merge rows: derive the key from the
   facility side's name, address and country ("derived").

Legacy-confidence rules (the report records which one applied). Merge rows
never have a legacy confidence; these rules are about the other pairs:
1. Every non-merge pair has one: legacy and the band slice use it
   ("provided").
2. Some have one and some don't: fail. Legacy would count the pairs without
   one as missed, and the band slice would silently drop them, so legacy
   would look worse than it is.
3. None has one: the dataset loads ("absent"). Legacy is an optional
   comparison: without it the run skips legacy and the legacy band slice.
"""
import hashlib
import logging
from dataclasses import dataclass
from typing import Callable, Iterable

from facility_dedupe_evaluation.harness.schema import (
    Pair,
    PairSet,
    SchemaError,
)

logger = logging.getLogger(__name__)

KEY_PROVIDED = 'provided'
KEY_DERIVED = 'derived (sha1 of facility name, address, country)'

CONFIDENCE_PROVIDED = 'provided'
CONFIDENCE_ABSENT = 'absent'

Adapter = Callable[[str], Iterable[Pair]]


@dataclass(frozen=True)
class Dataset:
    pairs: PairSet
    facility_key_source: str
    legacy_confidence_source: str


def _norm(value: str) -> str:
    return ' '.join((value or '').lower().split())


def derived_facility_key(pair: Pair) -> str:
    raw = '\x1f'.join(
        (_norm(pair.fac_name), _norm(pair.fac_address),
         _norm(pair.fac_country)))
    return 'derived-' + hashlib.sha1(raw.encode('utf-8')).hexdigest()


def resolve_facility_keys(pairs: Iterable[Pair]):
    pairs = list(pairs)
    with_id = sum(1 for p in pairs if p.facility_id)
    if pairs and with_id == len(pairs):
        return pairs, KEY_PROVIDED
    if with_id:
        raise SchemaError(
            f'{with_id} of {len(pairs)} pairs have a facility_id. Either '
            'every pair needs one or none may have one; a mix would put one '
            'facility in two groups.')
    if any(p.is_merge for p in pairs):
        raise SchemaError(
            'The dataset has merge rows but no facility_id. A merge row '
            'joins two facilities, so it needs real IDs on both sides.')
    logger.warning(
        'No facility_id in the dataset: grouping on a key derived from the '
        'facility name, address and country. Two facilities with identical '
        'values share a group.')
    return [p.with_facility_id(derived_facility_key(p)) for p in pairs], \
        KEY_DERIVED


def legacy_confidence_source(pairs: Iterable[Pair]) -> str:
    plain = [p for p in pairs if not p.is_merge]
    with_conf = sum(1 for p in plain if p.legacy_confidence is not None)
    if with_conf == len(plain):
        return CONFIDENCE_PROVIDED
    if with_conf:
        raise SchemaError(
            f'{with_conf} of {len(plain)} non-merge pairs have a '
            'legacy_confidence. Either every non-merge pair needs one or '
            'none may have one; legacy would count the rest as missed.')
    logger.info('No legacy_confidence in the dataset: legacy and the legacy '
                'band slice are skipped.')
    return CONFIDENCE_ABSENT


def load_dataset(path: str, adapter: Adapter) -> Dataset:
    pairs, key_source = resolve_facility_keys(adapter(path))
    if not pairs:
        raise SchemaError(f'{path}: no pairs')
    pair_set = PairSet(pairs)
    pair_set.validate()
    return Dataset(pairs=pair_set, facility_key_source=key_source,
                   legacy_confidence_source=legacy_confidence_source(pairs))
