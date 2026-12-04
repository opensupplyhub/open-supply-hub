"""
Synthetic data for the facility dedupe evaluation tests. No real data.

Every name and address contains FIXTURE_MARKER so tests can assert that no
pair text ever reaches a report.
"""
import csv
import random
from dataclasses import replace

from facility_dedupe_evaluation.harness.dataset import Dataset
from facility_dedupe_evaluation.harness.schema import (
    Pair,
    PairSet,
)

FIXTURE_MARKER = 'Zqx'
COUNTRIES = ['MX', 'US', 'BD', 'CN', 'TR', 'IN', 'PK', 'BR', 'VN', 'ID',
             'GB', 'IT', 'FR']
_WORDS = ['textile', 'garments', 'apparel', 'knit', 'denim', 'leather',
          'mills', 'fabrics', 'sewing', 'export', 'fashion', 'dyeing']
_STREETS = ['main', 'river', 'station', 'harbor', 'market', 'temple',
            'canal', 'garden', 'factory', 'mill']


def _name(rng):
    return f'{FIXTURE_MARKER} ' + ' '.join(rng.sample(_WORDS, 2)) + \
        f' {rng.randint(1, 999)} ltd'


def _address(rng):
    return f'{rng.randint(1, 900)} {rng.choice(_STREETS)} road ' \
           f'{FIXTURE_MARKER} zone {rng.randint(1, 60)}'


def _typo(text, rng):
    chars = list(text)
    i = rng.randrange(len(chars))
    chars[i] = chars[i].upper() if chars[i].islower() else chars[i].lower()
    return ''.join(chars) + rng.choice(['', ' co', ' limited'])


def make_pairs(n_facilities=120, seed=0, merges=6, pairs_per_facility=(1, 5)):
    """Facilities with several pairs each, mixed labels, many countries and
    a few merge rows. CONFIRMED pairs look alike; REJECTED ones don't."""
    rng = random.Random(seed)
    facilities = []
    for f in range(n_facilities):
        # Skewed so a few countries dominate, like the real data.
        country = COUNTRIES[min(int(rng.expovariate(0.35)),
                                len(COUNTRIES) - 1)]
        facilities.append((f'FAC{f:04d}', _name(rng), _address(rng), country))

    pairs = []
    for fid, name, address, country in facilities:
        for _ in range(rng.randint(*pairs_per_facility)):
            confirmed = rng.random() < 0.5
            if confirmed:
                item_name, item_address = _typo(name, rng), \
                    _typo(address, rng)
                confidence = round(rng.uniform(0.55, 1.0), 2)
            else:
                item_name, item_address = _name(rng), _address(rng)
                confidence = round(rng.uniform(0.3, 0.9), 2)
            pairs.append(Pair(
                pair_id=f'P{len(pairs):05d}', label=int(confirmed),
                legacy_confidence=confidence, is_merge=False,
                facility_id=fid, item_name=item_name,
                item_address=item_address, item_country=country,
                fac_name=name, fac_address=address, fac_country=country,
                item_lat=10.0, item_lng=20.0, fac_lat=10.0, fac_lng=20.0))

    for m in range(merges):
        (a, name, address, country), (b, *_) = rng.sample(facilities, 2)
        pairs.append(Pair(
            pair_id=f'P{len(pairs):05d}', label=1, legacy_confidence=None,
            is_merge=True, facility_id=a, merged_facility_id=b,
            item_name=_typo(name, rng), item_address=_typo(address, rng),
            item_country=country, fac_name=name, fac_address=address,
            fac_country=country))
    return PairSet(pairs)


def make_dataset(legacy_confidence=True, **kwargs):
    """legacy_confidence=False drops every legacy confidence, like a source
    that never had one."""
    pairs = make_pairs(**kwargs)
    if not legacy_confidence:
        pairs = PairSet([replace(p, legacy_confidence=None) for p in pairs])
    return Dataset(pairs=pairs, facility_key_source='provided',
                   legacy_confidence_source=(
                       'provided' if legacy_confidence else 'absent'))


PAIRS_GEO_HEADER = [
    'match_id', 'status', 'confidence', 'item_clean_name', 'item_name',
    'item_clean_address', 'item_address', 'item_country', 'item_lat',
    'item_lng', 'fac_name', 'fac_address', 'fac_country', 'fac_lat',
    'fac_lng']


def write_pairs_geo_csv(path, pairs):
    """Write non-merge synthetic pairs in the pairs_geo export format."""
    with open(path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(PAIRS_GEO_HEADER)
        for p in pairs:
            if p.is_merge:
                continue
            writer.writerow([
                p.pair_id, 'CONFIRMED' if p.label else 'REJECTED',
                '' if p.legacy_confidence is None
                else f'{p.legacy_confidence:.2f}', p.item_name.lower(),
                p.item_name, p.item_address.lower(), p.item_address,
                p.item_country, p.item_lat, p.item_lng, p.fac_name,
                p.fac_address, p.fac_country, p.fac_lat, p.fac_lng])
