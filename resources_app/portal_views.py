import json
import logging
import secrets
import smtplib
from io import BytesIO

import stripe
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Avg, Count, Prefetch, Q
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import get_valid_filename
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .assignment_forms import (
    AssignmentAnswerForm,
    AssignmentGradeForm,
    CourseAssignmentForm,
)
from .email_auth import (
    send_account_activity_notification,
    send_signup_verification,
)
from .forms import (
    InstructorApplicationForm,
    NewsletterSubscriptionForm,
    ProfilePictureUpdateForm,
    StudentRegistrationForm,
)
from .models import (
    ASSIGNMENT_ATTACHMENT_MAX_FILES,
    ASSIGNMENT_ATTACHMENT_MAX_TOTAL_BYTES,
    AssignmentSubmission,
    AssignmentSubmissionAttachment,
    Course,
    CourseAssignment,
    CourseEnrollmentPayment,
    DemonVideo,
    Enrollment,
    GameRepo,
    InfernalTrack,
    InstructorApplication,
    LearningResource,
    NewsletterSubscription,
    PortalSubscription,
    PulsePost,
    StudentProfile,
    SubscriptionCheckout,
)
from .payments import (
    activate_subscription,
    create_paystack_checkout,
    create_paystack_course_checkout,
    create_stripe_checkout,
    create_stripe_course_checkout,
    external_object_id,
    is_paystack_configured,
    is_stripe_configured,
    is_verified_paystack_transaction,
    is_verified_paystack_charge,
    paystack_mode,
    paystack_subscription_code,
    set_subscription_status_by_provider_id,
    stripe_invoice_subscription_id,
    stripe_mode,
    valid_paystack_signature,
    verify_paystack_transaction,
)
from .profile_storage import ImageStorageError

logger = logging.getLogger(__name__)


def portal_home(request):
    context = {
        'courses': (
            Course.objects.select_related('instructor')
            .annotate(
                learner_count=Count(
                    'enrollments',
                    filter=Q(
                        enrollments__status__in=(
                            Enrollment.Status.ACTIVE,
                            Enrollment.Status.COMPLETED,
                        )
                    ),
                )
            )
            .order_by('-learner_count', 'code')[:6]
        ),
        'pulses': (
            PulsePost.objects.filter(parent__isnull=True)
            .select_related('author', 'author__profile')
            .prefetch_related('liked_by', 'reposted_by', 'replies')[:4]
        ),
        'videos': DemonVideo.objects.select_related('creator')[:4],
        'repos': GameRepo.objects.select_related('owner').prefetch_related('starred_by')[:4],
        'tracks': InfernalTrack.objects.select_related('artist')[:4],
        'pulse_count': PulsePost.objects.filter(parent__isnull=True).count(),
        'video_count': DemonVideo.objects.count(),
        'repo_count': GameRepo.objects.count(),
        'track_count': InfernalTrack.objects.count(),
        'course_count': Course.objects.count(),
        'student_count': StudentProfile.objects.count(),
        'resource_count': LearningResource.objects.count(),
        'resources': LearningResource.objects.select_related('author')[:3],
    }
    return render(request, 'portal/home.html', context)


@login_required
def instructor_apply(request):
    application = InstructorApplication.objects.filter(user=request.user).first()
    form = None
    if not application or application.status != InstructorApplication.Status.APPROVED:
        form = InstructorApplicationForm(
            request.POST or None,
            instance=application,
        )
        if request.method == 'POST' and form.is_valid():
            application = form.save(commit=False)
            application.user = request.user
            application.status = InstructorApplication.Status.PENDING
            application.reviewed_by = None
            application.reviewed_at = None
            application.review_notes = ''
            application.save()
            messages.success(
                request,
                'Your instructor application was submitted for admin review.',
            )
            return redirect('instructor_apply')

    return render(
        request,
        'portal/instructor_application.html',
        {
            'application': application,
            'form': form,
            'page_title': 'Apply to teach',
        },
    )


