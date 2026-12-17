import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """
    List automation v1, guided moderation (Jira key TBD). The tags applied to
    a given list row, and the append-only log of every moderator override.

    Purely additive and dark - nothing writes to these tables yet. Ingesting
    the automated checks' output into them ships separately.
    """

    dependencies = [
        ('api', '0294_add_list_error_tag_catalog'),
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
            name="FacilityListItemErrorTag",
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
                    "field",
                    models.CharField(
                        blank=True,
                        default="",
                        help_text=(
                            "The template column the error is about, or empty "
                            "for a row-level error."
                        ),
                        max_length=100,
                    ),
                ),
                (
                    "note",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text=(
                            "Free text explaining this particular occurrence."
                        ),
                    ),
                ),
                (
                    "source",
                    models.CharField(
                        choices=[
                            ("AUTOMATED", "Automated checks"),
                            ("MODERATOR", "Moderator"),
                        ],
                        default="AUTOMATED",
                        help_text=(
                            "Whether the automated checks or a moderator "
                            "applied it."
                        ),
                        max_length=20,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.CreateModel(
            name="ListModerationOverride",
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
                    "error_tag_code",
                    models.CharField(
                        help_text=(
                            "The error code as it stood when the override was "
                            "made."
                        ),
                        max_length=100,
                    ),
                ),
                (
                    "was_critical",
                    models.BooleanField(
                        help_text=(
                            "Whether the tag counted as a critical error at "
                            "the time. An override of a then-critical tag is "
                            "not comparable to one of a then-suggestion."
                        )
                    ),
                ),
                (
                    "action",
                    models.CharField(
                        choices=[
                            ("ADDED", "Tag added by moderator"),
                            ("DELETED", "Tag deleted by moderator"),
                        ],
                        help_text=(
                            "ADDED: the moderator held back a row the checks "
                            "cleared. DELETED: they cleared a row the checks "
                            "flagged."
                        ),
                        max_length=20,
                    ),
                ),
                (
                    "field",
                    models.CharField(
                        blank=True,
                        default="",
                        help_text=(
                            "The template column the tag was about, or empty "
                            "for a row-level tag."
                        ),
                        max_length=100,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "ordering": ("created_at", "id"),
            },
        ),
        migrations.AddField(
            model_name="facilitylistitemerrortag",
            name="created_by",
            field=models.ForeignKey(
                blank=True,
                help_text=(
                    "The moderator who added the tag. NULL when the automated "
                    "checks did."
                ),
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="created_list_error_tags",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="facilitylistitemerrortag",
            name="facility_list_item",
            field=models.ForeignKey(
                help_text="The list row this tag is applied to.",
                on_delete=django.db.models.deletion.CASCADE,
                related_name="error_tags",
                to="api.facilitylistitem",
            ),
        ),
        migrations.AddField(
            model_name="facilitylistitemerrortag",
            name="error_tag",
            field=models.ForeignKey(
                help_text="The catalog entry describing this error.",
                on_delete=django.db.models.deletion.PROTECT,
                related_name="applied_tags",
                to="api.listerrortag",
            ),
        ),
        migrations.AddField(
            model_name="listmoderationoverride",
            name="error_tag",
            field=models.ForeignKey(
                blank=True,
                help_text="The catalog entry the moderator added or deleted.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="overrides",
                to="api.listerrortag",
            ),
        ),
        migrations.AddField(
            model_name="listmoderationoverride",
            name="facility_list_item",
            field=models.ForeignKey(
                help_text="The list row whose tags the moderator changed.",
                on_delete=django.db.models.deletion.CASCADE,
                related_name="moderation_overrides",
                to="api.facilitylistitem",
            ),
        ),
        migrations.AddField(
            model_name="listmoderationoverride",
            name="moderator",
            field=models.ForeignKey(
                blank=True,
                help_text="The moderator who made the override.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="list_moderation_overrides",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddIndex(
            model_name="facilitylistitemerrortag",
            index=models.Index(
                fields=["facility_list_item", "error_tag"],
                name="api_flieg_item_tag_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="facilitylistitemerrortag",
            constraint=models.UniqueConstraint(
                fields=("facility_list_item", "error_tag", "field"),
                name="api_flieg_unique_tag_per_item_field",
            ),
        ),
        migrations.AddIndex(
            model_name="listmoderationoverride",
            index=models.Index(
                fields=["facility_list_item"],
                name="api_lmo_item_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="listmoderationoverride",
            index=models.Index(
                fields=["error_tag_code", "action"],
                name="api_lmo_code_action_idx",
            ),
        ),
    ]
