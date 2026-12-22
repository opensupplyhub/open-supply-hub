from django.db import models

from api.profile_completeness import level_for_score


class FacilityProfileCompleteness(models.Model):
    '''
    One run's profile completeness score for a production location, with
    the components it averages. Computed outside this application and
    loaded with the load_profile_completeness command.

    Rows are kept per run date rather than overwritten, so runs can be
    compared over time.
    '''

    facility = models.ForeignKey(
        'Facility',
        on_delete=models.CASCADE,
        related_name='profile_completeness_runs',
    )
    run_date = models.DateField(
        help_text='The date the score was computed.',
    )
    score = models.FloatField(
        help_text='Profile completeness score from 0 to 1.',
    )
    components = models.JSONField(
        default=dict,
        blank=True,
        help_text='The scorer components the score averages, each 0 to 1.',
    )
    scorer_version = models.CharField(max_length=50, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'profile completeness run'
        verbose_name_plural = 'profile completeness runs'
        unique_together = ('facility', 'run_date')
        ordering = ('-run_date',)

    @property
    def level(self):
        return level_for_score(self.score)

    def __str__(self):
        return f'{self.facility_id} on {self.run_date}'
