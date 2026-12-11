from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.conf import settings
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.urls import reverse

from .profile_storage import ProfilePictureStorage, VideoThumbnailStorage


ASSIGNMENT_ATTACHMENT_MAX_FILE_BYTES = 4 * 1024 * 1024
ASSIGNMENT_ATTACHMENT_MAX_FILES = 5
ASSIGNMENT_ATTACHMENT_MAX_TOTAL_BYTES = 4 * 1024 * 1024
AUDIO_UPLOAD_MAX_FILE_BYTES = 50 * 1024 * 1024
PROFILE_PICTURE_MAX_FILE_BYTES = 5 * 1024 * 1024
VIDEO_THUMBNAIL_MAX_FILE_BYTES = 5 * 1024 * 1024
VIDEO_UPLOAD_MAX_FILE_BYTES = 500 * 1024 * 1024


def _media_download_url(url):
    parts = urlsplit(url)
    hostname = (parts.hostname or '').lower()
    if (
        '/storage/v1/object/public/' not in parts.path
        and not hostname.endswith('.public.blob.vercel-storage.com')
    ):
        return url
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key != 'download'
    ]
    query.append(('download', '1'))
    return urlunsplit(parts._replace(query=urlencode(query)))


class StudentProfile(models.Model):
    class Gender(models.TextChoices):
        MALE = 'male', 'Male'
        FEMALE = 'female', 'Female'
        NON_BINARY = 'non_binary', 'Non-binary'
        PREFER_NOT_TO_SAY = 'prefer_not_to_say', 'Prefer not to say'

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    phone = models.CharField(max_length=15)
    gender = models.CharField(
        max_length=20,
        choices=Gender.choices,
        db_default=Gender.PREFER_NOT_TO_SAY,
    )
    legacy_registration_number = models.CharField(
        max_length=20,
        unique=True,
        blank=True,
        null=True,
        default=None,
        db_column='registration_number',
    )
    profile_picture = models.ImageField(
        upload_to='profiles/',
        default='profiles/default.png',
        blank=True,
        storage=ProfilePictureStorage(),
    )

    def __str__(self):
        return self.user.get_full_name() or self.user.get_username()


class Course(models.Model):
    code = models.CharField(max_length=10, unique=True)
    title = models.CharField(max_length=200)
    description = models.TextField()
    instructor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='courses_taught',
    )
    duration_weeks = models.PositiveIntegerField(default=8)
    enrollment_price_ngn = models.PositiveIntegerField(
        default=5000,
        validators=[MinValueValidator(1)],
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['code']

    def __str__(self):
        return f'{self.code} - {self.title}'


class InstructorApplication(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='instructor_application',
    )
    qualifications = models.TextField()
    experience = models.TextField()
    motivation = models.TextField()
    credential_url = models.URLField(blank=True)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
    )
    review_notes = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_instructor_applications',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['status', '-created_at']

    def __str__(self):
        return f'{self.user.get_username()} - {self.get_status_display()}'


class Enrollment(models.Model):
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        ACTIVE = 'ACTIVE', 'Active'
        COMPLETED = 'COMPLETED', 'Completed'

    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name='enrollments',
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name='enrollments',
    )
    enrollment_date = models.DateField(auto_now_add=True)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'course'],
                name='unique_student_course_enrollment',
            ),
        ]
        ordering = ['-enrollment_date', 'course__code']

    def __str__(self):
        return f'{self.student.user.get_username()} enrolled in {self.course.code}'


class CourseAssignment(models.Model):
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name='assignments',
    )
    title = models.CharField(max_length=200)
    instructions = models.TextField()
    due_date = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_course_assignments',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['due_date', '-created_at']

    def __str__(self):
        return f'{self.course.code}: {self.title}'


