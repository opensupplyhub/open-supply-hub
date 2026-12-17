import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """
    Creates the table holding each run's profile completeness score per
    production location. No existing table is touched.
    """

    dependencies = [
        ('api', '0293_api_facility_autoanalyze_scale_factor'),
    ]

    operations = [
        migrations.CreateModel(
            name='FacilityProfileCompleteness',
            fields=[
                ('id', models.AutoField(
                    auto_created=True,
                    primary_key=True,
                    serialize=False,
                    verbose_name='ID',
                )),
                ('run_date', models.DateField(
                    help_text='The date the score was computed.',
                )),
                ('score', models.FloatField(
                    help_text='Profile completeness score from 0 to 1.',
                )),
                ('components', models.JSONField(
                    blank=True,
                    default=dict,
                    help_text=(
                        'The scorer components the score averages, each 0 '
                        'to 1.'
                    ),
                )),
                ('scorer_version', models.CharField(
                    blank=True,
                    max_length=50,
                )),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('facility', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='profile_completeness_runs',
                    to='api.facility',
                )),
            ],
            options={
                'verbose_name': 'profile completeness run',
                'verbose_name_plural': 'profile completeness runs',
                'ordering': ('-run_date',),
                'unique_together': {('facility', 'run_date')},
            },
        ),
    ]
