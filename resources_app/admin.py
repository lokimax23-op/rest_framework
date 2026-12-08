from django.contrib import admin
from django.contrib.auth import get_user_model
from django.utils import timezone

from .models import (
    AssignmentSubmission,
    Course,
    CourseAssignment,
    CourseEnrollmentPayment,
    DemonVideo,
    Enrollment,
    GameRepo,
    InstructorApplication,
    InfernalTrack,
    LearningResource,
    NewsletterSubscription,
    PortalSubscription,
    PulsePost,
    StudentProfile,
    SubscriptionCheckout,
)


class AssignmentSubmissionInline(admin.TabularInline):
    model = AssignmentSubmission
    extra = 0
    fields = ('student', 'status', 'grade', 'feedback', 'submitted_at')
    readonly_fields = ('student', 'submitted_at')


@admin.register(CourseAssignment)
class CourseAssignmentAdmin(admin.ModelAdmin):
    list_display = ('title', 'course', 'due_date', 'created_by', 'created_at')
    list_filter = ('course', 'due_date')
    search_fields = ('title', 'instructions', 'course__code', 'course__title')
    inlines = (AssignmentSubmissionInline,)


@admin.register(AssignmentSubmission)
class AssignmentSubmissionAdmin(admin.ModelAdmin):
    list_display = ('assignment', 'student', 'status', 'grade', 'submitted_at')
    list_filter = ('status', 'assignment__course', 'submitted_at')
    search_fields = (
        'assignment__title',
        'student__user__username',
        'student__user__email',
        'answer',
        'feedback',
    )
    readonly_fields = ('submitted_at', 'graded_at')


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'gender', 'phone')
    list_filter = ('gender',)
    search_fields = ('user__username', 'user__email')


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = (
        'code',
        'title',
        'instructor',
        'duration_weeks',
        'enrollment_price_ngn',
    )
    list_filter = ('duration_weeks',)
    search_fields = ('code', 'title', 'description', 'instructor__username')

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'instructor':
            user_model = get_user_model()
            kwargs['queryset'] = user_model.objects.filter(
                instructor_application__status=InstructorApplication.Status.APPROVED
            ).order_by('username')
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(InstructorApplication)
class InstructorApplicationAdmin(admin.ModelAdmin):
    list_display = ('user', 'status', 'created_at', 'reviewed_by', 'reviewed_at')
    list_filter = ('status', 'created_at', 'reviewed_at')
    search_fields = (
        'user__username',
        'user__email',
        'user__first_name',
        'user__last_name',
    )
    readonly_fields = (
        'user',
        'qualifications',
        'experience',
        'motivation',
        'credential_url',
        'status',
        'reviewed_by',
        'reviewed_at',
        'created_at',
        'updated_at',
    )
    fields = (
        'user',
        'qualifications',
        'experience',
        'motivation',
        'credential_url',
        'status',
        'review_notes',
        'reviewed_by',
        'reviewed_at',
        'created_at',
        'updated_at',
    )
    actions = ('approve_applications', 'reject_applications')

    @admin.action(description='Approve selected instructor applications')
    def approve_applications(self, request, queryset):
        reviewed_at = timezone.now()
        updated = queryset.update(
            status=InstructorApplication.Status.APPROVED,
            reviewed_by=request.user,
            reviewed_at=reviewed_at,
            updated_at=reviewed_at,
        )
        self.message_user(request, f'{updated} application(s) approved.')

    @admin.action(description='Reject selected instructor applications')
    def reject_applications(self, request, queryset):
        user_ids = list(queryset.values_list('user_id', flat=True))
        reviewed_at = timezone.now()
        updated = queryset.update(
            status=InstructorApplication.Status.REJECTED,
            reviewed_by=request.user,
            reviewed_at=reviewed_at,
            updated_at=reviewed_at,
        )
        Course.objects.filter(instructor_id__in=user_ids).update(instructor=None)
        self.message_user(request, f'{updated} application(s) rejected.')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CourseEnrollmentPayment)
class CourseEnrollmentPaymentAdmin(admin.ModelAdmin):
    list_display = ('course', 'student', 'provider', 'amount_ngn', 'status', 'created_at')
    list_filter = ('provider', 'status', 'created_at')
    search_fields = ('course__code', 'course__title', 'student__user__username', 'reference')
    readonly_fields = (
        'student',
        'course',
        'provider',
        'reference',
        'provider_checkout_id',
        'checkout_url',
        'amount_ngn',
        'status',
        'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_staff and (
            request.user.is_superuser
            or request.user.has_perm('resources_app.view_courseenrollmentpayment')
        )

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ('student', 'course', 'enrollment_date', 'status')
    list_filter = ('status', 'enrollment_date')
    search_fields = (
        'student__user__username',
        'student__user__email',
        'course__code',
        'course__title',
    )


@admin.register(LearningResource)
class LearningResourceAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'author', 'created_at')
    list_filter = ('category', 'created_at')
    search_fields = ('title', 'description', 'author__username')


@admin.register(NewsletterSubscription)
class NewsletterSubscriptionAdmin(admin.ModelAdmin):
    list_display = ('email', 'is_active', 'created_at')
    list_filter = ('is_active', 'created_at')
    search_fields = ('email',)


@admin.register(PortalSubscription)
class PortalSubscriptionAdmin(admin.ModelAdmin):
    list_display = ('user', 'provider', 'status', 'current_period_end', 'updated_at')
    list_filter = ('provider', 'status')
    search_fields = ('user__username', 'user__email', 'provider_subscription_id')
    readonly_fields = ('provider_customer_id', 'provider_subscription_id', 'updated_at')


@admin.register(SubscriptionCheckout)
class SubscriptionCheckoutAdmin(admin.ModelAdmin):
    list_display = ('user', 'provider', 'status', 'created_at')
    list_filter = ('provider', 'status', 'created_at')
    search_fields = ('user__username', 'user__email', 'reference')
    readonly_fields = ('reference', 'provider_checkout_id', 'created_at')


@admin.register(PulsePost)
class PulsePostAdmin(admin.ModelAdmin):
    list_display = ('author', 'tag', 'likes_count', 'reposts_count', 'created_at')
    list_filter = ('tag', 'created_at')
    search_fields = ('author__username', 'content', 'tag')


@admin.register(DemonVideo)
class DemonVideoAdmin(admin.ModelAdmin):
    list_display = ('title', 'creator', 'category', 'views_count', 'created_at')
    list_filter = ('category', 'created_at')
    search_fields = ('title', 'description', 'creator__username')


@admin.register(GameRepo)
class GameRepoAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'engine', 'language', 'version', 'stars_count')
    list_filter = ('engine', 'language')
    search_fields = ('name', 'slug', 'tagline', 'owner__username')


@admin.register(InfernalTrack)
class InfernalTrackAdmin(admin.ModelAdmin):
    list_display = ('title', 'artist', 'album', 'genre', 'bpm', 'plays_count')
    list_filter = ('genre', 'synth_preset')
    search_fields = ('title', 'album', 'artist__username')
