'''
Add the switch that turns list auto-approval on.

v2 approves a list without a moderator: the rows with no critical error
load straight away and the flagged rows wait for their contributor. That is
a large change in who decides what goes on OS Hub, so it ships off and is
turned on deliberately, per environment.

Off, nothing about v1 changes: a moderator still decides every list.
'''

from django.db import migrations

SWITCH = 'enable_list_auto_approval'


def create_switch(apps, schema_editor):
    switch = apps.get_model('waffle', 'Switch')
    switch.objects.get_or_create(name=SWITCH, defaults={'active': False})


def delete_switch(apps, schema_editor):
    switch = apps.get_model('waffle', 'Switch')
    switch.objects.filter(name=SWITCH).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0245_add_item_pending_status'),
        ('waffle', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(create_switch, delete_switch),
    ]
