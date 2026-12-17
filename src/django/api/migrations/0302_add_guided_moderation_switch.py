'''
Add the switch that turns guided moderation on.

Everything this work adds is new - a new page, new endpoints, a new
report - and nothing it adds replaces a path that exists today. But new is
not the same as invisible: without a switch the page, the "Guided" link in
the dashboard's list table and the report in the dashboard nav all appear
for every moderator the moment the code deploys, and the ingest endpoint
starts accepting hand-offs.

So it ships off. Off, a moderator sees and reaches exactly what they do
today, and the automated checks have nowhere to hand a list to.

`enable_list_auto_approval` (0299) sits on top of this one and does nothing
without it: v2 holds rows back, and the pages for working through held rows
are the ones this switch serves.
'''

from django.db import migrations

SWITCH = 'enable_guided_moderation'


def create_switch(apps, schema_editor):
    switch = apps.get_model('waffle', 'Switch')
    switch.objects.get_or_create(name=SWITCH, defaults={'active': False})


def delete_switch(apps, schema_editor):
    switch = apps.get_model('waffle', 'Switch')
    switch.objects.filter(name=SWITCH).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0301_add_review_request_disputed_codes'),
        ('waffle', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(create_switch, delete_switch),
    ]
