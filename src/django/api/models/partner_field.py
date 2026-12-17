import uuid

from django.db import models, transaction
from django.core.cache import cache
from django_ckeditor_5.fields import CKEditor5Field

from api.constants import PARTNER_FIELD_LIST_KEY
from api.fields import JSONTextField
from api.models.partner_field_manager import PartnerFieldManager


class PartnerField(models.Model):
    """
    Partner Field that will be protected for contribution.
    """

    INT = "int"
    FLOAT = "float"
    STRING = "string"
    OBJECT = "object"

    TYPE_CHOICES = (
        (INT, INT),
        (FLOAT, FLOAT),
        (STRING, STRING),
        (OBJECT, OBJECT),
    )

    class Meta:
        verbose_name_plural = "Partner fields"

    uuid = models.UUIDField(
        default=uuid.uuid4,
        primary_key=True,
        editable=False,
        help_text="Unique identifier for the partner field.",
    )
    name = models.CharField(
        max_length=200,
        unique=True,
        null=False,
        help_text=("The partner field name."),
    )
    type = models.CharField(
        max_length=200,
        null=False,
        blank=False,
        choices=TYPE_CHOICES,
        help_text=("The partner field type."),
    )
    unit = models.CharField(
        max_length=200,
        blank=True,
        help_text=("The partner field unit."),
    )
    label = models.CharField(
        max_length=200,
        blank=True,
        help_text=("The partner field label."),
    )
    base_url = models.URLField(
        max_length=2000,
        blank=True,
    )
    display_text = models.CharField(
        max_length=500,
        blank=True,
    )
    source_by = CKEditor5Field(
        blank=True,
        null=True,
        help_text=(
            "Rich text field describing the source of this partner field."
        ),
    )
    json_schema = JSONTextField(
        blank=True,
        null=True,
        help_text=(
            "JSON Schema for validating object type partner fields. "
            'Used when type is "object".'
        ),
    )
    active = models.BooleanField(
        default=True,
        help_text=(
            "Indicates if this partner field is active. "
            "Inactive fields are not available for contributions and "
            "will not appear in listings."
        ),
    )
    system_field = models.BooleanField(
        default=False,
        help_text=(
            "Indicates if this is a system field. "
            "System fields cannot be deleted and have restricted editing."
        ),
    )
    available_in_api = models.BooleanField(
        default=True,
        verbose_name="Available in API",
        help_text=(
            "Indicates if this partner field is available in the API."
        ),
    )
    available_in_data_downloads = models.BooleanField(
        default=True,
        help_text=(
            "Indicates if this partner field is available in data downloads."
        ),
    )
    beta = models.BooleanField(
        default=False,
        help_text=(
            'Shows a "Beta" tag beside this field\'s title on the '
            'production location page, for datasets that are still '
            'provisional. The tag is not part of the label, so analytics '
            'event names and the contributions drawer title are unchanged.'
        ),
    )
    polygon = models.ForeignKey(
        'Polygon',
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name='partner_fields',
        help_text=(
            'For polygon-driven system fields: the boundary whose '
            'covered locations receive this field. Deleting a polygon '
            'that a field points at is blocked by the database.'
        ),
    )
    group = models.ForeignKey(
        'PartnerFieldGroup',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='partner_fields',
        help_text="The group this partner field belongs to.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = PartnerFieldManager()

    def __str__(self):
        return self.name

    def object_schema_properties(self):
        """
        Return the top-level `properties` map of this field's JSON
        schema, or an empty dict.

        A consumer that fills an object field one value per schema key
        (the zone set provider; the location page renders by the same
        keys) can only do so when the schema is a dict with a
        non-empty `properties` dict. Any other schema, and any
        int/float/string field, gets `{}`.
        """
        if self.type != self.OBJECT or not isinstance(self.json_schema, dict):
            return {}
        properties = self.json_schema.get('properties')
        if not isinstance(properties, dict) or not properties:
            return {}
        return properties

    def save(self, *args, **kwargs):
        """Save partner field and invalidate the cached field list.

        The cache holds whole rows, so every saved change must drop it,
        not only an activation flip: a `beta`, `label` or `display_text`
        edit would otherwise keep serving the old value until the
        entry's TTL expired (OSDEV-3778).
        """
        self.clean()
        result = super().save(*args, **kwargs)
        self.__invalidate_cache()
        return result

    def delete(self, *args, **kwargs):
        """Delete partner field and invalidate cache."""
        result = super().delete(*args, **kwargs)
        self.__invalidate_cache()
        return result

    def clean(self):
        if self.source_by:
            cleaned = self.source_by.strip()
            # Set to empty string if content is just CKEditor placeholder.
            self.source_by = '' if cleaned == '<p>&nbsp;</p>' else cleaned

    def __invalidate_cache(self):
        """Invalidate the cached partner field list, now and on commit."""
        invalidate_partner_field_cache()


def invalidate_partner_field_cache():
    """Invalidate the cached partner field list, now and on commit.

    The immediate delete makes the change visible to reads on this
    connection at once (and to tests, which run inside a transaction
    whose on-commit hooks never fire). The on-commit delete covers a
    reader on another connection that repopulated the cache from the
    old rows between the first delete and the commit, so a stale list
    is not pinned until the TTL expires. Outside a transaction the
    second delete runs immediately; on rollback it is discarded.

    Exposed at module level because callers that change what a partner
    field serves without flipping `active` (a Spotlight schema rewrite,
    a visibility toggle) must invalidate it too; `PartnerField.save`
    alone does not.
    """
    cache.delete(PARTNER_FIELD_LIST_KEY)
    transaction.on_commit(lambda: cache.delete(PARTNER_FIELD_LIST_KEY))
