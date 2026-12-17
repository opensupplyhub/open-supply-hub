import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """
    List automation v1, guided moderation (Jira key TBD). The record of the
    feedback email a moderator sent about a submitted list.

    Purely additive and dark - nothing writes to this table yet. Generating
    the draft, and sending it on Approve or Reject, ship separately.
    """

    dependencies = [
        ('api', '0296_add_automated_check_incomplete'),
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
            name="ListFeedbackEmail",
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
                    "decision",
                    models.CharField(
                        choices=[
                            ("APPROVED", "Approved"),
                            ("REJECTED", "Rejected"),
                        ],
                        help_text=(
                            "Whether the list was approved or rejected."
                        ),
                        max_length=8,
                    ),
                ),
                (
                    "subject",
                    models.TextField(help_text="Subject line as sent."),
                ),
                (
                    "body",
                    models.TextField(
                        help_text=(
                            "Body as sent, after any edit the moderator "
                            "made."
                        )
                    ),
                ),
                (
                    "generated_subject",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text=(
                            "Subject the sender generated, before any edit."
                        ),
                    ),
                ),
                (
                    "generated_body",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text=(
                            "Body the sender generated, before any edit."
                        ),
                    ),
                ),
                (
                    "rows_not_approved",
                    models.PositiveIntegerField(
                        default=0,
                        help_text=(
                            "How many rows the email asked the contributor "
                            "to fix."
                        ),
                    ),
                ),
                (
                    "recipient",
                    models.EmailField(
                        blank=True,
                        default="",
                        help_text=(
                            "Address the email was sent to, as it was at the "
                            "time."
                        ),
                        max_length=254,
                    ),
                ),
                (
                    "sent_at",
                    models.DateTimeField(
                        blank=True,
                        help_text=(
                            "When the email was handed to the mail backend. "
                            "Null means it was recorded but not sent."
                        ),
                        null=True,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "facility_list",
                    models.ForeignKey(
                        help_text="The submitted list this email is about.",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="feedback_emails",
                        to="api.facilitylist",
                    ),
                ),
                (
                    "sent_by",
                    models.ForeignKey(
                        blank=True,
                        help_text="The moderator who confirmed it.",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ("created_at", "id"),
            },
        ),
        migrations.AddIndex(
            model_name="listfeedbackemail",
            index=models.Index(
                fields=["facility_list", "created_at"],
                name="api_lfe_list_created_idx",
            ),
        ),
    ]
