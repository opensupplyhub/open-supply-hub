from django.db import migrations

CODE = 'possible_duplicate'


def add_tag(apps, schema_editor):
    ListErrorTag = apps.get_model('api', 'ListErrorTag')
    ListErrorTag.objects.get_or_create(
        code=CODE,
        defaults={
            'label': 'Possible duplicate of another row',
            'description': (
                'Another row of the same list has the same name and '
                'address once company words such as Ltd are set aside.'
            ),
            'severity': 'INTERNAL_NOTE',
            'is_critical': False,
            # A note, not an error, so it carries no wording for the
            # contributor: a moderator chooses which row to keep.
            'feedback_text': '',
            'is_active': True,
        },
    )


def remove_tag(apps, schema_editor):
    ListErrorTag = apps.get_model('api', 'ListErrorTag')
    ListErrorTag.objects.filter(code=CODE).delete()


class Migration(migrations.Migration):
    """
    List automation: a catalog entry for rows of one list that look like
    the same production location, so they can be held for a moderator to
    choose which one to keep.
    """

    dependencies = [
        ('api', '0303_add_list_row_recheck'),
    ]

    operations = [
        migrations.RunPython(add_tag, remove_tag),
    ]
