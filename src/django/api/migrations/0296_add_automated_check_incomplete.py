from django.db import migrations, models


class Migration(migrations.Migration):
    """
    List automation v1, guided moderation (Jira key TBD). Records that a
    row's automated checks did not fully run, so its verdict is incomplete.

    Deliberately not an error tag: the absence of a verdict is not a fault in
    the contributor's data, and modelling it as an error would put it in the
    contributor feedback email as something to fix.

    Additive, defaults to False, no backfill - rows uploaded before this
    deploy were never judged by a run that could report the condition, so
    False is the only honest value for them.
    """

    dependencies = [
        ('api', '0295_add_list_error_tag_rows'),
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
        migrations.AddField(
            model_name='facilitylistitem',
            name='automated_check_incomplete',
            field=models.BooleanField(
                default=False,
                help_text=(
                    'True if the automated checks did not fully run on this '
                    'row, so its verdict is incomplete.'
                ),
            ),
        ),
    ]
