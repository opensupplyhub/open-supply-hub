"""
Synthetic data for the facility dedupe evaluation tests. No real data.

Every name and address contains FIXTURE_MARKER so tests can assert that no
pair text ever reaches a report.
"""
import csv
import random

from facility_dedupe_evaluation.harness.dataset import (
    ITEM_KEY_DERIVED,
    Dataset,
    derived_item_key,
)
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


def make_pairs(n_facilities=120, seed=0, merges=6, pairs_per_facility=(1, 5),
               extra_candidates=0.08):
    """Facilities with several pairs each, mixed labels, many countries and
    a few merge rows. CONFIRMED pairs look alike; REJECTED ones don't.

    About `extra_candidates` of the items are also compared with a second
    facility, mostly a non-match and sometimes a second true match, so some
    items have several candidates. Item keys are derived, as the loader
    would for a source without facility_list_item_id."""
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
            else:
                item_name, item_address = _name(rng), _address(rng)
            pairs.append(Pair(
                pair_id=f'P{len(pairs):05d}', label=int(confirmed),
                is_merge=False,
                facility_id=fid, item_name=item_name,
                item_address=item_address, item_country=country,
                fac_name=name, fac_address=address, fac_country=country,
                item_lat=10.0, item_lng=20.0, fac_lat=10.0, fac_lng=20.0))
            if rng.random() < extra_candidates:
                oid, oname, oaddress, ocountry = rng.choice(facilities)
                if oid != fid:
                    pairs.append(Pair(
                        pair_id=f'P{len(pairs):05d}',
                        label=int(rng.random() < 0.15), is_merge=False,
                        facility_id=oid, item_name=item_name,
                        item_address=item_address, item_country=country,
                        fac_name=oname, fac_address=oaddress,
                        fac_country=ocountry))

    for m in range(merges):
        (a, name, address, country), (b, *_) = rng.sample(facilities, 2)
        pairs.append(Pair(
            pair_id=f'P{len(pairs):05d}', label=1, is_merge=True,
            facility_id=a, merged_facility_id=b,
            item_name=_typo(name, rng), item_address=_typo(address, rng),
            item_country=country, fac_name=name, fac_address=address,
            fac_country=country))
    return PairSet(p.with_item_key(derived_item_key(p)) for p in pairs)


def make_dataset(**kwargs):
    return Dataset(pairs=make_pairs(**kwargs), facility_key_source='provided',
                   item_key_source=ITEM_KEY_DERIVED)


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
                '0.75', p.item_name.lower(),  # confidence: not read
                p.item_name, p.item_address.lower(), p.item_address,
                p.item_country, p.item_lat, p.item_lng, p.fac_name,
                p.fac_address, p.fac_country, p.fac_lat, p.fac_lng])
