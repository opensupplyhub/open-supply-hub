from django.db import migrations


SWITCH_NAME = 'show_profile_completeness'


def create_switch(apps, schema_editor):
    Switch = apps.get_model('waffle', 'Switch')
    Switch.objects.get_or_create(
        name=SWITCH_NAME,
        defaults={'active': False},
    )


def delete_switch(apps, schema_editor):
    Switch = apps.get_model('waffle', 'Switch')
    Switch.objects.filter(name=SWITCH_NAME).delete()


class Migration(migrations.Migration):
    """
    Introduces the switch that shows profile completeness on production
    location profiles (OSDEV-3495): the endpoint and the indicator on the
    page. Created inactive everywhere; staff enable it in the Django admin
    (Waffle > Switches) when an environment is ready.
    """

    dependencies = [
        ('api', '0294_facility_profile_completeness'),
    ]

    operations = [
        migrations.RunPython(create_switch, delete_switch),
    ]
