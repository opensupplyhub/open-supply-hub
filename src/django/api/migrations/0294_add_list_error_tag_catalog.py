from django.db import migrations, models


# The catalog as the list-cleaning pipeline emits it today: eight `must_fix`
# codes and twelve `internal_note` codes. `is_critical` starts as a copy of
# that severity split, which is the honest starting point rather than a guess
# - widening the critical list so it covers every error a moderator removes a
# row for today is its own ticket, and because the catalog is data that
# widening is an UPDATE, not a deploy.
#
# Non-critical entries are seeded with no `feedback_text` on purpose: they
# never reach a contributor, and the email sender skips an entry with none
# rather than emitting an empty paragraph.
CRITICAL_TAGS = (
    (
        'empty_row',
        'Row is empty',
        'Every template column on the row is blank or filler text.',
        'This row was empty, so there was nothing to publish. Please remove '
        'it or fill in the facility name, address and country.',
    ),
    (
        'missing_name',
        'Facility name is missing',
        'The name column is blank or holds only filler text.',
        'This row has no facility name. A name is required for every '
        'production location.',
    ),
    (
        'missing_address',
        'Address is missing',
        'The address column is blank or holds only filler text.',
        'This row has no address. An address is required so the production '
        'location can be found and matched.',
    ),
    (
        'missing_country',
        'Country is missing',
        'The country column is blank or holds only filler text.',
        'This row has no country. Please add the country for this production '
        'location.',
    ),
    (
        'unknown_country',
        'Country is not recognised',
        'The country value is not an ISO 3166-1 country and matched no known '
        'alias.',
        'The country on this row could not be recognised. Please use the '
        'country name or its two-letter ISO code.',
    ),
    (
        'address_po_box',
        'Address is a PO box',
        'The address is a post office box rather than a physical location.',
        'This address is a PO box. OS Hub publishes physical production '
        'locations, so please provide the street address of the site itself.',
    ),
    (
        'pii',
        'Contains personal information',
        'The row contains a personal phone number, an email address or a '
        "person's name.",
        'This row contains personal information such as a phone number, '
        'email address or personal name. Please remove it and submit only '
        'facility-level details.',
    ),
    (
        'too_long',
        'Value is too long',
        'A field exceeds the maximum length OS Hub stores.',
        'A value on this row is longer than OS Hub can store. Please shorten '
        'it.',
    ),
)

NON_CRITICAL_TAGS = (
    ('address_too_few', 'Address may be incomplete'),
    ('address_too_many', 'Address may hold more than one location'),
    ('multiple_addresses', 'Several addresses in one cell'),
    ('country_address_mismatch', 'Country and address disagree'),
    ('name_incomplete', 'Facility name may be incomplete'),
    ('name_too_many', 'Name may hold more than one facility'),
    ('multiple_names', 'Several names in one cell'),
    ('repeated_names', 'Same name on several rows'),
    ('non_roman_characters', 'Name or address is not in Roman script'),
    ('sector_unrecognized', 'Sector is not a recognised value'),
    ('column_swap', 'Columns may be swapped'),
    ('spelling_uncertain', 'Possible spelling problem'),
)


def seed_catalog(apps, schema_editor):
    ListErrorTag = apps.get_model('api', 'ListErrorTag')
    rows = [
        ListErrorTag(
            code=code,
            label=label,
            description=description,
            severity='MUST_FIX',
            is_critical=True,
            feedback_text=feedback_text,
            is_active=True,
        )
        for code, label, description, feedback_text in CRITICAL_TAGS
    ] + [
        ListErrorTag(
            code=code,
            label=label,
            description='',
            severity='INTERNAL_NOTE',
            is_critical=False,
            feedback_text='',
            is_active=True,
        )
        for code, label in NON_CRITICAL_TAGS
    ]
    # ignore_conflicts so re-running where an operator has already added some
    # of these by hand is not a hard failure.
    ListErrorTag.objects.bulk_create(rows, ignore_conflicts=True)


def unseed_catalog(apps, schema_editor):
    '''
    Delete the seeded codes, leaving any an operator added by hand.

    No guard against entries still applied to a row is needed, or possible.
    The table that applies tags to rows is created in 0242, which depends on
    this migration, so Django unapplies it first: by the time this runs there
    is no such table, and filtering on its reverse accessor would raise
    FieldError against this migration's historical model state.
    '''
    ListErrorTag = apps.get_model('api', 'ListErrorTag')
    seeded = [code for code, _, _, _ in CRITICAL_TAGS]
    seeded += [code for code, _ in NON_CRITICAL_TAGS]
    ListErrorTag.objects.filter(code__in=seeded).delete()


class Migration(migrations.Migration):
    """
    List automation v1, guided moderation (Jira key TBD). The catalog of
    error tags the automated checks and moderators put on list rows, seeded
    with the codes the list-cleaning pipeline emits today.

    Purely additive and dark - nothing reads or writes the table yet.
    Applying tags to rows ships in 0242.
    """

    dependencies = [
        ('api', '0293_api_facility_autoanalyze_scale_factor'),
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
            name="ListErrorTag",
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
                    "code",
                    models.CharField(
                        help_text=(
                            "Machine name of the error type, matching the "
                            "code the automated checks emit. The ingest key: "
                            "do not rename."
                        ),
                        max_length=100,
                        unique=True,
                    ),
                ),
                (
                    "label",
                    models.CharField(
                        help_text="Short name shown to moderators.",
                        max_length=200,
                    ),
                ),
                (
                    "description",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text=(
                            "Internal explanation. Never shown to "
                            "contributors."
                        ),
                    ),
                ),
                (
                    "severity",
                    models.CharField(
                        choices=[
                            ("MUST_FIX", "Must fix"),
                            ("INTERNAL_NOTE", "Internal note"),
                        ],
                        default="INTERNAL_NOTE",
                        help_text=(
                            "The severity the automated checks assign to this "
                            "code. Recorded for cross-checking; `is_critical` "
                            "decides whether a row is held back."
                        ),
                        max_length=20,
                    ),
                ),
                (
                    "is_critical",
                    models.BooleanField(
                        default=False,
                        help_text=(
                            "True if a row carrying this tag must not go on "
                            "OS Hub until it is fixed."
                        ),
                    ),
                ),
                (
                    "feedback_text",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text=(
                            "Wording for this error in the contributor "
                            "feedback email. Blank for a tag that should "
                            "never reach a contributor; the email sender "
                            "skips those."
                        ),
                    ),
                ),
                (
                    "is_active",
                    models.BooleanField(
                        default=True,
                        help_text=(
                            "False retires the tag: no longer offered or "
                            "ingested, while tags already applied keep "
                            "resolving."
                        ),
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ("code",),
            },
        ),
        migrations.AddIndex(
            model_name="listerrortag",
            index=models.Index(
                fields=["is_critical", "is_active"],
                name="api_let_critical_active_idx",
            ),
        ),
        migrations.RunPython(seed_catalog, unseed_catalog),
    ]
