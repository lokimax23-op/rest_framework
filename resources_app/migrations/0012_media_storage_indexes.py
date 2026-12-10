import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('resources_app', '0011_course_enrollment_price_ngn_instructorapplication_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='demonvideo',
            name='video_file',
            field=models.FileField(
                blank=True,
                upload_to='videos/',
                validators=[
                    django.core.validators.FileExtensionValidator(
                        ['mp4', 'webm', 'ogv']
                    )
                ],
            ),
        ),
        migrations.AddIndex(
            model_name='demonvideo',
            index=models.Index(
                fields=['category', '-created_at'],
                name='video_category_recent_idx',
            ),
        ),
        migrations.AddIndex(
            model_name='infernaltrack',
            index=models.Index(
                fields=['genre', '-plays_count', '-created_at'],
                name='track_genre_popular_idx',
            ),
        ),
    ]