def course_catalog(request):
    search_query = request.GET.get('q', '').strip()
    courses = Course.objects.select_related('instructor').annotate(
        learner_count=Count(
            'enrollments',
            filter=Q(
                enrollments__status__in=(
                    Enrollment.Status.ACTIVE,
                    Enrollment.Status.COMPLETED,
                )
            ),
        )
    )
    if search_query:
        courses = courses.filter(
            Q(code__icontains=search_query)
            | Q(title__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(instructor__first_name__icontains=search_query)
            | Q(instructor__last_name__icontains=search_query)
        )

    profile = (
        StudentProfile.objects.filter(user=request.user).first()
        if request.user.is_authenticated
        else None
    )
    enrolled_course_ids = set(
        Enrollment.objects.filter(student=profile).values_list(
            'course_id',
            flat=True,
        ).filter(status__in=(Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED))
    ) if profile else set()
    verified_instructor = (
        InstructorApplication.objects.filter(
            user=request.user,
            status=InstructorApplication.Status.APPROVED,
        ).exists()
        if request.user.is_authenticated
        else False
    )

    if request.GET.get('format') == 'json':
        response = JsonResponse(
            {
                'courses': [
                    {
                        'id': course.pk,
                        'code': course.code,
                        'title': course.title,
                        'description': course.description,
                        'duration_weeks': course.duration_weeks,
                        'enrollment_price_ngn': course.enrollment_price_ngn,
                        'learner_count': getattr(course, 'learner_count'),
                        'is_enrolled': course.pk in enrolled_course_ids,
                        'can_manage': bool(
                            request.user.is_authenticated
                            and (
                                request.user.is_staff
                                or (
                                    verified_instructor
                                    and course.instructor_id == request.user.pk
                                )
                            )
                        ),
                        'instructor': (
                            course.instructor.get_full_name()
                            or course.instructor.get_username()
                            if course.instructor
                            else 'To be announced'
                        ),
                        'enrollment_url': f'/courses/{course.pk}/enroll/',
                        'assignments_url': f'/courses/{course.pk}/assignments/',
                        'paystack_mode': paystack_mode(),
                        'stripe_mode': (
                            stripe_mode() if is_stripe_configured() else ''
                        ),
                    }
                    for course in courses
                ]
            }
        )
        response['Cache-Control'] = 'private, no-store'
        return response

    context = {
        'courses': courses,
        'search_query': search_query,
        'page_title': 'LokiSpace Guild Quests',
        'enrolled_course_ids': enrolled_course_ids,
        'verified_instructor': verified_instructor,
        'course_paystack_mode': paystack_mode(),
        'course_stripe_mode': (
            stripe_mode() if is_stripe_configured() else ''
        ),
    }
    response = render(request, 'portal/course_catalog.html', context)
    response['Cache-Control'] = 'private, no-store'
    return response


@login_required
def student_dashboard(request):
    profile = StudentProfile.objects.filter(user=request.user).first()
    if profile is None:
        if request.user.is_staff:
            return redirect('admin:index')
        messages.error(
            request,
            'Your account does not have a student profile. Please contact the branch administrator.',
        )
        return redirect('home')

    enrollments = list(
        Enrollment.objects.filter(
            student=profile,
            status__in=(Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED),
        )
        .select_related('course', 'course__instructor')
    )
    enrolled_course_ids = [item.course_id for item in enrollments]
    assignment_totals = dict(
        CourseAssignment.objects.filter(course_id__in=enrolled_course_ids)
        .values_list('course_id')
        .annotate(total=Count('id'))
    )
    student_submissions = (
        AssignmentSubmission.objects.filter(
            student=profile,
            assignment__course_id__in=enrolled_course_ids,
        )
        .values('assignment__course_id')
        .annotate(
            submitted_count=Count('id'),
            graded_count=Count(
                'id',
                filter=Q(status=AssignmentSubmission.Status.GRADED),
            ),
            avg_grade=Avg(
                'grade',
                filter=Q(status=AssignmentSubmission.Status.GRADED),
            ),
        )
    )
    submission_map = {
        row['assignment__course_id']: row for row in student_submissions
    }
    total_pending_assignments = 0
    for item in enrollments:
        total_assignments = assignment_totals.get(item.course_id, 0)
        stats = submission_map.get(item.course_id, {})
        submitted_count = stats.get('submitted_count', 0)
        graded_count = stats.get('graded_count', 0)
        pending_count = max(0, total_assignments - submitted_count)
        total_pending_assignments += pending_count
        item.total_assignments = total_assignments
        item.submitted_count = submitted_count
        item.graded_count = graded_count
        item.pending_count = pending_count
        item.average_grade = stats.get('avg_grade')
        item.progress_percent = (
            int(round((submitted_count / total_assignments) * 100))
            if total_assignments
            else 0
        )

    instructor_application = InstructorApplication.objects.filter(
        user=request.user
    ).first()
    is_verified_instructor = request.user.is_staff or bool(
        instructor_application
        and instructor_application.status
        == InstructorApplication.Status.APPROVED
    )
    taught_courses = []
    if is_verified_instructor:
        taught_courses = list(
            Course.objects.filter(instructor=request.user).annotate(
                learner_count=Count(
                    'enrollments',
                    filter=Q(
                        enrollments__status__in=(
                            Enrollment.Status.ACTIVE,
                            Enrollment.Status.COMPLETED,
                        )
                    ),
                    distinct=True,
                ),
                assignment_count=Count('assignments', distinct=True),
                pending_submissions_count=Count(
                    'assignments__submissions',
                    filter=Q(
                        assignments__submissions__status=(
                            AssignmentSubmission.Status.SUBMITTED
                        )
                    ),
                    distinct=True,
                ),
            )
        )

    user_pulses = PulsePost.objects.filter(author=request.user, parent__isnull=True)[:5]
    starred_repos = request.user.starred_repos.select_related('owner')[:4]
    return render(
        request,
        'portal/dashboard.html',
        {
            'profile': profile,
            'enrollments': enrollments,
            'taught_courses': taught_courses,
            'instructor_application': instructor_application,
            'is_verified_instructor': is_verified_instructor,
            'total_pending_assignments': total_pending_assignments,
            'user_pulses': user_pulses,
            'starred_repos': starred_repos,
            'page_title': 'LokiSpace Crypt',
        },
    )


def portal_settings(request):
    profile = None
    if request.user.is_authenticated:
        profile = StudentProfile.objects.filter(user=request.user).first()
    return render(
        request,
        'portal/settings.html',
        {'profile': profile, 'page_title': 'Settings'},
    )


@login_required
@require_POST
def update_profile_picture(request):
    redirect_name = (
        'settings'
        if request.POST.get('return_to') == 'settings'
        else 'student_dashboard'
    )
    profile = get_object_or_404(StudentProfile, user=request.user)
    form = ProfilePictureUpdateForm(
        request.POST,
        request.FILES,
        instance=profile,
    )
    if form.is_valid():
        try:
            form.save()
        except ImageStorageError as error:
            form.add_error('profile_picture', str(error))
        else:
            messages.success(request, 'Your profile picture has been updated.')
            return redirect(redirect_name)

    error_message = form.errors.get('profile_picture')
    if error_message:
        messages.error(request, str(error_message[0]))
    else:
        messages.error(request, 'Choose a valid profile picture.')
    return redirect(redirect_name)


@login_required
def enroll_course(request, course_id):
    if request.method != 'POST':
        return redirect('course_catalog')
    course = get_object_or_404(Course, pk=course_id)
    profile = StudentProfile.objects.filter(user=request.user).first()
    if profile is None:
        if request.user.is_staff:
            return redirect('admin:index')
        messages.error(
            request,
            'Your account does not have a student profile. Please contact the branch administrator.',
        )
        return redirect('course_catalog')

    if Enrollment.objects.filter(
        student=profile,
        course=course,
        status__in=(Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED),
    ).exists():
        messages.info(request, f'You are already enrolled in {course.title}.')
        return redirect('student_dashboard')

    provider = request.POST.get('provider', '')
    if provider not in {
        CourseEnrollmentPayment.Provider.PAYSTACK,
        CourseEnrollmentPayment.Provider.STRIPE,
    }:
        messages.error(request, 'Choose Paystack or Stripe to continue.')
        return redirect('course_catalog')
    if provider == CourseEnrollmentPayment.Provider.PAYSTACK and not paystack_mode():
        messages.error(
            request,
            'Paystack course checkout is unavailable until PAYSTACK_SECRET_KEY is configured.',
        )
        return redirect('course_catalog')
    if provider == CourseEnrollmentPayment.Provider.STRIPE and not is_stripe_configured():
        messages.error(
            request,
            'Stripe course checkout requires STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET.',
        )
        return redirect('course_catalog')
    if not (request.user.email or '').strip():
        messages.error(
            request,
            'Add an email address to your account before starting checkout.',
        )
        return redirect('course_catalog')

    checkout, created = CourseEnrollmentPayment.objects.get_or_create(
        student=profile,
        course=course,
        status=CourseEnrollmentPayment.Status.PENDING,
        defaults={
            'provider': provider,
            'reference': secrets.token_urlsafe(24),
            'amount_ngn': course.enrollment_price_ngn,
        },
    )
    if not created:
        if checkout.provider != provider:
            messages.info(
                request,
                'A course checkout is already pending with '
                f'{checkout.get_provider_display()}. Continue that checkout first.',
            )
            if checkout.checkout_url:
                return redirect(checkout.checkout_url)
            return redirect('course_catalog')
        if checkout.checkout_url:
            return redirect(checkout.checkout_url)

    try:
        if provider == CourseEnrollmentPayment.Provider.PAYSTACK:
            checkout_url = create_paystack_course_checkout(request, checkout)
        else:
            checkout_url = create_stripe_course_checkout(request, checkout)
    except (ValueError, RuntimeError, stripe.StripeError) as exc:
        checkout.status = CourseEnrollmentPayment.Status.FAILED
        checkout.save(update_fields=['status'])
        messages.error(request, str(exc))
        return redirect('course_catalog')

    return redirect(checkout_url)


def _can_manage_course_assignments(user, course):
    return user.is_staff or (
        course.instructor_id == user.pk
        and InstructorApplication.objects.filter(
            user=user,
            status=InstructorApplication.Status.APPROVED,
        ).exists()
    )


@transaction.atomic
def _complete_course_payment(checkout):
    payment = CourseEnrollmentPayment.objects.select_for_update().get(
        pk=checkout.pk
    )
    if payment.status != CourseEnrollmentPayment.Status.SUCCEEDED:
        payment.status = CourseEnrollmentPayment.Status.SUCCEEDED
        payment.save(update_fields=['status'])

    enrollment, created = Enrollment.objects.get_or_create(
        student=payment.student,
        course=payment.course,
        defaults={'status': Enrollment.Status.ACTIVE},
    )
    if not created and enrollment.status == Enrollment.Status.PENDING:
        enrollment.status = Enrollment.Status.ACTIVE
        enrollment.save(update_fields=['status'])


@login_required
def course_paystack_return(request):
    reference = (
        request.GET.get('reference') or request.GET.get('trxref') or ''
    ).strip()
    checkout = (
        CourseEnrollmentPayment.objects.filter(
            reference=reference,
            student__user=request.user,
            provider=CourseEnrollmentPayment.Provider.PAYSTACK,
        )
        .select_related('student__user', 'course')
        .first()
        if reference
        else None
    )
    if checkout is None:
        messages.error(request, 'We could not find that course payment.')
        return redirect('course_catalog')

    try:
        payment = verify_paystack_transaction(reference)
    except (ValueError, RuntimeError) as exc:
        messages.error(request, str(exc))
        return redirect('course_catalog')

    if not is_verified_paystack_charge(
        payment,
        checkout.reference,
        request.user.email,
        checkout.amount_ngn * 100,
    ):
        checkout.status = CourseEnrollmentPayment.Status.FAILED
        checkout.save(update_fields=['status'])
        messages.error(request, 'Course payment could not be confirmed.')
        return redirect('course_catalog')

    _complete_course_payment(checkout)
    messages.success(
        request,
        f'Payment confirmed. You are enrolled in {checkout.course.title}.',
    )
    return redirect('course_assignments', course_id=checkout.course_id)


@login_required
def course_stripe_return(request):
    session_id = request.GET.get('session_id', '').strip()
    if not is_stripe_configured() or not session_id:
        messages.error(request, 'The Stripe course payment could not be verified.')
        return redirect('course_catalog')

    stripe.api_key = settings.STRIPE_SECRET_KEY
    try:
        session = stripe.checkout.Session.retrieve(session_id)
    except stripe.StripeError:
        messages.error(request, 'Stripe could not verify this course payment.')
        return redirect('course_catalog')

    metadata = session.metadata or {}
    payment_id = str(metadata.get('course_payment_id', '')).strip()
    checkout = (
        CourseEnrollmentPayment.objects.filter(
            pk=int(payment_id),
            provider_checkout_id=session.id,
            student__user=request.user,
            provider=CourseEnrollmentPayment.Provider.STRIPE,
        )
        .select_related('student__user', 'course')
        .first()
        if payment_id.isdigit()
        else None
    )
    if checkout is None:
        messages.error(
            request,
            'This Stripe course payment does not belong to your account.',
        )
        return redirect('course_catalog')

    if (
        session.status != 'complete'
        or session.payment_status != 'paid'
        or session.amount_total != checkout.amount_ngn * 100
        or str(session.currency or '').lower() != 'ngn'
        or str(session.client_reference_id or '') != str(request.user.pk)
    ):
        messages.info(request, 'Stripe is still confirming your course payment.')
        return redirect('course_catalog')

    _complete_course_payment(checkout)
    messages.success(
        request,
        f'Payment confirmed. You are enrolled in {checkout.course.title}.',
    )
    return redirect('course_assignments', course_id=checkout.course_id)


@login_required
def course_assignments(request, course_id):
    course = get_object_or_404(Course, pk=course_id)
    can_manage = _can_manage_course_assignments(request.user, course)
    profile = StudentProfile.objects.filter(user=request.user).first()
    is_enrolled = bool(
        profile
        and Enrollment.objects.filter(
            student=profile,
            course=course,
            status__in=(Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED),
        ).exists()
    )
    if not can_manage and not is_enrolled:
        raise PermissionDenied

    form = CourseAssignmentForm()
    if request.method == 'POST':
        if not can_manage:
            raise PermissionDenied
        form = CourseAssignmentForm(request.POST)
        if form.is_valid():
            assignment = form.save(commit=False)
            assignment.course = course
            assignment.created_by = request.user
            assignment.save()
            messages.success(request, 'Assignment created for this course.')
            return redirect('course_assignments', course_id=course.pk)

    assignments = list(
        CourseAssignment.objects.filter(course=course).prefetch_related(
            'submissions__student__user',
            Prefetch(
                'submissions__attachments',
                queryset=AssignmentSubmissionAttachment.objects.defer(
                    'file_data'
                ),
            ),
        )
    )
    active_enrollments = []
    if can_manage:
        active_enrollments = list(
            Enrollment.objects.filter(
                course=course,
                status__in=(
                    Enrollment.Status.ACTIVE,
                    Enrollment.Status.COMPLETED,
                ),
            )
            .select_related('student__user')
            .order_by('status', 'student__user__username')
        )

    assignment_rows = []
    total_pending_grading = 0
    total_graded_submissions = 0
    student_submitted_count = 0
    student_graded_scores = []

    for assignment in assignments:
        submissions = list(assignment.submissions.all())
        pending_count = sum(
            1
            for s in submissions
            if s.status == AssignmentSubmission.Status.SUBMITTED
        )
        graded_count = sum(
            1
            for s in submissions
            if s.status == AssignmentSubmission.Status.GRADED
        )
        total_pending_grading += pending_count
        total_graded_submissions += graded_count
        missing_students = []
        if can_manage:
            for submission in submissions:
                submission.grade_form = AssignmentGradeForm(instance=submission)
            submitted_student_ids = {s.student_id for s in submissions}
            missing_students = [
                enrollment.student
                for enrollment in active_enrollments
                if enrollment.student_id not in submitted_student_ids
            ]
        own_submission = next(
            (
                submission
                for submission in submissions
                if profile and submission.student_id == profile.pk
            ),
            None,
        )
        if own_submission:
            student_submitted_count += 1
            if (
                own_submission.status == AssignmentSubmission.Status.GRADED
                and own_submission.grade is not None
            ):
                student_graded_scores.append(float(own_submission.grade))

        assignment_rows.append(
            {
                'assignment': assignment,
                'own_submission': own_submission,
                'submissions': submissions if can_manage else [],
                'pending_count': pending_count,
                'graded_count': graded_count,
                'missing_students': missing_students,
                'answer_form': (
                    AssignmentAnswerForm(
                        initial={
                            'answer': (
                                own_submission.answer if own_submission else ''
                            )
                        }
                    )
                    if profile and is_enrolled and not can_manage
                    else None
                ),
            }
        )

    assignment_count = len(assignments)
    course_summary = {
        'assignment_count': assignment_count,
        'enrolled_count': len(active_enrollments),
        'pending_grading_count': total_pending_grading,
        'graded_submissions_count': total_graded_submissions,
        'submitted_count': student_submitted_count,
        'pending_count': max(0, assignment_count - student_submitted_count),
        'graded_count': len(student_graded_scores),
        'average_grade': (
            round(sum(student_graded_scores) / len(student_graded_scores), 1)
            if student_graded_scores
            else None
        ),
        'progress_percent': (
            int(round((student_submitted_count / assignment_count) * 100))
            if assignment_count
            else 0
        ),
    }

    return render(
        request,
        'portal/course_assignments.html',
        {
            'course': course,
            'assignments': assignment_rows,
            'active_enrollments': active_enrollments,
            'course_summary': course_summary,
            'can_manage': can_manage,
            'form': form,
            'page_title': f'{course.code} assignments',
        },
    )


@login_required
@require_POST
def submit_assignment_answer(request, course_id, assignment_id):
    course = get_object_or_404(Course, pk=course_id)
    assignment = get_object_or_404(
        CourseAssignment,
        pk=assignment_id,
        course=course,
    )
    profile = StudentProfile.objects.filter(user=request.user).first()
    if profile is None or not Enrollment.objects.filter(
        student=profile,
        course=course,
        status=Enrollment.Status.ACTIVE,
    ).exists():
        raise PermissionDenied
    if _can_manage_course_assignments(request.user, course):
        raise PermissionDenied

    submission = AssignmentSubmission.objects.filter(
        assignment=assignment,
        student=profile,
    ).first()
    form = AssignmentAnswerForm(
        request.POST,
        request.FILES,
        initial={'answer': submission.answer if submission else ''},
    )
    if not form.is_valid():
        messages.error(request, '; '.join(
            error
            for errors in form.errors.values()
            for error in errors
        ))
        return redirect('course_assignments', course_id=course.pk)

    attachments = form.cleaned_data['attachments']
    replace_attachments = form.cleaned_data['replace_attachments']
    kept_attachments = (
        AssignmentSubmissionAttachment.objects.filter(
            submission=submission
        )
        if submission and not replace_attachments
        else AssignmentSubmissionAttachment.objects.none()
    )
    if (
        kept_attachments.count() + len(attachments)
        > ASSIGNMENT_ATTACHMENT_MAX_FILES
        or sum(kept_attachments.values_list('file_size', flat=True))
        + sum(file.size for file in attachments)
        > ASSIGNMENT_ATTACHMENT_MAX_TOTAL_BYTES
    ):
        messages.error(
            request,
            'Your attached files would exceed the limit of 5 files and '
            '4 MB total. Replace existing files or remove some before '
            'submitting.',
        )
        return redirect('course_assignments', course_id=course.pk)

    with transaction.atomic():
        saved_submission = submission or AssignmentSubmission(
            assignment=assignment,
            student=profile,
        )
        saved_submission.answer = form.cleaned_data['answer']
        saved_submission.status = AssignmentSubmission.Status.SUBMITTED
        saved_submission.grade = None
        saved_submission.feedback = ''
        saved_submission.graded_at = None
        saved_submission.graded_by = None
        saved_submission.save()
        if replace_attachments:
            saved_submission.attachments.all().delete()
        for uploaded_file in attachments:
            filename = uploaded_file.name.replace('\\', '/').rsplit('/', 1)[-1]
            filename = get_valid_filename(filename)[:255]
            file_data = b''.join(uploaded_file.chunks())
            AssignmentSubmissionAttachment.objects.create(
                submission=saved_submission,
                file_name=filename,
                file_size=len(file_data),
                file_data=file_data,
            )
    messages.success(request, 'Your assignment answer has been submitted.')
    return redirect('course_assignments', course_id=course.pk)


@login_required
def download_assignment_attachment(
    request,
    course_id,
    assignment_id,
    submission_id,
    attachment_id,
):
    course = get_object_or_404(Course, pk=course_id)
    assignment = get_object_or_404(
        CourseAssignment,
        pk=assignment_id,
        course=course,
    )
    submission = get_object_or_404(
        AssignmentSubmission,
        pk=submission_id,
        assignment=assignment,
    )
    can_manage = _can_manage_course_assignments(request.user, course)
    profile = StudentProfile.objects.filter(user=request.user).first()
    is_enrolled = bool(
        profile
        and Enrollment.objects.filter(
            student=profile,
            course=course,
            status__in=(Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED),
        ).exists()
    )
    if not can_manage and (
        not is_enrolled or submission.student_id != profile.pk
    ):
        raise PermissionDenied

    attachment = get_object_or_404(
        AssignmentSubmissionAttachment,
        pk=attachment_id,
        submission=submission,
    )
    response = FileResponse(
        BytesIO(bytes(attachment.file_data)),
        as_attachment=True,
        filename=attachment.file_name,
        content_type='application/octet-stream',
    )
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
@require_POST
def grade_assignment_submission(
    request,
    course_id,
    assignment_id,
    submission_id,
):
    course = get_object_or_404(Course, pk=course_id)
    if not _can_manage_course_assignments(request.user, course):
        raise PermissionDenied
    assignment = get_object_or_404(
        CourseAssignment,
        pk=assignment_id,
        course=course,
    )
    submission = get_object_or_404(
        AssignmentSubmission,
        pk=submission_id,
        assignment=assignment,
    )
    form = AssignmentGradeForm(request.POST, instance=submission)
    if not form.is_valid():
        messages.error(request, 'Enter a grade from 0 to 100.')
        return redirect('course_assignments', course_id=course.pk)

    graded_submission = form.save(commit=False)
    graded_submission.status = AssignmentSubmission.Status.GRADED
    graded_submission.graded_at = timezone.now()
    graded_submission.graded_by = request.user
    graded_submission.save()
    messages.success(request, 'Grade and feedback saved.')
    return redirect('course_assignments', course_id=course.pk)


@login_required
@require_POST
def delete_course_assignment(request, course_id, assignment_id):
    course = get_object_or_404(Course, pk=course_id)
    if not _can_manage_course_assignments(request.user, course):
        raise PermissionDenied
    assignment = get_object_or_404(
        CourseAssignment,
        pk=assignment_id,
        course=course,
    )
    assignment_title = assignment.title
    assignment.delete()
    messages.success(request, f'Deleted assignment "{assignment_title}".')
    return redirect('course_assignments', course_id=course.pk)


@login_required
@require_POST
def complete_course_enrollment(request, course_id, enrollment_id):
    course = get_object_or_404(Course, pk=course_id)
    if not _can_manage_course_assignments(request.user, course):
        raise PermissionDenied
    enrollment = get_object_or_404(
        Enrollment,
        pk=enrollment_id,
        course=course,
    )
    if enrollment.status != Enrollment.Status.COMPLETED:
        enrollment.status = Enrollment.Status.COMPLETED
        enrollment.save(update_fields=['status'])
        messages.success(
            request,
            f'Marked {enrollment.student.user.get_full_name() or enrollment.student.user.username} as completed.',
        )
    return redirect('course_assignments', course_id=course.pk)


def register(request):
    if request.user.is_authenticated:
        return redirect('student_dashboard')
    form = StudentRegistrationForm(
        request.POST if request.method == 'POST' else None,
        request.FILES if request.method == 'POST' else None,
    )
    if request.method == 'POST' and form.is_valid():
        try:
            user = form.save()
        except ImageStorageError as error:
            form.add_error('profile_picture', str(error))
        else:
            try:
                send_signup_verification(request, user)
            except (OSError, smtplib.SMTPException, ValueError):
                logger.exception('Could not send a student account verification email.')
                user.delete()
                form.add_error(
                    None,
                    'We could not send your verification email. Please try again later.',
                )
            else:
                send_account_activity_notification(user, 'signup')
                messages.success(
                    request,
                    'Your account was created. Check your email to verify it before logging in.',
                )
                return redirect('login')
    return render(
        request,
        'portal/register.html',
        {'form': form, 'page_title': 'Create Student Account'},
    )


@login_required
def logout_view(request):
    if request.method != 'POST':
        return redirect('home')
    logout(request)
    messages.success(request, 'You have been signed out.')
    return redirect('home')


@require_POST
def newsletter_subscribe(request):
    form = NewsletterSubscriptionForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Enter a valid email address to subscribe.')
        return redirect('home')

    subscription, created = NewsletterSubscription.objects.get_or_create(
        email=form.cleaned_data['email'].lower(),
        defaults={'is_active': True},
    )
    if not created and not subscription.is_active:
        subscription.is_active = True
        subscription.save(update_fields=['is_active'])
    messages.success(request, 'You are subscribed to LokiSpace hellfire dispatches.')
    return redirect('home')


@login_required
def subscription_manage(request):
    subscription = PortalSubscription.objects.filter(user=request.user).first()
    return render(
        request,
        'portal/subscription.html',
        {
            'subscription': subscription,
            'page_title': 'Membership subscription',
            'paystack_configured': is_paystack_configured(),
            'stripe_configured': is_stripe_configured(),
            'paystack_mode': paystack_mode(),
            'stripe_mode': stripe_mode(),
        },
    )


@login_required
@require_POST
def subscription_checkout(request):
    provider = request.POST.get('provider', '')
    if provider not in {
        SubscriptionCheckout.Provider.PAYSTACK,
        SubscriptionCheckout.Provider.STRIPE,
    }:
        messages.error(request, 'Choose Paystack or Stripe to continue.')
        return redirect('subscription_manage')

    existing = PortalSubscription.objects.filter(
        user=request.user,
        status=PortalSubscription.Status.ACTIVE,
    ).first()
    if existing:
        messages.info(request, 'You already have an active portal membership.')
        return redirect('subscription_manage')

    if not (request.user.email or '').strip():
        messages.error(
            request,
            'Add an email address to your account before starting checkout.',
        )
        return redirect('subscription_manage')

    checkout = SubscriptionCheckout.objects.create(
        user=request.user,
        provider=provider,
        reference=secrets.token_urlsafe(24),
    )
    try:
        if provider == SubscriptionCheckout.Provider.PAYSTACK:
            checkout_url = create_paystack_checkout(request, checkout)
        else:
            checkout_url = create_stripe_checkout(request, checkout)
    except (ValueError, RuntimeError, stripe.StripeError) as exc:
        checkout.status = SubscriptionCheckout.Status.FAILED
        checkout.save(update_fields=['status'])
        messages.error(request, str(exc))
        return redirect('subscription_manage')

    return redirect(checkout_url)


@login_required
def paystack_return(request):
    reference = (
        request.GET.get('reference') or request.GET.get('trxref') or ''
    ).strip()
    checkout = (
        SubscriptionCheckout.objects.filter(
            reference=reference,
            user=request.user,
            provider=SubscriptionCheckout.Provider.PAYSTACK,
        ).first()
        if reference
        else None
    )
    if checkout is None:
        messages.error(request, 'We could not find that Paystack checkout.')
        return redirect('subscription_manage')

    try:
        transaction = verify_paystack_transaction(reference)
    except (ValueError, RuntimeError) as exc:
        messages.error(request, str(exc))
        return redirect('subscription_manage')

    customer_data = transaction.get('customer')
    if not isinstance(customer_data, dict):
        customer_data = {}
    if not is_verified_paystack_transaction(
        transaction, checkout.reference, request.user.email
    ):
        checkout.status = SubscriptionCheckout.Status.FAILED
        checkout.save(update_fields=['status'])
        messages.error(request, 'Payment is not confirmed for this account.')
        return redirect('subscription_manage')

    activate_subscription(
        request.user,
        PortalSubscription.Provider.PAYSTACK,
        subscription_id=paystack_subscription_code(transaction),
        customer_id=(
            customer_data.get('customer_code', '')
            if isinstance(customer_data, dict)
            else ''
        ),
    )
    checkout.status = SubscriptionCheckout.Status.SUCCEEDED
    checkout.save(update_fields=['status'])
    messages.success(request, 'Your LokiSpace monthly membership is active.')
    return redirect('subscription_manage')


@login_required
def stripe_return(request):
    session_id = request.GET.get('session_id', '').strip()
    if not is_stripe_configured() or not session_id:
        messages.error(request, 'The Stripe checkout could not be verified.')
        return redirect('subscription_manage')

    stripe.api_key = settings.STRIPE_SECRET_KEY
    try:
        session = stripe.checkout.Session.retrieve(session_id)
    except stripe.StripeError:
        messages.error(request, 'Stripe could not verify this checkout session.')
        return redirect('subscription_manage')

    metadata = session.metadata or {}
    checkout_id = str(metadata.get('checkout_id', '')).strip()
    checkout = (
        SubscriptionCheckout.objects.filter(
            pk=int(checkout_id),
            provider_checkout_id=session.id,
            user=request.user,
            provider=SubscriptionCheckout.Provider.STRIPE,
        ).first()
        if checkout_id.isdigit()
        else None
    )
    if checkout is None:
        messages.error(request, 'This Stripe checkout does not belong to your account.')
        return redirect('subscription_manage')

    if (
        session.status != 'complete'
        or session.payment_status not in {'paid', 'no_payment_required'}
        or session.amount_total != settings.PORTAL_SUBSCRIPTION_AMOUNT_KOBO
        or str(session.currency or '').lower() != 'ngn'
    ):
        messages.info(request, 'Payment is still being confirmed by Stripe.')
        return redirect('subscription_manage')

    activate_subscription(
        request.user,
        PortalSubscription.Provider.STRIPE,
        subscription_id=external_object_id(session.subscription),
        customer_id=external_object_id(session.customer),
    )
    checkout.status = SubscriptionCheckout.Status.SUCCEEDED
    checkout.save(update_fields=['status'])
    messages.success(request, 'Your LokiSpace monthly membership is active.')
    return redirect('subscription_manage')


def _handle_paystack_subscription_create(data):
    subscription_code = paystack_subscription_code(data)
    if not subscription_code:
        return
    plan = data.get('plan')
    if (
        settings.PAYSTACK_PLAN_CODE
        and isinstance(plan, dict)
        and plan.get('plan_code')
        and plan.get('plan_code') != settings.PAYSTACK_PLAN_CODE
    ):
        return
    customer = data.get('customer')
    if not isinstance(customer, dict):
        customer = {}
    customer_code = str(customer.get('customer_code', '') or '').strip()
    customer_email = str(customer.get('email', '') or '').strip()
    subscription = None
    if customer_code:
        subscription = PortalSubscription.objects.filter(
            provider=PortalSubscription.Provider.PAYSTACK,
            provider_customer_id=customer_code,
        ).first()
    if subscription is None and customer_email:
        subscription = PortalSubscription.objects.filter(
            provider=PortalSubscription.Provider.PAYSTACK,
            user__email__iexact=customer_email,
        ).first()
    if subscription is None:
        return
    update_fields = ['provider_subscription_id']
    subscription.provider_subscription_id = subscription_code
    if customer_code and not subscription.provider_customer_id:
        subscription.provider_customer_id = customer_code
        update_fields.append('provider_customer_id')
    if data.get('status') == 'active' and subscription.status != PortalSubscription.Status.ACTIVE:
        subscription.status = PortalSubscription.Status.ACTIVE
        update_fields.append('status')
    subscription.save(update_fields=update_fields)


@csrf_exempt
@require_POST
def paystack_webhook(request):
    if not valid_paystack_signature(request):
        return JsonResponse({'detail': 'Invalid Paystack signature.'}, status=400)
    try:
        event = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'detail': 'Invalid JSON body.'}, status=400)

    data = event.get('data', {})
    event_name = event.get('event')
    if event_name == 'charge.success':
        if not isinstance(data, dict):
            return JsonResponse({'detail': 'Invalid Paystack event data.'}, status=400)
        course_payment = (
            CourseEnrollmentPayment.objects.filter(
                reference=data.get('reference'),
                provider=CourseEnrollmentPayment.Provider.PAYSTACK,
            )
            .select_related('student__user', 'course')
            .first()
        )
        if course_payment and is_verified_paystack_charge(
            data,
            course_payment.reference,
            course_payment.student.user.email,
            course_payment.amount_ngn * 100,
        ):
            _complete_course_payment(course_payment)
        else:
            checkout = SubscriptionCheckout.objects.filter(
                reference=data.get('reference'),
                provider=SubscriptionCheckout.Provider.PAYSTACK,
            ).select_related('user').first()
            customer = data.get('customer', {})
            if not isinstance(customer, dict):
                customer = {}
            if checkout and is_verified_paystack_transaction(
                data, checkout.reference, checkout.user.email
            ):
                activate_subscription(
                    checkout.user,
                    PortalSubscription.Provider.PAYSTACK,
                    subscription_id=paystack_subscription_code(data),
                    customer_id=customer.get('customer_code', ''),
                )
                checkout.status = SubscriptionCheckout.Status.SUCCEEDED
                checkout.save(update_fields=['status'])
    elif event_name == 'subscription.create':
        if not isinstance(data, dict):
            return JsonResponse({'detail': 'Invalid Paystack event data.'}, status=400)
        _handle_paystack_subscription_create(data)
    elif event_name in {'invoice.payment_failed', 'invoice.payment_success'}:
        if not isinstance(data, dict):
            return JsonResponse({'detail': 'Invalid Paystack event data.'}, status=400)
        subscription_code = paystack_subscription_code(data)
        status = (
            PortalSubscription.Status.PAST_DUE
            if event_name == 'invoice.payment_failed'
            else PortalSubscription.Status.ACTIVE
        )
        set_subscription_status_by_provider_id(
            PortalSubscription.Provider.PAYSTACK,
            subscription_code,
            status,
        )
    elif event_name == 'subscription.disable':
        if not isinstance(data, dict):
            return JsonResponse({'detail': 'Invalid Paystack event data.'}, status=400)
        subscription_code = paystack_subscription_code(data)
        set_subscription_status_by_provider_id(
            PortalSubscription.Provider.PAYSTACK,
            subscription_code,
            PortalSubscription.Status.CANCELED,
        )
    return HttpResponse(status=200)


