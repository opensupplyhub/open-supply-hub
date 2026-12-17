import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """
    List automation, re-running the checks on the rows that have no verdict
    (Jira key TBD). One request to run the automated checks again over named
    rows of one list, with the rows it covers snapshotted on it.

    Purely additive. Written by hand rather than by `makemigrations`, which
    sweeps up unrelated model drift this repository carries (deleted
    `FacilityField` models, choice-list churn on half a dozen others) and
    would ship it alongside this table.

    The partial unique constraint is what keeps two runs off the same rows:
    it covers only the open states, so a list whose last recheck is DONE or
    FAILED can be asked again while one still waiting cannot be asked twice.
    """

    dependencies = [
        ('api', '0302_add_guided_moderation_switch'),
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
            name='ListRowRecheck',
            fields=[
                (
                    'id',
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name='ID',
                    ),
                ),
                (
                    'token',
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        help_text=(
                            'What a result quotes to say which request it '
                            'answers.'
                        ),
                        unique=True,
                    ),
                ),
                (
                    'row_indexes',
                    models.JSONField(
                        default=list,
                        help_text=(
                            'The `row_index` of every row this run covers, '
                            'as they stood when it was asked for.'
                        ),
                    ),
                ),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                (
                    'status',
                    models.CharField(
                        choices=[
                            (
                                'PENDING',
                                'Recorded, not yet handed to the checks',
                            ),
                            ('DISPATCHED', 'The checks have it'),
                            ('DONE', 'The result was applied'),
                            ('FAILED', 'Gave up after repeated failures'),
                        ],
                        default='PENDING',
                        max_length=20,
                    ),
                ),
                (
                    'attempts',
                    models.PositiveIntegerField(
                        default=0,
                        help_text=(
                            'How many times handing this to the checks has '
                            'been tried.'
                        ),
                    ),
                ),
                (
                    'last_error',
                    models.TextField(
                        blank=True,
                        default='',
                        help_text=(
                            'Why the last attempt failed, or empty. Kept '
                            'after a later attempt succeeds: it is the only '
                            'record that the run was not clean.'
                        ),
                    ),
                ),
                (
                    'dispatched_at',
                    models.DateTimeField(blank=True, null=True),
                ),
                (
                    'completed_at',
                    models.DateTimeField(blank=True, null=True),
                ),
                (
                    'requested_by',
                    models.ForeignKey(
                        blank=True,
                        help_text='The moderator who asked.',
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name='list_row_rechecks',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    'source',
                    models.ForeignKey(
                        help_text=(
                            'The list whose rows are to be checked again.'
                        ),
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='row_rechecks',
                        to='api.source',
                    ),
                ),
            ],
            options={
                'ordering': ('-created_at', '-id'),
            },
        ),
        migrations.AddIndex(
            model_name='listrowrecheck',
            index=models.Index(
                fields=['status', 'created_at'], name='api_lrrc_queue_idx'
            ),
        ),
        migrations.AddConstraint(
            model_name='listrowrecheck',
            constraint=models.UniqueConstraint(
                condition=models.Q(('status__in', ('PENDING', 'DISPATCHED'))),
                fields=('source',),
                name='api_lrrc_one_open_per_source',
            ),
        ),
    ]
