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
        ('api', '0247_add_list_row_review_request'),
    ]

    operations = [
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
