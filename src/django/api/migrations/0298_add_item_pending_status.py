'''
Add ITEM_PENDING to the statuses a list row can be in.

A pending row is one the automated checks flagged on a list approved
without a moderator: not on OS Hub, and not removed either, because it is
waiting for its contributor to fix it.

`choices` is not enforced by the database, so this changes no data and no
constraint - but leaving the field out of step with the model would make
every later `makemigrations` sweep it up alongside unrelated work.
'''

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('api', '0297_add_list_feedback_email'),
    ]

    operations = [
        # Every schema change in this file runs under the same 5 s
        # `lock_timeout` the repository requires, so a migration that cannot
        # take its lock quickly fails instead of queueing behind a long read
        # and blocking every writer behind it in turn.
        migrations.RunSQL(
            sql="SET LOCAL lock_timeout = '5s';",
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.AlterField(
            model_name='facilitylistitem',
            name='status',
            field=models.CharField(
                choices=[
                    ('UPLOADED', 'UPLOADED'),
                    ('PARSED', 'PARSED'),
                    ('DUPLICATE', 'DUPLICATE'),
                    ('GEOCODED', 'GEOCODED'),
                    ('GEOCODED_NO_RESULTS', 'GEOCODED_NO_RESULTS'),
                    ('MATCHED', 'MATCHED'),
                    ('POTENTIAL_MATCH', 'POTENTIAL_MATCH'),
                    ('CONFIRMED_MATCH', 'CONFIRMED_MATCH'),
                    ('ERROR', 'ERROR'),
                    ('ERROR_PARSING', 'ERROR_PARSING'),
                    ('ERROR_GEOCODING', 'ERROR_GEOCODING'),
                    ('ERROR_MATCHING', 'ERROR_MATCHING'),
                    ('DELETED', 'DELETED'),
                    ('ITEM_REMOVED', 'ITEM_REMOVED'),
                    ('ITEM_PENDING', 'ITEM_PENDING'),
                ],
                default='UPLOADED',
                help_text='The current workflow progress of the line item.',
                max_length=200
            ),
        ),
    ]
