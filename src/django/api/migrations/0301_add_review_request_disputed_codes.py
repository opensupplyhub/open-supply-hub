from django.db import migrations
from django.db.models import JSONField


class Migration(migrations.Migration):
    """
    List automation v2, observability (Jira key TBD). Record on a review
    request which critical codes the row carried when the contributor
    asked.

    Additive, defaulting to an empty list. Without it a successful
    challenge is uncountable: a request is answered by releasing the row,
    a row is released once its last critical tag is gone, so reading the
    row's tags afterwards to find out what was disputed finds nothing.

    No backfill. Requests raised before this shipped have no record of
    what they were about, and inventing one from the tags standing now
    would be a guess presented as history - an empty list says "not
    recorded", which is true.
    """

    dependencies = [
        ('api', '0300_add_list_row_review_request'),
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
            model_name="listrowreviewrequest",
            name="disputed_codes",
            field=JSONField(
                blank=True,
                default=list,
                help_text=(
                    "The critical error codes on the row when the "
                    "contributor asked, as they stood at that moment."
                ),
            ),
        ),
    ]
