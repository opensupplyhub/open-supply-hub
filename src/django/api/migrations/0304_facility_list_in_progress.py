from django.db import migrations, models


def _mark_in_progress(apps, schema_editor):
    '''
    Move every approved list that still has rows waiting to IN_PROGRESS.

    These are the lists the new state was added for: automatic approval
    published what it could and held the rest, and until now the result read
    as a finished list in the moderator's queue. Their rows are untouched -
    only the label on the list changes.
    '''
    FacilityList = apps.get_model('api', 'FacilityList')
    FacilityList.objects.filter(
        status='APPROVED',
        source__is_active=True,
        source__facilitylistitem__status='ITEM_PENDING',
    ).distinct().update(status='IN_PROGRESS')


def _back_to_approved(apps, schema_editor):
    FacilityList = apps.get_model('api', 'FacilityList')
    FacilityList.objects.filter(status='IN_PROGRESS').update(status='APPROVED')


class Migration(migrations.Migration):
    """
    List automation, the IN_PROGRESS list status (Jira key TBD).

    APPROVED was answering two questions at once - "was this list allowed
    through?" and "is there anything left to do with it?" - and automatic
    approval made the two come apart: a list can be approved with some of its
    rows published and the rest held for the contributor, or with every row
    held and nothing published at all. Both read in the queue as finished.

    IN_PROGRESS is the decided-but-unfinished state. `AlterField` is a
    metadata-only change on the choices, so no table is rewritten; the data
    migration relabels the lists that are already in that state.

    Written by hand rather than by `makemigrations`, which sweeps up the
    unrelated model drift this repository carries and would ship it here.
    """

    dependencies = [
        ('api', '0303_add_list_row_recheck'),
    ]

    operations = [
        migrations.AlterField(
            model_name='facilitylist',
            name='status',
            field=models.CharField(
                choices=[
                    ('PENDING', 'PENDING'),
                    ('IN_PROGRESS', 'IN_PROGRESS'),
                    ('APPROVED', 'APPROVED'),
                    ('REJECTED', 'REJECTED'),
                ],
                default='PENDING',
                help_text='The current workflow progress of the list.',
                max_length=200,
            ),
        ),
        migrations.RunPython(
            _mark_in_progress,
            _back_to_approved,
            elidable=False,
        ),
    ]
