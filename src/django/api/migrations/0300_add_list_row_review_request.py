import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """
    List automation v2, speak to human (Jira key TBD). A contributor's
    request that a person look at a row the automated checks are holding.

    Purely additive. The partial unique constraint is what keeps one row
    out of the moderator's queue twice; it covers only open requests
    (`outcome = ''`), so a row asked about again after an answer is a new
    request rather than a refused one.
    """

    dependencies = [
        ('api', '0299_add_auto_approve_lists_switch'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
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
        migrations.CreateModel(
            name="ListRowReviewRequest",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "message",
                    models.TextField(
                        help_text=(
                            "What the contributor says about the row. "
                            "Required: a request with no explanation gives "
                            "the moderator nothing the error tag did not "
                            "already tell them."
                        )
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "outcome",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("RELEASED", "Moderator cleared the row"),
                            ("KEPT", "Moderator left the row waiting"),
                            ("FIXED", "Contributor fixed the row first"),
                            (
                                "WITHDRAWN",
                                "Row was removed before anyone answered",
                            ),
                        ],
                        default="",
                        help_text=(
                            "How the request was answered, or empty while "
                            "it is still open."
                        ),
                        max_length=20,
                    ),
                ),
                (
                    "response",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text=(
                            "What the moderator said back. Empty for a "
                            "request the contributor closed themselves by "
                            "fixing the row."
                        ),
                    ),
                ),
                (
                    "resolved_at",
                    models.DateTimeField(blank=True, null=True),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        help_text="The contributor who asked.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="list_row_review_requests",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "facility_list_item",
                    models.ForeignKey(
                        help_text=(
                            "The held row the contributor is asking about."
                        ),
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="review_requests",
                        to="api.facilitylistitem",
                    ),
                ),
                (
                    "resolved_by",
                    models.ForeignKey(
                        blank=True,
                        help_text=(
                            "The moderator who answered, if a person did."
                        ),
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="list_row_review_responses",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ("created_at", "id"),
            },
        ),
        migrations.AddIndex(
            model_name="listrowreviewrequest",
            index=models.Index(
                fields=["facility_list_item"], name="api_lrrr_item_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="listrowreviewrequest",
            index=models.Index(
                fields=["outcome", "created_at"], name="api_lrrr_open_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="listrowreviewrequest",
            constraint=models.UniqueConstraint(
                condition=models.Q(outcome=""),
                fields=("facility_list_item",),
                name="api_lrrr_one_open_per_item",
            ),
        ),
    ]