class AssignmentSubmission(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = 'submitted', 'Submitted'
        GRADED = 'graded', 'Graded'

    assignment = models.ForeignKey(
        CourseAssignment,
        on_delete=models.CASCADE,
        related_name='submissions',
    )
    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name='assignment_submissions',
    )
    answer = models.TextField()
    submitted_at = models.DateTimeField(auto_now=True)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.SUBMITTED,
    )
    grade = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )
    feedback = models.TextField(blank=True)
    graded_at = models.DateTimeField(null=True, blank=True)
    graded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='graded_assignment_submissions',
    )

    class Meta:
        ordering = ['-submitted_at']
        constraints = [
            models.UniqueConstraint(
                fields=['assignment', 'student'],
                name='unique_assignment_student_submission',
            ),
        ]

    def __str__(self):
        return f'{self.student.user.get_username()}: {self.assignment.title}'


class AssignmentSubmissionAttachment(models.Model):
    submission = models.ForeignKey(
        AssignmentSubmission,
        on_delete=models.CASCADE,
        related_name='attachments',
    )
    file_name = models.CharField(max_length=255)
    file_size = models.PositiveIntegerField()
    file_data = models.BinaryField()
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['uploaded_at', 'pk']

    def __str__(self):
        return self.file_name


class LearningResource(models.Model):
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=100)
    description = models.TextField()
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='resources',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class NewsletterSubscription(models.Model):
    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.email


class SubscriptionCheckout(models.Model):
    class Provider(models.TextChoices):
        PAYSTACK = 'paystack', 'Paystack'
        STRIPE = 'stripe', 'Stripe'

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        SUCCEEDED = 'succeeded', 'Succeeded'
        FAILED = 'failed', 'Failed'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='subscription_checkouts',
    )
    provider = models.CharField(max_length=10, choices=Provider.choices)
    reference = models.CharField(max_length=255, unique=True)
    provider_checkout_id = models.CharField(max_length=255, blank=True)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.provider}: {self.reference}'


class CourseEnrollmentPayment(models.Model):
    class Provider(models.TextChoices):
        PAYSTACK = 'paystack', 'Paystack'
        STRIPE = 'stripe', 'Stripe'

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        SUCCEEDED = 'succeeded', 'Succeeded'
        FAILED = 'failed', 'Failed'

    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name='course_payments',
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name='enrollment_payments',
    )
    provider = models.CharField(max_length=10, choices=Provider.choices)
    reference = models.CharField(max_length=255, unique=True)
    provider_checkout_id = models.CharField(max_length=255, blank=True)
    checkout_url = models.URLField(blank=True)
    amount_ngn = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'course'],
                condition=Q(status='pending'),
                name='unique_pending_course_payment',
            ),
        ]

    def __str__(self):
        return f'{self.course.code}: {self.student.user.get_username()} ({self.status})'


class PortalSubscription(models.Model):
    class Provider(models.TextChoices):
        PAYSTACK = 'paystack', 'Paystack'
        STRIPE = 'stripe', 'Stripe'

    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        PAST_DUE = 'past_due', 'Past due'
        CANCELED = 'canceled', 'Canceled'

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='portal_subscription',
    )
    provider = models.CharField(max_length=10, choices=Provider.choices)
    provider_customer_id = models.CharField(max_length=255, blank=True)
    provider_subscription_id = models.CharField(max_length=255, blank=True)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    current_period_end = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.user.get_username()} - {self.status_label}'

    @property
    def status_label(self):
        return self.Status(self.status).label


class PulsePost(models.Model):
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='pulse_posts',
    )
    content = models.TextField(max_length=500)
    tag = models.CharField(max_length=40, blank=True, default='devlog')
    likes_count = models.PositiveIntegerField(default=0)
    reposts_count = models.PositiveIntegerField(default=0)
    liked_by = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name='liked_pulses',
    )
    reposted_by = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name='reposted_pulses',
    )
    parent = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='replies',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'@{self.author.get_username()}: {self.content[:40]}'