@csrf_exempt
@require_POST
def stripe_webhook(request):
    if not settings.STRIPE_WEBHOOK_SECRET:
        return JsonResponse(
            {'detail': 'Stripe webhook secret is not configured.'},
            status=503,
        )
    try:
        event = stripe.Webhook.construct_event(
            request.body,
            request.headers.get('stripe-signature', ''),
            settings.STRIPE_WEBHOOK_SECRET,
        )
    except (ValueError, stripe.SignatureVerificationError):
        return JsonResponse({'detail': 'Invalid Stripe webhook signature.'}, status=400)

    if event.type == 'checkout.session.completed':
        session = event.data.object
        metadata = session.get('metadata') or {}
        payment_id = str(metadata.get('course_payment_id', '')).strip()
        course_payment = (
            CourseEnrollmentPayment.objects.filter(
                pk=int(payment_id),
                provider_checkout_id=session.get('id'),
                provider=CourseEnrollmentPayment.Provider.STRIPE,
            )
            .select_related('student__user', 'course')
            .first()
            if payment_id.isdigit()
            else None
        )
        if course_payment and (
            session.get('mode') == 'payment'
            and session.get('payment_status') == 'paid'
            and session.get('amount_total') == course_payment.amount_ngn * 100
            and str(session.get('currency') or '').lower() == 'ngn'
            and str(session.get('client_reference_id') or '')
            == str(course_payment.student.user_id)
        ):
            _complete_course_payment(course_payment)
        else:
            checkout_id = str(metadata.get('checkout_id', '')).strip()
            checkout = (
                SubscriptionCheckout.objects.filter(
                    pk=int(checkout_id),
                    provider_checkout_id=session.get('id'),
                    provider=SubscriptionCheckout.Provider.STRIPE,
                ).select_related('user').first()
                if checkout_id.isdigit()
                else None
            )
            if checkout and (
                session.get('payment_status') in {'paid', 'no_payment_required'}
                and session.get('amount_total') == settings.PORTAL_SUBSCRIPTION_AMOUNT_KOBO
                and str(session.get('currency') or '').lower() == 'ngn'
            ):
                activate_subscription(
                    checkout.user,
                    PortalSubscription.Provider.STRIPE,
                    subscription_id=external_object_id(session.get('subscription')),
                    customer_id=external_object_id(session.get('customer')),
                )
                checkout.status = SubscriptionCheckout.Status.SUCCEEDED
                checkout.save(update_fields=['status'])
    elif event.type == 'invoice.payment_failed':
        set_subscription_status_by_provider_id(
            PortalSubscription.Provider.STRIPE,
            stripe_invoice_subscription_id(event.data.object),
            PortalSubscription.Status.PAST_DUE,
        )
    elif event.type in {'invoice.paid', 'invoice.payment_succeeded'}:
        set_subscription_status_by_provider_id(
            PortalSubscription.Provider.STRIPE,
            stripe_invoice_subscription_id(event.data.object),
            PortalSubscription.Status.ACTIVE,
        )
    elif event.type == 'customer.subscription.deleted':
        provider_subscription = event.data.object
        set_subscription_status_by_provider_id(
            PortalSubscription.Provider.STRIPE,
            external_object_id(provider_subscription),
            PortalSubscription.Status.CANCELED,
        )
    elif event.type == 'customer.subscription.updated':
        provider_subscription = event.data.object
        status_map = {
            'active': PortalSubscription.Status.ACTIVE,
            'past_due': PortalSubscription.Status.PAST_DUE,
            'canceled': PortalSubscription.Status.CANCELED,
        }
        raw_status = provider_subscription.get('status')
        subscription_status = (
            status_map.get(raw_status) if isinstance(raw_status, str) else None
        )
        if subscription_status:
            set_subscription_status_by_provider_id(
                PortalSubscription.Provider.STRIPE,
                external_object_id(provider_subscription),
                subscription_status,
            )
    return HttpResponse(status=200)
