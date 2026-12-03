from django.db import connection
from django.db.migrations import Migration, RunPython

from api.migrations._migration_helper import MigrationHelper

helper = MigrationHelper(connection)

# Serves the Spotlight Data Partners filter. apply_partner_fields_or_filter
# matches a partner's facilities with a correlated EXISTS on
# (contributor_id, field_name, facility_id), and api_extendedfield had no
# index covering that combination: contributor_id and facility_id are indexed
# singly and field_name not at all. Every partner_contributor search that a
# single-column contributor_id scan did not serve therefore read the whole
# of api_extendedfield.
#
# The cost falls on a middle band of partners, which is why only one of
# them was reported as slow. A partner small enough stays on
# api_extendedfield_contributor_id and is fast. In the band above that, the
# planner both seq scans api_extendedfield and flips the join to a hash
# semi join that walks all of api_facilityindex. Measured on prod, CNV
# Internationaal returned 898 facilities in 6.0 s (13.3 s on the first,
# coldest call) while GLEIF returned 51,913 in 1.5 s and HeatWatch 12,847
# in 0.55 s.
#
# facility_id is the third column so the subquery is answered index-only,
# with no heap access at all (Heap Fetches: 0).
#
# Measured on a 2,537,087-row anonymized restore (6,915,756 rows in
# api_extendedfield), counting facilities for one contributor and field,
# cold/warm. The restore holds no CNV data, so these are the plan shapes
# rather than the partners themselves; the three in the band are marked:
#        50 facilities      8 ms /   0.4 ms ->    35 ms /   0.3 ms
#       856 facilities     91 ms /   7.8 ms ->    29 ms /   2.8 ms
#     3,588 facilities *  841 ms /   358 ms ->   377 ms /   183 ms
#     3,949 facilities *3,398 ms /   742 ms ->   368 ms /   197 ms
#    12,879 facilities     63 ms /    29 ms ->    33 ms /    31 ms
#    46,796 facilities *  401 ms /   354 ms ->   208 ms /   190 ms
#   177,763 facilities    785 ms /   835 ms ->   631 ms /   546 ms
# The api_extendedfield side goes from a parallel seq scan reading 196,288
# buffers to a 248-buffer index-only scan. Index size 208 MB.
#
# The restore is smaller than production and warm in page cache, so these
# are the shape of the win rather than the size of it there.
# See OSDEV-3998.
INDEXES = {
    'api_extendedfield_contributor_field_facility': (
        'CREATE INDEX CONCURRENTLY IF NOT EXISTS '
        'api_extendedfield_contributor_field_facility '
        'ON api_extendedfield (contributor_id, field_name, facility_id)'
    ),
}


def create_partner_filter_index(apps, schema_editor):
    helper.create_indexes_concurrently('api_extendedfield', INDEXES)


def drop_partner_filter_index(apps, schema_editor):
    helper.drop_indexes_concurrently(INDEXES)


class Migration(Migration):
    # CREATE INDEX CONCURRENTLY cannot run inside a transaction, and it keeps
    # api_extendedfield writable while the index builds (see 0255).
    atomic = False

    dependencies = [
        ('api', '0290_facility_claim_live_check_no_result_reason'),
    ]

    operations = [
        RunPython(create_partner_filter_index, drop_partner_filter_index),
    ]