class DemonVideo(models.Model):
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='demon_videos',
    )
    title = models.CharField(max_length=180)
    description = models.TextField()
    category = models.CharField(max_length=40, default='Devlog')
    duration_label = models.CharField(max_length=16, blank=True, default='')
    views_count = models.PositiveIntegerField(default=0)
    video_file = models.FileField(
        upload_to='videos/',
        blank=True,
        validators=[FileExtensionValidator(['mp4', 'webm', 'ogv'])],
    )
    thumbnail = models.ImageField(
        upload_to='thumbnails/',
        blank=True,
        storage=VideoThumbnailStorage(),
    )
    video_url = models.URLField(blank=True)
    accent_color = models.CharField(max_length=16, default='#ff1e42')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(
                fields=['category', '-created_at'],
                name='video_category_recent_idx',
            ),
        ]

    def __str__(self):
        return self.title

    @property
    def download_url(self):
        if self.video_file:
            return self.video_file.url
        if self.video_url and urlsplit(self.video_url).path.lower().endswith(
            ('.mp4', '.webm', '.ogv')
        ):
            return _media_download_url(self.video_url)
        return ''

    @property
    def playback_url(self):
        if self.video_file:
            return self.video_file.url
        return self.video_url

    @property
    def youtube_thumbnail_url(self):
        parts = urlsplit(self.video_url)
        hostname = (parts.hostname or '').lower()
        video_id = ''

        if hostname == 'youtu.be':
            video_id = parts.path.strip('/').split('/', 1)[0]
        elif hostname in {
            'youtube.com',
            'www.youtube.com',
            'm.youtube.com',
            'youtube-nocookie.com',
            'www.youtube-nocookie.com',
        }:
            path_parts = [part for part in parts.path.split('/') if part]
            if parts.path == '/watch':
                video_id = dict(parse_qsl(parts.query)).get('v', '')
            elif len(path_parts) == 2 and path_parts[0] in {
                'embed',
                'live',
                'shorts',
            }:
                video_id = path_parts[1]

        valid_video_id = len(video_id) == 11 and all(
            character.isascii()
            and (character.isalnum() or character in '_-')
            for character in video_id
        )
        if not valid_video_id:
            return ''
        return f'https://img.youtube.com/vi/{video_id}/hqdefault.jpg'


class GameRepo(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='game_repos',
    )
    slug = models.SlugField(max_length=100, unique=True)
    name = models.CharField(max_length=120)
    tagline = models.CharField(max_length=240)
    engine = models.CharField(max_length=40, default='Godot 4')
    language = models.CharField(max_length=40, default='GDScript')
    version = models.CharField(max_length=32, default='v0.1.0-alpha')
    readme_snippet = models.TextField()
    code_snippet = models.TextField(blank=True)
    stars_count = models.PositiveIntegerField(default=0)
    forks_count = models.PositiveIntegerField(default=0)
    starred_by = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name='starred_repos',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-stars_count', '-updated_at']

    def __str__(self):
        return f'{self.owner.get_username()}/{self.slug}'


class InfernalTrack(models.Model):
    artist = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='infernal_tracks',
    )
    title = models.CharField(max_length=160)
    album = models.CharField(max_length=120, default='Abyssal Sessions')
    genre = models.CharField(max_length=60, default='Dark Synthwave')
    bpm = models.PositiveIntegerField(default=128)
    duration_seconds = models.PositiveIntegerField(default=192)
    synth_preset = models.CharField(max_length=32, default='crimson_boss')
    audio_file = models.FileField(
        upload_to='tracks/',
        blank=True,
        validators=[FileExtensionValidator(['mp3', 'ogg', 'wav'])],
    )
    audio_url = models.URLField(blank=True)
    plays_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-plays_count', '-created_at']
        indexes = [
            models.Index(
                fields=['genre', '-plays_count', '-created_at'],
                name='track_genre_popular_idx',
            ),
        ]

    def __str__(self):
        return f'{self.title} — {self.artist.get_username()}'

    @property
    def duration_formatted(self):
        minutes, seconds = divmod(self.duration_seconds, 60)
        return f'{minutes}:{seconds:02d}'

    @property
    def playback_url(self):
        if self.audio_file:
            return reverse('beat_audio', kwargs={'track_id': self.pk})
        return self.audio_url

    @property
    def download_url(self):
        if self.audio_file:
            return reverse('beat_download', kwargs={'track_id': self.pk})
        if self.audio_url:
            parts = urlsplit(self.audio_url)
            if not parts.path.lower().endswith(('.mp3', '.ogg', '.wav')):
                return ''
            return _media_download_url(self.audio_url)
        return ''
