import hashlib
import hmac
import json
import re
import tempfile
from pathlib import Path
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from urllib.error import HTTPError, URLError

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core import mail
from django.test import TestCase, override_settings
from django.utils.datastructures import MultiValueDict
from django.utils.html import escape
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from .assignment_forms import AssignmentAnswerForm
from .models import (
    AssignmentSubmission,
    AssignmentSubmissionAttachment,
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
from .profile_storage import ProfilePictureStorage, VideoThumbnailStorage


def force_login_verified(client, user):
    client.force_login(user)
    session = client.session
    session['email_2fa_pending'] = False
    session.save()


class LearningResourceApiTests(APITestCase):
    def setUp(self):
        user_model = get_user_model()
        self.author = user_model.objects.create_user(
            username='author',
            password='test-password',
        )
        self.other_user = user_model.objects.create_user(
            username='other',
            password='test-password',
        )
        self.resource = LearningResource.objects.create(
            title='Django basics',
            category='Programming',
            description='An introduction to Django.',
            author=self.author,
        )

    def test_list_resources_is_public_and_ordered(self):
        response = self.client.get('/resources/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['title'], 'Django basics')

    def test_create_resource_requires_authentication(self):
        response = self.client.post(
            '/resources/',
            {
                'title': 'New resource',
                'category': 'Programming',
                'description': 'Resource description',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_authenticated_user_is_set_as_author_on_create(self):
        self.client.force_authenticate(user=self.other_user)
        response = self.client.post(
            '/resources/',
            {
                'title': 'New resource',
                'category': 'Programming',
                'description': 'Resource description',
                'author': self.author.pk,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['author'], self.other_user.pk)

    def test_only_author_can_update_or_delete_resource(self):
        self.client.force_authenticate(user=self.other_user)
        response = self.client.patch(
            f'/resources/{self.resource.pk}/',
            {'title': 'Changed title'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        response = self.client.delete(f'/resources/{self.resource.pk}/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_author_can_update_and_delete_resource(self):
        self.client.force_authenticate(user=self.author)
        response = self.client.patch(
            f'/resources/{self.resource.pk}/',
            {'title': 'Updated title'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.resource.refresh_from_db()
        self.assertEqual(self.resource.title, 'Updated title')

        response = self.client.delete(f'/resources/{self.resource.pk}/')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(
            LearningResource.objects.filter(pk=self.resource.pk).exists()
        )


class StudentPortalTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='student',
            password='CoursePass!882',
            first_name='Ada',
            last_name='Okafor',
            email='ada@example.com',
        )
        self.profile = StudentProfile.objects.create(
            user=self.user,
            phone='08012345678',
            gender=StudentProfile.Gender.FEMALE,
            legacy_registration_number='HIT-2026-001',
        )
        self.instructor = get_user_model().objects.create_user(
            username='instructor',
            first_name='Tunde',
            last_name='Adebayo',
        )
        self.course = Course.objects.create(
            code='PY101',
            title='Python Foundations',
            description='Learn Python programming fundamentals.',
            instructor=self.instructor,
            duration_weeks=8,
        )

    def test_homepage_uses_live_courses_and_counts(self):
        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Python Foundations')
        self.assertContains(response, 'Active Developer Quests')
        self.assertContains(response, 'LokiSpace')
        self.assertContains(
            response,
            '<html lang="en" data-theme="good">',
            html=False,
        )
        self.assertNotContains(response, 'class="theme-toggle"')
        self.assertContains(response, 'href="/settings/"')
        self.assertContains(
            response,
            '<meta property="og:title" content="LokiSpace | Creator, gaming, and learning community">',
            html=False,
        )
        self.assertContains(
            response,
            '<meta property="og:site_name" content="LokiSpace">',
            html=False,
        )

    def test_settings_page_contains_mode_control_and_profile_upload(self):
        anonymous_response = self.client.get('/settings/')
        self.assertEqual(anonymous_response.status_code, 200)
        self.assertContains(anonymous_response, 'class="theme-toggle settings-theme-toggle"')
        self.assertContains(anonymous_response, 'Current mode: Good Mode')
        for theme_name in (
            'Silver', 'Red', 'Korn', 'Knot', 'Hate', 'Blood', 'Nino',
            'Good Mode', 'Bad Mode', 'Mosh Mode', 'Loki',
        ):
            self.assertContains(anonymous_response, theme_name)
        self.assertContains(anonymous_response, 'data-theme-choice="loki"')
        self.assertContains(anonymous_response, 'loki-sigil-layer')
        self.assertContains(anonymous_response, 'Log in to upload a picture')

        force_login_verified(self.client, self.user)
        signed_in_response = self.client.get('/settings/')
        self.assertContains(signed_in_response, 'name="profile_picture"')
        self.assertContains(signed_in_response, 'name="return_to" value="settings"')

    def test_profile_pictures_are_public_on_home_and_pulse(self):
        PulsePost.objects.create(
            author=self.user,
            content='Show this author avatar.',
            tag='avatar',
        )
        self.profile.profile_picture.name = 'profiles/test-avatar.png'
        self.profile.save(update_fields=['profile_picture'])

        with self.settings(
            SUPABASE_MEDIA_ENABLED=True,
            SUPABASE_URL='https://storage.example',
            SUPABASE_SERVICE_ROLE_KEY='sb_secret_test',
            SUPABASE_PROFILE_BUCKET='profiles',
        ):
            expected_url = (
                'https://storage.example/storage/v1/object/public/'
                'profiles/profiles/test-avatar.png'
            )
            home_response = self.client.get('/')
            pulse_response = self.client.get('/pulse/')

        self.assertContains(home_response, expected_url)
        self.assertContains(pulse_response, expected_url)
        self.assertNotContains(home_response, 'Ada Okafor')
        self.assertNotContains(pulse_response, 'Ada Okafor')
        self.assertContains(home_response, '@student')
        self.assertContains(pulse_response, '@student')

    def test_starter_courses_are_loaded_by_migration(self):
        expected_codes = {'WEB101', 'PYT101', 'UIX101', 'DBA101', 'CYB101', 'DSA101'}

        self.assertTrue(
            expected_codes.issubset(
                set(Course.objects.values_list('code', flat=True))
            )
        )

    def test_homepage_shows_course_enrollment_activity(self):
        Enrollment.objects.create(
            student=self.profile,
            course=self.course,
            status=Enrollment.Status.ACTIVE,
        )

        response = self.client.get('/')

        self.assertContains(response, '1 initiate')

    def test_catalog_search_renders_matching_course(self):
        response = self.client.get('/courses/?q=python')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Python Foundations')

    def test_catalog_ajax_search_returns_course_data(self):
        response = self.client.get('/courses/?format=json&q=PY101')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['courses'][0]['code'], 'PY101')
        self.assertEqual(response.json()['courses'][0]['instructor'], 'Tunde Adebayo')

    def test_student_dashboard_requires_authentication(self):
        response = self.client.get('/dashboard/')

        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

    def test_staff_without_student_profile_is_redirected_to_admin(self):
        admin = get_user_model().objects.create_superuser(
            username='portaladmin',
            email='admin@example.com',
            password='AdminPass!882',
        )
        force_login_verified(self.client, admin)

        response = self.client.get('/dashboard/')

        self.assertRedirects(response, '/admin/')

    def test_account_without_student_profile_does_not_raise_404(self):
        profileless_user = get_user_model().objects.create_user(
            username='profileless',
            password='CoursePass!882',
        )
        force_login_verified(self.client, profileless_user)

        response = self.client.get('/dashboard/')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, '/')
        self.assertContains(
            self.client.get(response.url),
            'does not have a student profile',
        )

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_student_login_requires_email_code_before_dashboard(self):
        response = self.client.post(
            '/accounts/login/',
            {'username': 'student', 'password': 'CoursePass!882'},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, '/dashboard/')
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['ada@example.com'])

        response = self.client.get('/dashboard/')
        self.assertRedirects(
            response,
            '/accounts/verify-login/',
            fetch_redirect_response=False,
        )
        email_body = str(mail.outbox[0].body)
        codes = re.findall(r'\b\d{6}\b', email_body)
        self.assertEqual(len(codes), 1)
        code = codes[0]
        response = self.client.post('/accounts/verify-login/', {'code': code})
        self.assertRedirects(response, '/dashboard/', fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[1].to, ['ada@example.com'])
        self.assertEqual(mail.outbox[1].subject, 'LokiSpace account login alert')
        self.assertEqual(self.client.get('/dashboard/').status_code, 200)

        response = self.client.post('/accounts/logout/')
        self.assertRedirects(response, '/')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_authenticated_student_sees_enrollments(self):
        Enrollment.objects.create(
            student=self.profile,
            course=self.course,
            status=Enrollment.Status.ACTIVE,
        )
        force_login_verified(self.client, self.user)

        response = self.client.get('/dashboard/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Python Foundations')
        self.assertContains(response, 'Gender')
        self.assertContains(response, 'Female')
        self.assertNotContains(response, 'HIT-2026-001')

    def test_enrollment_requires_login_and_post(self):
        response = self.client.post(f'/courses/{self.course.pk}/enroll/')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

        force_login_verified(self.client, self.user)
        response = self.client.get(f'/courses/{self.course.pk}/enroll/')
        self.assertRedirects(response, '/courses/')
        self.assertFalse(Enrollment.objects.exists())

    @override_settings(PAYSTACK_SECRET_KEY='sk_test_course')
    @patch('resources_app.portal_views.create_paystack_course_checkout')
    @patch('resources_app.portal_views.verify_paystack_transaction')
    def test_course_enrollment_waits_for_verified_payment(
        self,
        verify_payment,
        create_checkout,
    ):
        create_checkout.return_value = 'https://checkout.paystack.com/course'
        force_login_verified(self.client, self.user)

        response = self.client.post(
            f'/courses/{self.course.pk}/enroll/',
            {'provider': CourseEnrollmentPayment.Provider.PAYSTACK},
        )
        self.assertRedirects(
            response,
            'https://checkout.paystack.com/course',
            fetch_redirect_response=False,
        )
        checkout = CourseEnrollmentPayment.objects.get()
        self.assertEqual(checkout.amount_ngn, 5000)
        self.assertEqual(checkout.status, CourseEnrollmentPayment.Status.PENDING)
        self.assertFalse(Enrollment.objects.exists())

        verify_payment.return_value = {
            'reference': checkout.reference,
            'status': 'success',
            'amount': 500_000,
            'currency': 'NGN',
            'customer': {'email': self.user.email},
        }
        response = self.client.get(
            '/courses/paystack/return/',
            {'reference': checkout.reference},
        )
        self.assertRedirects(
            response,
            f'/courses/{self.course.pk}/assignments/',
        )

        enrollment = Enrollment.objects.get(student=self.profile, course=self.course)
        self.assertEqual(enrollment.status, Enrollment.Status.ACTIVE)
        self.assertEqual(Enrollment.objects.filter(student=self.profile).count(), 1)
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, CourseEnrollmentPayment.Status.SUCCEEDED)

    @override_settings(PAYSTACK_SECRET_KEY='sk_test_course', PAYSTACK_PLAN_CODE='')
    @patch('resources_app.payments.urlopen')
    def test_paystack_course_checkout_is_one_time_and_uses_course_fee(
        self,
        mock_urlopen,
    ):
        force_login_verified(self.client, self.user)
        mock_urlopen.return_value.__enter__.return_value = BytesIO(
            json.dumps(
                {
                    'status': True,
                    'data': {
                        'authorization_url': 'https://checkout.paystack.com/course',
                        'access_code': 'access-course',
                    },
                }
            ).encode()
        )

        response = self.client.post(
            f'/courses/{self.course.pk}/enroll/',
            {'provider': CourseEnrollmentPayment.Provider.PAYSTACK},
        )

        self.assertRedirects(
            response,
            'https://checkout.paystack.com/course',
            fetch_redirect_response=False,
        )
        api_request = mock_urlopen.call_args.args[0]
        payload = json.loads(api_request.data)
        self.assertEqual(payload['amount'], 500_000)
        self.assertEqual(payload['currency'], 'NGN')
        self.assertNotIn('plan', payload)
        checkout = CourseEnrollmentPayment.objects.get()
        self.assertEqual(
            checkout.checkout_url,
            'https://checkout.paystack.com/course',
        )
        self.assertFalse(Enrollment.objects.exists())

    @override_settings(
        STRIPE_SECRET_KEY='sk_test_course',
        STRIPE_WEBHOOK_SECRET='whsec_course',
    )
    @patch('resources_app.payments.stripe.checkout.Session.create')
    def test_stripe_course_checkout_uses_one_time_course_fee(self, create_session):
        force_login_verified(self.client, self.user)
        create_session.return_value = SimpleNamespace(
            id='cs_course_checkout',
            url='https://checkout.stripe.com/course',
        )

        response = self.client.post(
            f'/courses/{self.course.pk}/enroll/',
            {'provider': CourseEnrollmentPayment.Provider.STRIPE},
        )

        self.assertRedirects(
            response,
            'https://checkout.stripe.com/course',
            fetch_redirect_response=False,
        )
        checkout_kwargs = create_session.call_args.kwargs
        self.assertEqual(checkout_kwargs['mode'], 'payment')
        line_item = checkout_kwargs['line_items'][0]
        self.assertEqual(line_item['price_data']['unit_amount'], 500_000)
        self.assertNotIn('recurring', line_item['price_data'])
        checkout = CourseEnrollmentPayment.objects.get()
        self.assertEqual(checkout.provider_checkout_id, 'cs_course_checkout')
        self.assertFalse(Enrollment.objects.exists())

    @override_settings(PAYSTACK_SECRET_KEY='sk_test_course')
    @patch('resources_app.portal_views.verify_paystack_transaction')
    def test_course_enrollment_rejects_mismatched_payment_amount(
        self,
        verify_payment,
    ):
        force_login_verified(self.client, self.user)
        checkout = CourseEnrollmentPayment.objects.create(
            student=self.profile,
            course=self.course,
            provider=CourseEnrollmentPayment.Provider.PAYSTACK,
            reference='course-payment-amount-check',
            amount_ngn=5000,
        )
        verify_payment.return_value = {
            'reference': checkout.reference,
            'status': 'success',
            'amount': 100,
            'currency': 'NGN',
            'customer': {'email': self.user.email},
        }

        response = self.client.get(
            '/courses/paystack/return/',
            {'reference': checkout.reference},
        )

        self.assertRedirects(response, '/courses/')
        self.assertFalse(Enrollment.objects.exists())
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, CourseEnrollmentPayment.Status.FAILED)

    @override_settings(
        STRIPE_SECRET_KEY='sk_test_course',
        STRIPE_WEBHOOK_SECRET='whsec_course',
    )
    @patch('resources_app.portal_views.stripe.checkout.Session.retrieve')
    def test_stripe_course_return_enrolls_only_after_confirmed_payment(
        self,
        retrieve_session,
    ):
        force_login_verified(self.client, self.user)
        checkout = CourseEnrollmentPayment.objects.create(
            student=self.profile,
            course=self.course,
            provider=CourseEnrollmentPayment.Provider.STRIPE,
            reference='stripe-course-reference',
            provider_checkout_id='cs_course_test',
            amount_ngn=5000,
        )
        session = Mock()
        session.id = 'cs_course_test'
        session.metadata = {'course_payment_id': str(checkout.pk)}
        session.status = 'complete'
        session.payment_status = 'paid'
        session.amount_total = 500_000
        session.currency = 'ngn'
        session.client_reference_id = str(self.user.pk)
        retrieve_session.return_value = session

        response = self.client.get(
            '/courses/stripe/return/',
            {'session_id': session.id},
        )

        self.assertRedirects(
            response,
            f'/courses/{self.course.pk}/assignments/',
        )
        self.assertTrue(
            Enrollment.objects.filter(
                student=self.profile,
                course=self.course,
                status=Enrollment.Status.ACTIVE,
            ).exists()
        )

    @override_settings(PAYSTACK_SECRET_KEY='sk_test_course_webhook')
    def test_paystack_course_webhook_confirms_enrollment(self):
        checkout = CourseEnrollmentPayment.objects.create(
            student=self.profile,
            course=self.course,
            provider=CourseEnrollmentPayment.Provider.PAYSTACK,
            reference='paystack-course-webhook',
            amount_ngn=5000,
        )
        payload = json.dumps(
            {
                'event': 'charge.success',
                'data': {
                    'reference': checkout.reference,
                    'status': 'success',
                    'amount': 500_000,
                    'currency': 'NGN',
                    'customer': {'email': self.user.email},
                },
            }
        ).encode()
        signature = hmac.new(
            b'sk_test_course_webhook',
            payload,
            hashlib.sha512,
        ).hexdigest()

        response = self.client.post(
            '/webhooks/paystack/',
            data=payload,
            content_type='application/json',
            HTTP_X_PAYSTACK_SIGNATURE=signature,
        )

        self.assertEqual(response.status_code, 200)
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, CourseEnrollmentPayment.Status.SUCCEEDED)
        self.assertTrue(
            Enrollment.objects.filter(
                student=self.profile,
                course=self.course,
                status=Enrollment.Status.ACTIVE,
            ).exists()
        )

    @override_settings(STRIPE_WEBHOOK_SECRET='whsec_course')
    @patch('resources_app.portal_views.stripe.Webhook.construct_event')
    def test_stripe_course_webhook_confirms_enrollment(self, construct_event):
        checkout = CourseEnrollmentPayment.objects.create(
            student=self.profile,
            course=self.course,
            provider=CourseEnrollmentPayment.Provider.STRIPE,
            reference='stripe-course-webhook',
            provider_checkout_id='cs_course_webhook',
            amount_ngn=5000,
        )
        construct_event.return_value = SimpleNamespace(
            type='checkout.session.completed',
            data=SimpleNamespace(
                object={
                    'id': checkout.provider_checkout_id,
                    'mode': 'payment',
                    'payment_status': 'paid',
                    'amount_total': 500_000,
                    'currency': 'ngn',
                    'client_reference_id': str(self.user.pk),
                    'metadata': {'course_payment_id': str(checkout.pk)},
                }
            ),
        )

        response = self.client.post(
            '/webhooks/stripe/',
            data=b'{}',
            content_type='application/json',
            HTTP_STRIPE_SIGNATURE='test-signature',
        )

        self.assertEqual(response.status_code, 200)
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, CourseEnrollmentPayment.Status.SUCCEEDED)
        self.assertTrue(
            Enrollment.objects.filter(
                student=self.profile,
                course=self.course,
                status=Enrollment.Status.ACTIVE,
            ).exists()
        )

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_student_registration_sends_verification_email(self):
        response = self.client.post(
            '/register/',
            {
                'username': 'newstudent',
                'first_name': 'New',
                'last_name': 'Student',
                'email': 'new@example.com',
                'phone': '08098765432',
                'gender': StudentProfile.Gender.NON_BINARY,
                'password1': 'SafeCoursePass!882',
                'password2': 'SafeCoursePass!882',
            },
        )

        self.assertRedirects(response, '/accounts/login/')
        created_user = get_user_model().objects.get(username='newstudent')
        self.assertFalse(created_user.is_active)
        self.assertTrue(
            StudentProfile.objects.filter(
                user=created_user,
                gender=StudentProfile.Gender.NON_BINARY,
                legacy_registration_number__isnull=True,
            ).exists()
        )
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[0].to, ['new@example.com'])
        self.assertEqual(mail.outbox[1].to, ['new@example.com'])
        self.assertEqual(mail.outbox[1].subject, 'LokiSpace account signup alert')
        self.assertIn('A signup to your LokiSpace account', mail.outbox[1].body)

        email_body = str(mail.outbox[0].body)
        verification_urls = re.findall(r'http://testserver\S+', email_body)
        self.assertEqual(len(verification_urls), 1)
        verification_url = verification_urls[0]
        response = self.client.get(verification_url)
        self.assertRedirects(response, '/accounts/login/')
        created_user.refresh_from_db()
        self.assertTrue(created_user.is_active)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_registration_saves_uploaded_profile_picture(self):
        image_data = BytesIO()
        Image.new('RGB', (1, 1), color='red').save(image_data, format='PNG')
        image = SimpleUploadedFile(
            'avatar.png',
            image_data.getvalue(),
            content_type='image/png',
        )

        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(
                SUPABASE_MEDIA_ENABLED=False,
                DEBUG=True,
                MEDIA_ROOT=media_root,
            ):
                response = self.client.post(
                    '/register/',
                    {
                        'username': 'photostudent',
                        'first_name': 'Photo',
                        'last_name': 'Student',
                        'email': 'photo@example.com',
                        'phone': '08098765432',
                        'gender': StudentProfile.Gender.NON_BINARY,
                        'password1': 'SafeCoursePass!882',
                        'password2': 'SafeCoursePass!882',
                        'profile_picture': image,
                    },
                )

                self.assertRedirects(response, '/accounts/login/')
                profile = StudentProfile.objects.get(
                    user__username='photostudent',
                )
                self.assertNotEqual(
                    profile.profile_picture.name,
                    'profiles/default.png',
                )
                self.assertTrue(
                    (Path(media_root) / profile.profile_picture.name).is_file()
                )

    def test_student_can_update_and_see_profile_picture(self):
        image_data = BytesIO()
        Image.new('RGB', (1, 1), color='blue').save(image_data, format='PNG')
        image = SimpleUploadedFile(
            'avatar.png',
            image_data.getvalue(),
            content_type='image/png',
        )
        force_login_verified(self.client, self.user)

        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(
                SUPABASE_MEDIA_ENABLED=False,
                DEBUG=True,
                MEDIA_ROOT=media_root,
            ):
                response = self.client.post(
                    '/dashboard/profile-picture/',
                    {'profile_picture': image},
                )
                self.assertRedirects(response, '/dashboard/')

                self.profile.refresh_from_db()
                self.assertNotEqual(
                    self.profile.profile_picture.name,
                    'profiles/default.png',
                )
                response = self.client.get('/dashboard/')
                self.assertContains(response, self.profile.profile_picture.name)

    def test_profile_picture_upload_can_return_to_settings(self):
        image_data = BytesIO()
        Image.new('RGB', (1, 1), color='blue').save(image_data, format='PNG')
        image = SimpleUploadedFile(
            'settings-avatar.png',
            image_data.getvalue(),
            content_type='image/png',
        )
        force_login_verified(self.client, self.user)

        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(
                SUPABASE_MEDIA_ENABLED=False,
                DEBUG=True,
                MEDIA_ROOT=media_root,
            ):
                response = self.client.post(
                    '/dashboard/profile-picture/',
                    {'profile_picture': image, 'return_to': 'settings'},
                )
                self.assertRedirects(response, '/settings/')

    @patch(
        'resources_app.profile_storage.urlopen',
        side_effect=URLError('storage unavailable'),
    )
    def test_signup_reports_profile_storage_failure(self, _urlopen):
        image_data = BytesIO()
        Image.new('RGB', (1, 1), color='green').save(image_data, format='PNG')
        image = SimpleUploadedFile(
            'avatar.png',
            image_data.getvalue(),
            content_type='image/png',
        )

        with self.settings(
            SUPABASE_MEDIA_ENABLED=True,
            SUPABASE_URL='https://storage.example',
            SUPABASE_SERVICE_ROLE_KEY='test-service-role-key',
            SUPABASE_PROFILE_BUCKET='profiles',
            DEBUG=False,
        ):
            response = self.client.post(
                '/register/',
                {
                    'username': 'storagefailure',
                    'first_name': 'Storage',
                    'last_name': 'Failure',
                    'email': 'storagefailure@example.com',
                    'phone': '08098765432',
                    'gender': StudentProfile.Gender.NON_BINARY,
                    'password1': 'SafeCoursePass!882',
                    'password2': 'SafeCoursePass!882',
                    'profile_picture': image,
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'could not prepare image storage')
        self.assertFalse(
            get_user_model().objects.filter(username='storagefailure').exists()
        )
        _urlopen.assert_called_once()

    @patch('resources_app.profile_storage.urlopen')
    def test_profile_picture_creates_public_bucket_and_uses_public_url(
        self,
        _urlopen,
    ):
        _urlopen.side_effect = [
            HTTPError(
                'https://storage.example/storage/v1/bucket/profiles',
                404,
                'Not Found',
                None,
                None,
            ),
            MagicMock(),
            MagicMock(),
        ]
        image_data = BytesIO()
        Image.new('RGB', (1, 1), color='yellow').save(image_data, format='PNG')
        image = SimpleUploadedFile(
            'avatar.png',
            image_data.getvalue(),
            content_type='image/png',
        )
        storage = ProfilePictureStorage()

        with self.settings(
            SUPABASE_MEDIA_ENABLED=True,
            SUPABASE_URL='https://storage.example',
            SUPABASE_SERVICE_ROLE_KEY='sb_secret_test',
            SUPABASE_PROFILE_BUCKET='profiles',
            DEBUG=False,
        ):
            stored_name = storage.save('profiles/avatar.png', image)
            public_url = storage.url(stored_name)

        self.assertTrue(stored_name.startswith('profiles/'))
        self.assertIn(
            '/storage/v1/object/public/profiles/',
            public_url,
        )
        self.assertIn(stored_name, public_url)
        self.assertEqual(_urlopen.call_count, 3)
        create_request = _urlopen.call_args_list[1].args[0]
        self.assertEqual(create_request.get_method(), 'POST')
        self.assertEqual(create_request.full_url, 'https://storage.example/storage/v1/bucket')
        self.assertEqual(
            json.loads(create_request.data),
            {
                'id': 'profiles',
                'name': 'profiles',
                'public': True,
                'fileSizeLimit': 5 * 1024 * 1024,
                'allowedMimeTypes': ['image/jpeg', 'image/png', 'image/webp'],
            },
        )
        upload_request = _urlopen.call_args_list[2].args[0]
        self.assertEqual(upload_request.get_method(), 'POST')
        self.assertEqual(upload_request.get_header('Content-type'), 'image/png')

    @patch('resources_app.profile_storage.urlopen')
    def test_existing_profile_bucket_is_made_public(self, _urlopen):
        private_bucket = MagicMock()
        private_bucket.__enter__.return_value.read.return_value = (
            b'{"id":"profiles","public":false}'
        )
        _urlopen.side_effect = [
            private_bucket,
            MagicMock(),
            MagicMock(),
        ]
        image_data = BytesIO()
        Image.new('RGB', (1, 1), color='pink').save(image_data, format='PNG')
        image = SimpleUploadedFile(
            'avatar.png',
            image_data.getvalue(),
            content_type='image/png',
        )

        with self.settings(
            SUPABASE_MEDIA_ENABLED=True,
            SUPABASE_URL='https://storage.example',
            SUPABASE_SERVICE_ROLE_KEY='sb_secret_test',
            SUPABASE_PROFILE_BUCKET='profiles',
            DEBUG=False,
        ):
            ProfilePictureStorage().save('profiles/avatar.png', image)

        requests = [call.args[0] for call in _urlopen.call_args_list]
        self.assertEqual(
            [request.get_method() for request in requests],
            ['GET', 'PUT', 'POST'],
        )
        self.assertEqual(
            requests[1].full_url,
            'https://storage.example/storage/v1/bucket/profiles',
        )
        self.assertEqual(json.loads(requests[1].data), {'public': True})

    @patch('resources_app.profile_storage.urlopen')
    def test_profile_picture_storage_reads_from_authenticated_object_endpoint(
        self,
        _urlopen,
    ):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'private-image'
        _urlopen.return_value = response
        storage = ProfilePictureStorage()

        with self.settings(
            SUPABASE_MEDIA_ENABLED=True,
            SUPABASE_URL='https://storage.example',
            SUPABASE_SERVICE_ROLE_KEY='sb_secret_test',
            SUPABASE_PROFILE_BUCKET='profiles',
        ):
            picture = storage.open('profiles/avatar.png')

        self.assertEqual(picture.read(), b'private-image')
        request = _urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url,
            'https://storage.example/storage/v1/object/'
            'profiles/profiles/avatar.png',
        )
        self.assertEqual(request.get_header('Apikey'), 'sb_secret_test')

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_login_code_rejects_incorrect_code(self):
        self.client.post(
            '/accounts/login/',
            {'username': 'student', 'password': 'CoursePass!882'},
        )

        response = self.client.post('/accounts/verify-login/', {'code': 'not-a-code'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'verification code is incorrect')
        self.assertTrue(self.client.session['email_2fa_pending'])
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_too_many_incorrect_login_codes_signs_user_out(self):
        self.client.post(
            '/accounts/login/',
            {'username': 'student', 'password': 'CoursePass!882'},
        )

        for _ in range(4):
            self.client.post(
                '/accounts/verify-login/',
                {'code': 'not-a-code'},
            )
        response = self.client.post(
            '/accounts/verify-login/',
            {'code': 'not-a-code'},
        )

        self.assertRedirects(response, '/accounts/login/')
        self.assertNotIn('_auth_user_id', self.client.session)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    @patch(
        'resources_app.email_auth.send_mail',
        side_effect=OSError('SMTP unavailable'),
    )
    def test_registration_reports_email_failure_without_leaving_account(self, _send_mail):
        response = self.client.post(
            '/register/',
            {
                'username': 'mailfailure',
                'first_name': 'Mail',
                'last_name': 'Failure',
                'email': 'mailfailure@example.com',
                'phone': '08098765432',
                'gender': StudentProfile.Gender.MALE,
                'password1': 'SafeCoursePass!882',
                'password2': 'SafeCoursePass!882',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'could not send your verification email')
        self.assertFalse(
            get_user_model().objects.filter(username='mailfailure').exists()
        )
        self.assertFalse(
            StudentProfile.objects.filter(
                user__username='mailfailure',
            ).exists()
        )
        _send_mail.assert_called_once()

    def test_registration_rejects_invalid_gender(self):
        response = self.client.post(
            '/register/',
            {
                'username': 'duplicate',
                'first_name': 'New',
                'last_name': 'Student',
                'email': 'new@example.com',
                'phone': '08098765432',
                'gender': 'invalid',
                'password1': 'SafeCoursePass!882',
                'password2': 'SafeCoursePass!882',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Select a valid choice')
        self.assertFalse(get_user_model().objects.filter(username='duplicate').exists())


class InstructorApplicationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='prospectiveteacher',
            email='teacher@example.com',
            password='TeacherPass!882',
        )
        StudentProfile.objects.create(
            user=self.user,
            phone='08012345678',
            gender=StudentProfile.Gender.PREFER_NOT_TO_SAY,
        )
        self.course = Course.objects.create(
            code='TEA101',
            title='Teaching Course',
            description='Course used to test verified instructor access.',
        )

    def test_application_requires_login(self):
        response = self.client.get('/teach/apply/')

        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

    def test_admin_approval_is_required_before_teacher_can_manage_courses(self):
        force_login_verified(self.client, self.user)
        response = self.client.post(
            '/teach/apply/',
            {
                'qualifications': 'BSc Education',
                'experience': 'Five years teaching programming.',
                'motivation': 'I want to teach Python.',
                'credential_url': 'https://example.com/credentials',
            },
        )
        self.assertRedirects(response, '/teach/apply/')
        application = InstructorApplication.objects.get(user=self.user)
        self.assertEqual(
            application.status,
            InstructorApplication.Status.PENDING,
        )
        self.course.instructor = self.user
        self.course.save(update_fields=['instructor'])

        response = self.client.get(
            f'/courses/{self.course.pk}/assignments/'
        )
        self.assertEqual(response.status_code, 403)

        admin_user = get_user_model().objects.create_superuser(
            username='teacheradmin',
            email='teacheradmin@example.com',
            password='AdminPass!882',
        )
        force_login_verified(self.client, admin_user)
        response = self.client.get('/admin/resources_app/course/add/')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'prospectiveteacher')
        response = self.client.post(
            '/admin/resources_app/instructorapplication/',
            {
                'action': 'approve_applications',
                '_selected_action': [str(application.pk)],
                'index': '0',
            },
        )
        self.assertEqual(response.status_code, 302)
        application.refresh_from_db()
        self.assertEqual(
            application.status,
            InstructorApplication.Status.APPROVED,
        )
        self.assertEqual(application.reviewed_by, admin_user)
        self.assertIsNotNone(application.reviewed_at)
        response = self.client.get('/admin/resources_app/course/add/')
        self.assertContains(response, 'prospectiveteacher')

        force_login_verified(self.client, self.user)
        response = self.client.get(
            f'/courses/{self.course.pk}/assignments/'
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Create an assignment')

        force_login_verified(self.client, admin_user)
        response = self.client.post(
            '/admin/resources_app/instructorapplication/',
            {
                'action': 'reject_applications',
                '_selected_action': [str(application.pk)],
                'index': '0',
            },
        )
        self.assertEqual(response.status_code, 302)
        application.refresh_from_db()
        self.assertEqual(
            application.status,
            InstructorApplication.Status.REJECTED,
        )
        self.course.refresh_from_db()
        self.assertIsNone(self.course.instructor_id)

        force_login_verified(self.client, self.user)
        response = self.client.get(
            f'/courses/{self.course.pk}/assignments/'
        )
        self.assertEqual(response.status_code, 403)


class CourseAssignmentTests(TestCase):
    def setUp(self):
        self.student = get_user_model().objects.create_user(
            username='assignmentstudent',
            email='assignmentstudent@example.com',
            password='StudentPass!882',
        )
        self.profile = StudentProfile.objects.create(
            user=self.student,
            phone='08012340000',
            gender=StudentProfile.Gender.FEMALE,
        )
        self.instructor = get_user_model().objects.create_user(
            username='assignmentinstructor',
            email='instructor@example.com',
            password='InstructorPass!882',
        )
        InstructorApplication.objects.create(
            user=self.instructor,
            qualifications='BSc Education',
            experience='Five years teaching.',
            motivation='I want to teach.',
            status=InstructorApplication.Status.APPROVED,
        )
        self.course = Course.objects.create(
            code='ASG101',
            title='Assignment Course',
            description='Course used to test assignment work.',
            instructor=self.instructor,
        )
        self.assignment = CourseAssignment.objects.create(
            course=self.course,
            title='First task',
            instructions='Explain the topic in your own words.',
            created_by=self.instructor,
        )
        Enrollment.objects.create(
            student=self.profile,
            course=self.course,
            status=Enrollment.Status.ACTIVE,
        )

    def test_enrolled_student_can_view_and_submit_assignment_answer(self):
        force_login_verified(self.client, self.student)

        response = self.client.get(
            f'/courses/{self.course.pk}/assignments/'
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'First task')
        self.assertContains(response, 'Submit answer')

        response = self.client.post(
            f'/courses/{self.course.pk}/assignments/{self.assignment.pk}/submit/',
            {'answer': 'My first assignment answer.'},
        )
        self.assertRedirects(
            response,
            f'/courses/{self.course.pk}/assignments/',
            fetch_redirect_response=False,
        )
        submission = AssignmentSubmission.objects.get(
            assignment=self.assignment,
            student=self.profile,
        )
        self.assertEqual(submission.answer, 'My first assignment answer.')
        self.assertEqual(
            submission.status,
            AssignmentSubmission.Status.SUBMITTED,
        )

    def test_resubmitting_answer_clears_old_grade_and_feedback(self):
        submission = AssignmentSubmission.objects.create(
            assignment=self.assignment,
            student=self.profile,
            answer='First version',
            status=AssignmentSubmission.Status.GRADED,
            grade='85.00',
            feedback='Good work.',
            graded_by=self.instructor,
        )
        force_login_verified(self.client, self.student)

        self.client.post(
            f'/courses/{self.course.pk}/assignments/{self.assignment.pk}/submit/',
            {'answer': 'Updated answer'},
        )

        submission.refresh_from_db()
        self.assertEqual(submission.answer, 'Updated answer')
        self.assertEqual(
            submission.status,
            AssignmentSubmission.Status.SUBMITTED,
        )
        self.assertIsNone(submission.grade)
        self.assertEqual(submission.feedback, '')
        self.assertIsNone(submission.graded_by)

    def test_student_can_attach_and_download_submission_file(self):
        force_login_verified(self.client, self.student)
        response = self.client.post(
            f'/courses/{self.course.pk}/assignments/{self.assignment.pk}/submit/',
            {
                'answer': 'My answer with a document.',
                'attachments': [
                    SimpleUploadedFile(
                        '..\\answer.pdf',
                        b'%PDF-1.7 sample answer',
                        content_type='application/pdf',
                    ),
                ],
            },
        )
        self.assertRedirects(
            response,
            f'/courses/{self.course.pk}/assignments/',
            fetch_redirect_response=False,
        )
        submission = AssignmentSubmission.objects.get(
            assignment=self.assignment,
            student=self.profile,
        )
        attachment = submission.attachments.get()
        self.assertEqual(attachment.file_name, 'answer.pdf')
        self.assertEqual(attachment.file_data, b'%PDF-1.7 sample answer')

        response = self.client.get(
            f'/courses/{self.course.pk}/assignments/{self.assignment.pk}'
            f'/submissions/{submission.pk}/files/{attachment.pk}/'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), attachment.file_data)
        self.assertIn('attachment;', response['Content-Disposition'])
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')

    def test_other_enrolled_student_cannot_download_submission_file(self):
        submission = AssignmentSubmission.objects.create(
            assignment=self.assignment,
            student=self.profile,
            answer='Private answer',
        )
        attachment = AssignmentSubmissionAttachment.objects.create(
            submission=submission,
            file_name='answer.pdf',
            file_size=4,
            file_data=b'data',
        )
        other_user = get_user_model().objects.create_user(
            username='otherstudent',
            password='StudentPass!882',
        )
        other_profile = StudentProfile.objects.create(
            user=other_user,
            phone='08012340002',
            gender=StudentProfile.Gender.MALE,
        )
        Enrollment.objects.create(student=other_profile, course=self.course)
        force_login_verified(self.client, other_user)

        response = self.client.get(
            f'/courses/{self.course.pk}/assignments/{self.assignment.pk}'
            f'/submissions/{submission.pk}/files/{attachment.pk}/'
        )
        self.assertEqual(response.status_code, 403)

    def test_answer_form_rejects_unsupported_and_oversized_attachments(self):
        unsupported_form = AssignmentAnswerForm(
            data={'answer': 'Answer'},
            files=MultiValueDict(
                {
                    'attachments': [
                        SimpleUploadedFile('script.exe', b'not executable')
                    ]
                }
            ),
        )
        self.assertFalse(unsupported_form.is_valid())
        self.assertIn('Unsupported file type', str(unsupported_form.errors))

        oversized_form = AssignmentAnswerForm(
            data={'answer': 'Answer'},
            files=MultiValueDict(
                {
                    'attachments': [
                        SimpleUploadedFile(
                            'large.pdf',
                            b'x' * (4 * 1024 * 1024 + 1),
                        )
                    ]
                }
            ),
        )
        self.assertFalse(oversized_form.is_valid())
        self.assertIn('4 MB or smaller', str(oversized_form.errors))

    def test_answer_form_enforces_file_count_and_combined_size_limits(self):
        too_many_files_form = AssignmentAnswerForm(
            data={'answer': 'Answer'},
            files=MultiValueDict(
                {
                    'attachments': [
                        SimpleUploadedFile(f'{index}.txt', b'x')
                        for index in range(6)
                    ]
                }
            ),
        )
        self.assertFalse(too_many_files_form.is_valid())
        self.assertIn('no more than 5 files', str(too_many_files_form.errors))

        too_large_total_form = AssignmentAnswerForm(
            data={'answer': 'Answer'},
            files=MultiValueDict(
                {
                    'attachments': [
                        SimpleUploadedFile('first.pdf', b'x' * (2 * 1024 * 1024)),
                        SimpleUploadedFile('second.pdf', b'x' * (2 * 1024 * 1024 + 1)),
                    ]
                }
            ),
        )
        self.assertFalse(too_large_total_form.is_valid())
        self.assertIn('total 4 MB or less', str(too_large_total_form.errors))

    def test_updating_submission_keeps_files_unless_replaced(self):
        submission = AssignmentSubmission.objects.create(
            assignment=self.assignment,
            student=self.profile,
            answer='First answer',
        )
        attachment = AssignmentSubmissionAttachment.objects.create(
            submission=submission,
            file_name='answer.pdf',
            file_size=4,
            file_data=b'data',
        )
        force_login_verified(self.client, self.student)

        self.client.post(
            f'/courses/{self.course.pk}/assignments/{self.assignment.pk}/submit/',
            {'answer': 'Updated answer'},
        )
        self.assertTrue(
            AssignmentSubmissionAttachment.objects.filter(pk=attachment.pk).exists()
        )

        self.client.post(
            f'/courses/{self.course.pk}/assignments/{self.assignment.pk}/submit/',
            {
                'answer': 'Updated with replacement',
                'replace_attachments': 'on',
            },
        )
        self.assertFalse(
            AssignmentSubmissionAttachment.objects.filter(pk=attachment.pk).exists()
        )

    def test_unenrolled_student_cannot_view_or_submit_assignments(self):
        unenrolled_user = get_user_model().objects.create_user(
            username='notenrolled',
            password='StudentPass!882',
        )
        unenrolled_profile = StudentProfile.objects.create(
            user=unenrolled_user,
            phone='08012340001',
            gender=StudentProfile.Gender.MALE,
        )
        force_login_verified(self.client, unenrolled_user)

        response = self.client.get(
            f'/courses/{self.course.pk}/assignments/'
        )
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            f'/courses/{self.course.pk}/assignments/{self.assignment.pk}/submit/',
            {'answer': 'Unauthorized answer'},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            AssignmentSubmission.objects.filter(
                student=unenrolled_profile,
            ).exists()
        )

    def test_course_instructor_can_create_assignments_and_grade_answers(self):
        AssignmentSubmission.objects.create(
            assignment=self.assignment,
            student=self.profile,
            answer='Student response',
        )
        force_login_verified(self.client, self.instructor)

        response = self.client.get(
            f'/courses/{self.course.pk}/assignments/'
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Student response')
        self.assertContains(response, 'Create an assignment')

        response = self.client.post(
            f'/courses/{self.course.pk}/assignments/',
            {
                'title': 'Second task',
                'instructions': 'Write a short explanation.',
                'due_date': '2026-12-15',
            },
        )
        self.assertRedirects(
            response,
            f'/courses/{self.course.pk}/assignments/',
            fetch_redirect_response=False,
        )
        created_assignment = CourseAssignment.objects.get(title='Second task')
        self.assertEqual(created_assignment.created_by, self.instructor)
        self.assertEqual(created_assignment.due_date.isoformat(), '2026-12-15')

        submission = AssignmentSubmission.objects.get(
            assignment=self.assignment,
            student=self.profile,
        )
        attachment = AssignmentSubmissionAttachment.objects.create(
            submission=submission,
            file_name='answer.pdf',
            file_size=4,
            file_data=b'data',
        )
        response = self.client.get(
            f'/courses/{self.course.pk}/assignments/{self.assignment.pk}'
            f'/submissions/{submission.pk}/files/{attachment.pk}/'
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b''.join(response.streaming_content), b'data')

        response = self.client.post(
            f'/courses/{self.course.pk}/assignments/{self.assignment.pk}'
            f'/submissions/{submission.pk}/grade/',
            {'grade': '92.5', 'feedback': 'Clear and complete.'},
        )
        self.assertRedirects(
            response,
            f'/courses/{self.course.pk}/assignments/',
            fetch_redirect_response=False,
        )
        submission.refresh_from_db()
        self.assertEqual(submission.grade, 92.5)
        self.assertEqual(submission.feedback, 'Clear and complete.')
        self.assertEqual(
            submission.status,
            AssignmentSubmission.Status.GRADED,
        )
        self.assertEqual(submission.graded_by, self.instructor)
        self.assertIsNotNone(submission.graded_at)

    def test_other_instructor_cannot_manage_assignments(self):
        other_instructor = get_user_model().objects.create_user(
            username='otherinstructor',
            password='InstructorPass!882',
        )
        force_login_verified(self.client, other_instructor)

        response = self.client.get(
            f'/courses/{self.course.pk}/assignments/'
        )
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            f'/courses/{self.course.pk}/assignments/',
            {'title': 'Unauthorized', 'instructions': 'Should not be saved.'},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            CourseAssignment.objects.filter(title='Unauthorized').exists()
        )

    def test_staff_can_manage_assignments_without_a_student_profile(self):
        staff = get_user_model().objects.create_user(
            username='assignmentstaff',
            password='StaffPass!882',
            is_staff=True,
        )
        force_login_verified(self.client, staff)

        response = self.client.get(
            f'/courses/{self.course.pk}/assignments/'
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Create an assignment')

    def test_grade_must_be_within_zero_and_one_hundred(self):
        submission = AssignmentSubmission.objects.create(
            assignment=self.assignment,
            student=self.profile,
            answer='Student response',
        )
        force_login_verified(self.client, self.instructor)

        response = self.client.post(
            f'/courses/{self.course.pk}/assignments/{self.assignment.pk}'
            f'/submissions/{submission.pk}/grade/',
            {'grade': '101', 'feedback': 'Invalid score'},
        )

        self.assertRedirects(
            response,
            f'/courses/{self.course.pk}/assignments/',
            fetch_redirect_response=False,
        )
        submission.refresh_from_db()
        self.assertEqual(
            submission.status,
            AssignmentSubmission.Status.SUBMITTED,
        )
        self.assertIsNone(submission.grade)

    def test_student_dashboard_shows_course_progress_and_recent_pulses(self):
        PulsePost.objects.create(
            author=self.student,
            content='Finished my first quest module!',
            tag='learning',
        )
        force_login_verified(self.client, self.student)

        response = self.client.get('/dashboard/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '0/1 submitted')
        self.assertContains(response, '1 pending')
        self.assertContains(response, '1 assignment to submit')
        self.assertContains(response, 'Recent dispatches')
        self.assertContains(response, 'Finished my first quest module!')
        self.assertContains(response, 'Apply to teach on LokiSpace')

    def test_teacher_dashboard_shows_teaching_studio_with_pending_counts(self):
        StudentProfile.objects.create(
            user=self.instructor,
            phone='08099990000',
            gender=StudentProfile.Gender.MALE,
        )
        AssignmentSubmission.objects.create(
            assignment=self.assignment,
            student=self.profile,
            answer='Ready for review',
        )
        force_login_verified(self.client, self.instructor)

        response = self.client.get('/dashboard/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Teaching Studio')
        self.assertContains(response, 'Courses you teach')
        self.assertContains(response, '1 to grade')
        self.assertContains(response, '1 student')
        self.assertContains(response, '1 assignment')

    def test_teacher_can_view_roster_complete_enrollment_and_delete_assignment(self):
        enrollment = Enrollment.objects.get(
            student=self.profile,
            course=self.course,
        )
        force_login_verified(self.client, self.student)
        forbidden_complete = self.client.post(
            f'/courses/{self.course.pk}/enrollments/{enrollment.pk}/complete/'
        )
        self.assertEqual(forbidden_complete.status_code, 403)
        forbidden_delete = self.client.post(
            f'/courses/{self.course.pk}/assignments/{self.assignment.pk}/delete/'
        )
        self.assertEqual(forbidden_delete.status_code, 403)

        force_login_verified(self.client, self.instructor)
        page_response = self.client.get(
            f'/courses/{self.course.pk}/assignments/'
        )
        self.assertEqual(page_response.status_code, 200)
        self.assertContains(page_response, 'Enrolled students (1)')
        self.assertContains(page_response, 'Not yet submitted (1)')
        self.assertContains(page_response, 'Mark completed')

        complete_response = self.client.post(
            f'/courses/{self.course.pk}/enrollments/{enrollment.pk}/complete/'
        )
        self.assertRedirects(
            complete_response,
            f'/courses/{self.course.pk}/assignments/',
            fetch_redirect_response=False,
        )
        enrollment.refresh_from_db()
        self.assertEqual(enrollment.status, Enrollment.Status.COMPLETED)

        delete_response = self.client.post(
            f'/courses/{self.course.pk}/assignments/{self.assignment.pk}/delete/'
        )
        self.assertRedirects(
            delete_response,
            f'/courses/{self.course.pk}/assignments/',
            fetch_redirect_response=False,
        )
        self.assertFalse(
            CourseAssignment.objects.filter(pk=self.assignment.pk).exists()
        )


class SubscriptionAndGoogleAuthTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='member',
            email='member@example.com',
            password='MemberPass!882',
        )
        force_login_verified(self.client, self.user)

    def test_newsletter_signup_is_case_insensitive_and_idempotent(self):
        response = self.client.post(
            '/subscribe/newsletter/',
            {'email': ' Member@Example.com '},
        )
        self.assertRedirects(response, '/')
        response = self.client.post(
            '/subscribe/newsletter/',
            {'email': 'member@example.com'},
        )
        self.assertRedirects(response, '/')
        self.assertEqual(NewsletterSubscription.objects.count(), 1)
        self.assertEqual(
            NewsletterSubscription.objects.get().email,
            'member@example.com',
        )

    def test_invalid_newsletter_email_is_rejected(self):
        response = self.client.post(
            '/subscribe/newsletter/',
            {'email': 'not-an-email'},
        )

        self.assertRedirects(response, '/')
        self.assertEqual(NewsletterSubscription.objects.count(), 0)

    def test_membership_page_shows_monthly_price_and_provider_status(self):
        response = self.client.get('/membership/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '₦5000')
        self.assertContains(response, 'PAYSTACK_PLAN_CODE')
        self.assertContains(response, 'STRIPE_SECRET_KEY')

    @override_settings(
        PAYSTACK_SECRET_KEY='sk_live_paystack',
        PAYSTACK_PLAN_CODE='PLN_live',
        STRIPE_SECRET_KEY='sk_live_stripe',
        STRIPE_WEBHOOK_SECRET='whsec_live',
    )
    def test_membership_page_enables_both_live_payment_providers(self):
        response = self.client.get('/membership/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Subscribe with Paystack (Live)')
        self.assertContains(response, 'Subscribe with Stripe (Live)')
        self.assertContains(response, 'Live billing is enabled')
        self.assertNotContains(response, 'will not collect real payments')

    @override_settings(
        PAYSTACK_SECRET_KEY='  sk_test_paystack  ',
        PAYSTACK_PLAN_CODE='  PLN_test  ',
    )
    def test_paystack_test_checkout_accepts_copied_values_with_whitespace(self):
        response = self.client.get('/membership/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Subscribe with Paystack (Test)')

    @override_settings(
        STRIPE_SECRET_KEY='sk_live_stripe',
        STRIPE_WEBHOOK_SECRET='',
    )
    def test_stripe_checkout_stays_disabled_without_webhook_secret(self):
        response = self.client.get('/membership/')

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Subscribe with Stripe (Live)')
        self.assertContains(response, 'STRIPE_WEBHOOK_SECRET')

    def test_subscription_checkout_rejects_unknown_provider(self):
        response = self.client.post(
            '/membership/checkout/',
            {'provider': 'unknown'},
        )

        self.assertRedirects(response, '/membership/')
        self.assertEqual(SubscriptionCheckout.objects.count(), 0)

    @override_settings(STRIPE_SECRET_KEY='')
    def test_stripe_checkout_without_test_key_fails_clearly(self):
        response = self.client.post(
            '/membership/checkout/',
            {'provider': SubscriptionCheckout.Provider.STRIPE},
        )

        self.assertRedirects(response, '/membership/')
        checkout = SubscriptionCheckout.objects.get()
        self.assertEqual(checkout.status, SubscriptionCheckout.Status.FAILED)
        self.assertContains(self.client.get('/membership/'), 'STRIPE_SECRET_KEY')

    @override_settings(PAYSTACK_SECRET_KEY='', PAYSTACK_PLAN_CODE='')
    def test_paystack_checkout_without_configuration_fails_clearly(self):
        response = self.client.post(
            '/membership/checkout/',
            {'provider': SubscriptionCheckout.Provider.PAYSTACK},
        )

        self.assertRedirects(response, '/membership/')
        checkout = SubscriptionCheckout.objects.get()
        self.assertEqual(checkout.status, SubscriptionCheckout.Status.FAILED)
        self.assertContains(self.client.get('/membership/'), 'PAYSTACK_SECRET_KEY')

    @override_settings(
        PAYSTACK_SECRET_KEY='sk_test_paystack',
        PAYSTACK_PLAN_CODE='PLN_test',
    )
    @patch(
        'resources_app.payments.urlopen',
        side_effect=HTTPError(
            'https://api.paystack.co/transaction/initialize',
            400,
            'Bad Request',
            hdrs=None,
            fp=BytesIO(b'{"status":false,"message":"Plan not found"}'),
        ),
    )
    def test_paystack_checkout_explains_provider_plan_rejection(self, _urlopen):
        response = self.client.post(
            '/membership/checkout/',
            {'provider': SubscriptionCheckout.Provider.PAYSTACK},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, '/membership/')
        membership_page = self.client.get('/membership/')
        self.assertContains(membership_page, 'Paystack rejected the checkout details')
        self.assertContains(membership_page, 'Plan not found')
        self.assertContains(
            membership_page,
            'active monthly test plan from the same account',
        )

    @override_settings(
        PAYSTACK_SECRET_KEY='sk_test_paystack',
        PAYSTACK_PLAN_CODE='PLN_test',
    )
    @patch(
        'resources_app.payments.urlopen',
        side_effect=HTTPError(
            'https://api.paystack.co/transaction/initialize',
            403,
            'Forbidden',
            hdrs=None,
            fp=BytesIO(b''),
        ),
    )
    def test_paystack_checkout_explains_access_denied(self, _urlopen):
        self.client.post(
            '/membership/checkout/',
            {'provider': SubscriptionCheckout.Provider.PAYSTACK},
        )

        membership_page = self.client.get('/membership/')
        self.assertContains(membership_page, 'Paystack denied checkout access (HTTP 403)')
        self.assertContains(
            membership_page,
            'belong to the same Paystack account',
        )
        self.assertContains(membership_page, 'contact Paystack support')

    @override_settings(STRIPE_SECRET_KEY='sk_test_portal')
    @patch('resources_app.portal_views.create_stripe_checkout')
    def test_stripe_checkout_redirects_to_provider(self, create_checkout):
        create_checkout.return_value = 'https://checkout.stripe.com/test-session'

        response = self.client.post(
            '/membership/checkout/',
            {'provider': SubscriptionCheckout.Provider.STRIPE},
        )

        self.assertRedirects(
            response,
            'https://checkout.stripe.com/test-session',
            fetch_redirect_response=False,
        )
        self.assertEqual(create_checkout.call_count, 1)

    def test_google_sign_in_button_is_only_shown_when_credentials_exist(self):
        response = self.client.get('/accounts/login/')
        self.assertNotContains(response, 'Continue with Google')

        with override_settings(
            SOCIALACCOUNT_PROVIDERS={
                'google': {
                    'APP': {'client_id': 'test-client', 'secret': 'test-secret'}
                }
            }
        ):
            response = self.client.get('/accounts/login/')

        self.assertContains(response, 'Continue with Google')
        self.assertContains(response, '/accounts/google/login/')

    @override_settings(PAYSTACK_SECRET_KEY='sk_test_webhook')
    def test_paystack_webhook_activates_verified_matching_checkout(self):
        checkout = SubscriptionCheckout.objects.create(
            user=self.user,
            provider=SubscriptionCheckout.Provider.PAYSTACK,
            reference='paystack-test-reference',
        )
        payload = json.dumps(
            {
                'event': 'charge.success',
                'data': {
                    'reference': checkout.reference,
                    'status': 'success',
                    'amount': 500_000,
                    'currency': 'NGN',
                    'customer': {
                        'email': self.user.email,
                        'customer_code': 'CUS_test',
                    },
                    'subscription': {'subscription_code': 'SUB_test'},
                },
            }
        ).encode()
        signature = hmac.new(
            b'sk_test_webhook',
            payload,
            hashlib.sha512,
        ).hexdigest()

        response = self.client.post(
            '/webhooks/paystack/',
            data=payload,
            content_type='application/json',
            HTTP_X_PAYSTACK_SIGNATURE=signature,
        )

        self.assertEqual(response.status_code, 200)
        subscription = PortalSubscription.objects.get(user=self.user)
        self.assertEqual(subscription.status, PortalSubscription.Status.ACTIVE)
        self.assertEqual(subscription.provider_subscription_id, 'SUB_test')
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, SubscriptionCheckout.Status.SUCCEEDED)

    @override_settings(PAYSTACK_SECRET_KEY='sk_live_webhook')
    def test_paystack_webhook_accepts_live_signature(self):
        checkout = SubscriptionCheckout.objects.create(
            user=self.user,
            provider=SubscriptionCheckout.Provider.PAYSTACK,
            reference='paystack-live-reference',
        )
        payload = json.dumps(
            {
                'event': 'charge.success',
                'data': {
                    'reference': checkout.reference,
                    'status': 'success',
                    'amount': 500_000,
                    'currency': 'NGN',
                    'customer': {'email': self.user.email},
                    'subscription': {'subscription_code': 'SUB_live'},
                },
            }
        ).encode()
        signature = hmac.new(
            b'sk_live_webhook',
            payload,
            hashlib.sha512,
        ).hexdigest()

        response = self.client.post(
            '/webhooks/paystack/',
            data=payload,
            content_type='application/json',
            HTTP_X_PAYSTACK_SIGNATURE=signature,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            PortalSubscription.objects.get(user=self.user).provider_subscription_id,
            'SUB_live',
        )

    @override_settings(PAYSTACK_SECRET_KEY='sk_test_webhook')
    def test_paystack_webhook_rejects_invalid_signature(self):
        response = self.client.post(
            '/webhooks/paystack/',
            data=b'{"event":"charge.success","data":{}}',
            content_type='application/json',
            HTTP_X_PAYSTACK_SIGNATURE='invalid',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(PortalSubscription.objects.exists())

    @override_settings(
        PAYSTACK_SECRET_KEY='sk_test_paystack',
        PAYSTACK_PLAN_CODE='PLN_test',
    )
    @patch('resources_app.payments.urlopen')
    def test_paystack_checkout_sends_user_agent_and_amount_with_plan(self, mock_urlopen):
        mock_response = BytesIO(
            json.dumps(
                {
                    'status': True,
                    'data': {
                        'authorization_url': 'https://checkout.paystack.com/test123',
                        'access_code': 'acc_test123',
                    },
                }
            ).encode()
        )
        mock_urlopen.return_value.__enter__.return_value = mock_response

        response = self.client.post(
            '/membership/checkout/',
            {'provider': SubscriptionCheckout.Provider.PAYSTACK},
        )

        self.assertRedirects(
            response,
            'https://checkout.paystack.com/test123',
            fetch_redirect_response=False,
        )
        sent_request = mock_urlopen.call_args.args[0]
        headers = {k.lower(): v for k, v in sent_request.header_items()}
        self.assertEqual(headers.get('user-agent'), 'LokiSpace/1.0')
        self.assertEqual(headers.get('accept'), 'application/json')
        payload = json.loads(sent_request.data.decode())
        self.assertEqual(payload['amount'], 500_000)
        self.assertEqual(payload['plan'], 'PLN_test')
        self.assertEqual(payload['email'], self.user.email)
        checkout = SubscriptionCheckout.objects.get()
        self.assertEqual(checkout.provider_checkout_id, 'acc_test123')

    @override_settings(
        PAYSTACK_SECRET_KEY='sk_test_paystack',
        PAYSTACK_PLAN_CODE='PLN_test',
    )
    @patch('resources_app.payments.urlopen')
    def test_paystack_return_accepts_trxref_and_preserves_subscription_id(
        self, mock_urlopen
    ):
        checkout = SubscriptionCheckout.objects.create(
            user=self.user,
            provider=SubscriptionCheckout.Provider.PAYSTACK,
            reference='paystack-trxref-1',
        )
        PortalSubscription.objects.create(
            user=self.user,
            provider=PortalSubscription.Provider.PAYSTACK,
            provider_subscription_id='SUB_existing',
            provider_customer_id='CUS_existing',
            status=PortalSubscription.Status.PAST_DUE,
        )
        mock_response = BytesIO(
            json.dumps(
                {
                    'status': True,
                    'data': {
                        'reference': checkout.reference,
                        'status': 'success',
                        'amount': 500_000,
                        'currency': 'NGN',
                        'customer': {'email': self.user.email},
                    },
                }
            ).encode()
        )
        mock_urlopen.return_value.__enter__.return_value = mock_response

        response = self.client.get(
            f'/membership/paystack/return/?trxref={checkout.reference}'
        )

        self.assertRedirects(response, '/membership/')
        sent_request = mock_urlopen.call_args.args[0]
        headers = {k.lower(): v for k, v in sent_request.header_items()}
        self.assertEqual(headers.get('user-agent'), 'LokiSpace/1.0')
        subscription = PortalSubscription.objects.get(user=self.user)
        self.assertEqual(subscription.status, PortalSubscription.Status.ACTIVE)
        self.assertEqual(subscription.provider_subscription_id, 'SUB_existing')
        self.assertEqual(subscription.provider_customer_id, 'CUS_existing')
        checkout.refresh_from_db()
        self.assertEqual(checkout.status, SubscriptionCheckout.Status.SUCCEEDED)

    @override_settings(
        PAYSTACK_SECRET_KEY='sk_test_webhook',
        PAYSTACK_PLAN_CODE='PLN_test',
    )
    def test_paystack_webhook_handles_subscription_create_and_bad_disable(self):
        PortalSubscription.objects.create(
            user=self.user,
            provider=PortalSubscription.Provider.PAYSTACK,
            provider_customer_id='CUS_123',
            status=PortalSubscription.Status.ACTIVE,
        )
        create_payload = json.dumps(
            {
                'event': 'subscription.create',
                'data': {
                    'subscription_code': 'SUB_created_123',
                    'status': 'active',
                    'plan': {'plan_code': 'PLN_test'},
                    'customer': {
                        'customer_code': 'CUS_123',
                        'email': self.user.email,
                    },
                },
            }
        ).encode()
        create_sig = hmac.new(
            b'sk_test_webhook', create_payload, hashlib.sha512
        ).hexdigest()

        response = self.client.post(
            '/webhooks/paystack/',
            data=create_payload,
            content_type='application/json',
            HTTP_X_PAYSTACK_SIGNATURE=create_sig,
        )
        self.assertEqual(response.status_code, 200)
        subscription = PortalSubscription.objects.get(user=self.user)
        self.assertEqual(subscription.provider_subscription_id, 'SUB_created_123')

        bad_payload = json.dumps(
            {'event': 'subscription.disable', 'data': None}
        ).encode()
        bad_sig = hmac.new(
            b'sk_test_webhook', bad_payload, hashlib.sha512
        ).hexdigest()
        bad_response = self.client.post(
            '/webhooks/paystack/',
            data=bad_payload,
            content_type='application/json',
            HTTP_X_PAYSTACK_SIGNATURE=bad_sig,
        )
        self.assertEqual(bad_response.status_code, 400)

    def test_checkout_requires_account_email(self):
        self.user.email = ''
        self.user.save(update_fields=['email'])

        response = self.client.post(
            '/membership/checkout/',
            {'provider': SubscriptionCheckout.Provider.PAYSTACK},
        )

        self.assertRedirects(
            response, '/membership/', fetch_redirect_response=False
        )
        self.assertEqual(SubscriptionCheckout.objects.count(), 0)
        self.assertContains(
            self.client.get('/membership/'),
            'Add an email address to your account',
        )

    @override_settings(
        STRIPE_SECRET_KEY='sk_test_stripe',
        STRIPE_WEBHOOK_SECRET='whsec_test_secret',
    )
    @patch('resources_app.portal_views.stripe.Webhook.construct_event')
    def test_stripe_webhook_handles_nested_invoice_and_ignores_empty_ids(
        self, construct_event
    ):
        sub_with_id = PortalSubscription.objects.create(
            user=self.user,
            provider=PortalSubscription.Provider.STRIPE,
            provider_subscription_id='sub_123',
            status=PortalSubscription.Status.ACTIVE,
        )
        other_user = get_user_model().objects.create_user(
            username='other_member',
            email='other@example.com',
            password='MemberPass!882',
        )
        sub_without_id = PortalSubscription.objects.create(
            user=other_user,
            provider=PortalSubscription.Provider.STRIPE,
            provider_subscription_id='',
            status=PortalSubscription.Status.ACTIVE,
        )

        class FakeEvent:
            def __init__(self, event_type, obj):
                self.type = event_type
                self.data = type('Data', (), {'object': obj})()

        construct_event.return_value = FakeEvent(
            'invoice.payment_failed',
            {'parent': {'subscription_details': {'subscription': 'sub_123'}}},
        )
        response = self.client.post(
            '/webhooks/stripe/',
            data=b'{}',
            content_type='application/json',
            HTTP_STRIPE_SIGNATURE='sig',
        )
        self.assertEqual(response.status_code, 200)
        sub_with_id.refresh_from_db()
        sub_without_id.refresh_from_db()
        self.assertEqual(sub_with_id.status, PortalSubscription.Status.PAST_DUE)
        self.assertEqual(sub_without_id.status, PortalSubscription.Status.ACTIVE)

        construct_event.return_value = FakeEvent('invoice.payment_failed', {})
        response = self.client.post(
            '/webhooks/stripe/',
            data=b'{}',
            content_type='application/json',
            HTTP_STRIPE_SIGNATURE='sig',
        )
        self.assertEqual(response.status_code, 200)
        sub_without_id.refresh_from_db()
        self.assertEqual(sub_without_id.status, PortalSubscription.Status.ACTIVE)

        construct_event.return_value = FakeEvent(
            'checkout.session.completed',
            {'id': 'cs_test', 'metadata': {'checkout_id': 'not-an-int'}},
        )
        response = self.client.post(
            '/webhooks/stripe/',
            data=b'{}',
            content_type='application/json',
            HTTP_STRIPE_SIGNATURE='sig',
        )
        self.assertEqual(response.status_code, 200)

    def test_member_sees_active_plan_status(self):
        PortalSubscription.objects.create(
            user=self.user,
            provider=PortalSubscription.Provider.STRIPE,
            status=PortalSubscription.Status.ACTIVE,
        )

        response = self.client.get('/membership/')

        self.assertContains(response, 'You’re subscribed')
        self.assertContains(response, 'Active through Stripe')


class LokiSpaceNexusTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='demondev',
            email='demondev@lokispace.dev',
            password='DemonPass!882',
        )

    def test_homepage_renders_all_four_lokispace_pillars_and_audio_deck(self):
        response = self.client.get('/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'LokiSpace')
        self.assertContains(response, 'X-Pulse')
        self.assertContains(response, 'DemonTube')
        self.assertContains(response, 'HellForge')
        self.assertContains(response, 'BloodBeat')
        self.assertContains(response, 'id="bloodbeatDeck"')

    def test_xpulse_feed_post_like_repost_and_reply(self):
        force_login_verified(self.client, self.user)

        create_res = self.client.post(
            '/pulse/',
            {'content': 'Compiled vulkan blood-fog shader.', 'tag': '#Vulkan'},
        )
        self.assertRedirects(create_res, '/pulse/')
        post = PulsePost.objects.get(author=self.user)
        self.assertEqual(post.tag, 'vulkan')

        like_res = self.client.post(
            f'/pulse/{post.pk}/like/',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(like_res.status_code, 200)
        self.assertEqual(like_res.json(), {'liked': True, 'count': 1})

        repost_res = self.client.post(
            f'/pulse/{post.pk}/repost/',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(repost_res.status_code, 200)
        self.assertEqual(repost_res.json(), {'reposted': True, 'count': 1})

        reply_res = self.client.post(
            f'/pulse/{post.pk}/reply/',
            {'content': 'Drop the HLSL snippet on HellForge!'},
        )
        self.assertRedirects(reply_res, '/pulse/')
        self.assertEqual(post.replies.count(), 1)

    def test_streams_show_thumbnail_fallbacks_for_existing_videos(self):
        youtube_video = DemonVideo.objects.create(
            creator=self.user,
            title='YouTube Preview',
            description='A video without a stored thumbnail.',
            video_url='https://www.youtube.com/watch?v=abcdefghijk',
        )
        direct_video = DemonVideo.objects.create(
            creator=self.user,
            title='MP4 Preview',
            description='A direct video without a stored thumbnail.',
            video_url='https://cdn.example.com/capture.mp4',
        )

        page = self.client.get('/streams/')

        self.assertEqual(page.status_code, 200)
        self.assertContains(
            page,
            'https://img.youtube.com/vi/abcdefghijk/hqdefault.jpg',
        )
        self.assertContains(page, 'js-video-thumbnail-preview')
        self.assertContains(page, 'src="https://cdn.example.com/capture.mp4"')
        home_page = self.client.get('/')
        self.assertContains(
            home_page,
            'https://img.youtube.com/vi/abcdefghijk/hqdefault.jpg',
        )
        self.assertContains(home_page, 'js-video-thumbnail-preview')
        self.assertEqual(youtube_video.thumbnail.name, '')
        self.assertEqual(direct_video.thumbnail.name, '')
        self.assertEqual(
            DemonVideo(
                video_url='https://youtube.com.example.invalid/watch?v=abcdefghijk'
            ).youtube_thumbnail_url,
            '',
        )

    def test_demontube_streams_and_watch_counter(self):
        video = DemonVideo.objects.first()
        self.assertIsNotNone(video)
        initial_views = video.views_count
        downloadable_video = DemonVideo.objects.create(
            creator=self.user,
            title='Downloadable MP4',
            description='A direct MP4 source.',
            video_url='https://cdn.example.com/capture.mp4?token=test',
        )
        youtube_video = DemonVideo.objects.create(
            creator=self.user,
            title='YouTube Embed',
            description='Watch-only YouTube source.',
            video_url='https://www.youtube.com/watch?v=abcdefghijk',
        )
        supabase_video = DemonVideo.objects.create(
            creator=self.user,
            title='Supabase Video',
            description='A video stored in Supabase Storage.',
            video_url=(
                'https://project.supabase.co/storage/v1/object/public/'
                'videos/video/clip.mp4?cache=1&download=0'
            ),
        )

        page = self.client.get('/streams/')
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, video.title)
        self.assertContains(page, downloadable_video.download_url)
        self.assertContains(page, escape(supabase_video.download_url))
        self.assertEqual(
            supabase_video.download_url,
            (
                'https://project.supabase.co/storage/v1/object/public/'
                'videos/video/clip.mp4?cache=1&download=1'
            ),
        )
        self.assertContains(page, 'Download video')
        self.assertEqual(youtube_video.download_url, '')

        watch_res = self.client.post(f'/streams/{video.pk}/watch/')
        self.assertEqual(watch_res.status_code, 200)
        self.assertEqual(watch_res.json()['views_count'], initial_views + 1)

    def test_demontube_upload_persists_video_file_outside_database(self):
        force_login_verified(self.client, self.user)
        thumbnail_data = BytesIO()
        Image.new('RGB', (1, 1), color='purple').save(
            thumbnail_data,
            format='PNG',
        )
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root, DEBUG=True):
                response = self.client.post(
                    '/streams/',
                    {
                        'title': 'Uploaded MP4',
                        'category': 'Devlog',
                        'duration_label': '00:12',
                        'description': 'A short uploaded capture.',
                        'video_file': SimpleUploadedFile(
                            'capture.mp4',
                            b'video sample bytes',
                            content_type='video/mp4',
                        ),
                        'thumbnail': SimpleUploadedFile(
                            'capture-thumbnail.png',
                            thumbnail_data.getvalue(),
                            content_type='image/png',
                        ),
                    },
                )
                self.assertRedirects(response, '/streams/')

                video = DemonVideo.objects.get(title='Uploaded MP4')
                self.assertEqual(video.video_file.name, 'videos/capture.mp4')
                self.assertRegex(video.thumbnail.name, r'^thumbnails/[a-f0-9]+\.png$')
                self.assertTrue(
                    (Path(media_root) / video.thumbnail.name).is_file()
                )
                streams_response = self.client.get('/streams/')
                home_response = self.client.get('/')
                self.assertContains(streams_response, video.thumbnail.url)
                self.assertContains(home_response, video.thumbnail.url)
                self.assertContains(streams_response, '00:12')
                self.assertEqual(video.playback_url, video.video_file.url)
                self.assertEqual(video.download_url, video.video_file.url)
                with video.video_file.open('rb') as stored_video:
                    self.assertEqual(stored_video.read(), b'video sample bytes')

                watch_response = self.client.post(
                    f'/streams/{video.pk}/watch/'
                )
                self.assertEqual(watch_response.status_code, 200)
                self.assertEqual(
                    watch_response.json()['video_url'],
                    video.video_file.url,
                )

    @override_settings(SUPABASE_MEDIA_ENABLED=True)
    def test_demontube_upload_uses_direct_supabase_storage_when_configured(self):
        force_login_verified(self.client, self.user)
        response = self.client.get('/streams/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-direct-supabase-upload="true"')
        self.assertContains(response, 'data-upload-endpoint="/media/upload-sign/"')
        self.assertContains(response, 'data-upload-max-bytes="524288000"')
        self.assertContains(response, 'name="thumbnail"')
        self.assertContains(response, 'id="videoDurationStatus"')
        self.assertRegex(
            response.content.decode(),
            r'portal/bloodbeat-upload(?:\.[a-f0-9]+)?\.js',
        )
        self.assertRegex(
            response.content.decode(),
            r'portal/video-metadata(?:\.[a-f0-9]+)?\.js',
        )

    @patch('resources_app.profile_storage.urlopen')
    def test_video_thumbnail_uses_public_video_bucket(self, _urlopen):
        image_data = BytesIO()
        Image.new('RGB', (1, 1), color='orange').save(
            image_data,
            format='PNG',
        )
        image = SimpleUploadedFile(
            'thumbnail.png',
            image_data.getvalue(),
            content_type='image/png',
        )
        _urlopen.return_value = MagicMock()

        with self.settings(
            SUPABASE_MEDIA_ENABLED=True,
            SUPABASE_URL='https://storage.example',
            SUPABASE_SERVICE_ROLE_KEY='sb_secret_test',
            SUPABASE_VIDEO_BUCKET='videos',
            DEBUG=False,
        ):
            storage = VideoThumbnailStorage()
            stored_name = storage.save('thumbnails/thumbnail.png', image)
            public_url = storage.url(stored_name)

        self.assertRegex(stored_name, r'^thumbnails/[a-f0-9]+\.png$')
        self.assertIn(
            'https://storage.example/storage/v1/object/public/'
            'videos/thumbnails/',
            public_url,
        )
        request = _urlopen.call_args.args[0]
        self.assertEqual(request.get_method(), 'POST')
        self.assertEqual(request.get_header('Content-type'), 'image/png')

    @patch(
        'resources_app.profile_storage.urlopen',
        side_effect=URLError('storage unavailable'),
    )
    def test_stream_upload_reports_thumbnail_storage_error(self, _urlopen):
        force_login_verified(self.client, self.user)
        image_data = BytesIO()
        Image.new('RGB', (1, 1), color='cyan').save(
            image_data,
            format='PNG',
        )
        image = SimpleUploadedFile(
            'thumbnail.png',
            image_data.getvalue(),
            content_type='image/png',
        )

        with self.settings(
            SUPABASE_MEDIA_ENABLED=True,
            SUPABASE_URL='https://storage.example',
            SUPABASE_SERVICE_ROLE_KEY='sb_secret_test',
            SUPABASE_VIDEO_BUCKET='videos',
            DEBUG=False,
        ):
            response = self.client.post(
                '/streams/',
                {
                    'title': 'Storage error video',
                    'category': 'Devlog',
                    'description': 'A failed thumbnail should not publish.',
                    'video_url': 'https://example.com/clip.mp4',
                    'thumbnail': image,
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'could not save this image')
        self.assertFalse(
            DemonVideo.objects.filter(title='Storage error video').exists()
        )
        _urlopen.assert_called_once()

    def test_hellforge_create_detail_and_star_toggle(self):
        force_login_verified(self.client, self.user)

        res = self.client.post(
            '/forge/',
            {
                'name': 'Demonic Parry Kit',
                'tagline': 'Tight frame-data parry system',
                'engine': 'Godot 4',
                'language': 'GDScript',
                'version': 'v0.1.0',
                'readme_snippet': 'Parry framework readme',
                'code_snippet': 'func parry(): pass',
            },
        )
        repo = GameRepo.objects.get(name='Demonic Parry Kit')
        self.assertRedirects(res, f'/forge/{repo.slug}/')
        self.assertContains(self.client.get(f'/forge/{repo.slug}/'), 'func parry(): pass')

        star_res = self.client.post(
            f'/forge/{repo.slug}/star/',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(star_res.status_code, 200)
        self.assertEqual(star_res.json(), {'starred': True, 'count': 1})

    def test_bloodbeat_hub_and_play_counter(self):
        track = InfernalTrack.objects.first()
        self.assertIsNotNone(track)
        initial_plays = track.plays_count

        page = self.client.get('/beats/')
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, track.title)

        play_res = self.client.post(f'/beats/{track.pk}/play/')
        self.assertEqual(play_res.status_code, 200)
        self.assertEqual(play_res.json()['plays_count'], initial_plays + 1)
        self.assertEqual(play_res.json()['synth_preset'], track.synth_preset)

    def test_supabase_media_signing_requires_login(self):
        response = self.client.post(
            '/media/upload-sign/',
            data=json.dumps({
                'kind': 'audio',
                'filename': 'track.mp3',
                'contentType': 'audio/mpeg',
                'size': 1024,
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 401)

    @override_settings(
        SUPABASE_MEDIA_ENABLED=True,
        SUPABASE_URL='https://project.supabase.co',
        SUPABASE_SERVICE_ROLE_KEY='server-only-key',
        SUPABASE_AUDIO_BUCKET='tracks',
        SUPABASE_VIDEO_BUCKET='videos',
    )
    def test_supabase_media_signing_returns_single_object_upload_url(self):
        force_login_verified(self.client, self.user)
        payload = {
            'kind': 'audio',
            'filename': 'track.mp3',
            'contentType': 'audio/mpeg',
            'size': 1024,
        }
        signed = BytesIO(json.dumps({'token': 'temporary-upload-token'}).encode())
        with patch('resources_app.supabase_storage.urlopen', return_value=signed) as call:
            response = self.client.post(
                '/media/upload-sign/',
                data=json.dumps(payload),
                content_type='application/json',
            )

        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertIn(
            f'/storage/v1/object/upload/sign/tracks/audio/{self.user.pk}/',
            result['uploadUrl'],
        )
        self.assertIn('token=temporary-upload-token', result['uploadUrl'])
        self.assertIn(
            f'/storage/v1/object/public/tracks/audio/{self.user.pk}/',
            result['publicUrl'],
        )
        self.assertNotIn('server-only-key', response.content.decode())
        storage_request = call.call_args.args[0]
        self.assertEqual(storage_request.get_method(), 'POST')

    @override_settings(
        SUPABASE_MEDIA_ENABLED=True,
        SUPABASE_URL='https://project.supabase.co',
        SUPABASE_SERVICE_ROLE_KEY='server-only-key',
        SUPABASE_AUDIO_BUCKET='tracks',
        SUPABASE_VIDEO_BUCKET='videos',
    )
    def test_supabase_media_signing_rejects_oversized_audio_before_api_call(self):
        force_login_verified(self.client, self.user)
        payload = {
            'kind': 'audio',
            'filename': 'track.mp3',
            'contentType': 'audio/mpeg',
            'size': 50 * 1024 * 1024 + 1,
        }
        with patch('resources_app.supabase_storage.urlopen') as call:
            response = self.client.post(
                '/media/upload-sign/',
                data=json.dumps(payload),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 400)
        call.assert_not_called()

    @override_settings(SUPABASE_MEDIA_ENABLED=True)
    def test_bloodbeat_hub_uses_direct_supabase_upload_when_configured(self):
        force_login_verified(self.client, self.user)
        response = self.client.get('/beats/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-direct-supabase-upload="true"')
        self.assertContains(response, 'data-upload-endpoint="/media/upload-sign/"')
        self.assertRegex(
            response.content.decode(),
            r'portal/bloodbeat-upload(?:\.[a-f0-9]+)?\.js',
        )

    def test_bloodbeat_audio_upload_and_url_fallback(self):
        force_login_verified(self.client, self.user)
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(
                    '/beats/',
                    {
                        'title': 'Uploaded BloodBeat',
                        'album': 'Test Album',
                        'genre': 'Test',
                        'bpm': 128,
                        'synth_preset': 'crimson_boss',
                        'audio_file': SimpleUploadedFile(
                            'uploaded-track.mp3',
                            b'ID3 audio sample',
                            content_type='audio/mpeg',
                        ),
                        'audio_url': 'https://example.com/fallback.mp3',
                    },
                )
                self.assertRedirects(response, '/beats/')

                track = InfernalTrack.objects.get(title='Uploaded BloodBeat')
                audio_url = f'/beats/{track.pk}/audio/'
                page = self.client.get('/beats/')
                self.assertContains(page, f'data-audio-url="{audio_url}"')

                play_res = self.client.post(f'/beats/{track.pk}/play/')
                self.assertEqual(play_res.json()['audio_url'], audio_url)

                download_url = f'/beats/{track.pk}/download/'
                self.assertContains(
                    page,
                    f'href="{download_url}" download',
                )
                download_res = self.client.get(download_url)
                self.assertEqual(download_res.status_code, 200)
                self.assertTrue(
                    download_res['Content-Disposition'].startswith('attachment;')
                )
                self.assertEqual(
                    b''.join(download_res.streaming_content),
                    b'ID3 audio sample',
                )

                audio_res = self.client.get(audio_url)
                self.assertEqual(audio_res.status_code, 200)
                self.assertEqual(audio_res['Content-Type'], 'audio/mpeg')
                self.assertEqual(
                    b''.join(audio_res.streaming_content),
                    b'ID3 audio sample',
                )

        fallback_track = InfernalTrack.objects.create(
            artist=self.user,
            title='URL Fallback BloodBeat',
            audio_url='https://example.com/fallback.ogg',
        )
        self.assertEqual(
            fallback_track.playback_url,
            'https://example.com/fallback.ogg',
        )
        self.assertEqual(
            fallback_track.download_url,
            'https://example.com/fallback.ogg',
        )

        blob_track = InfernalTrack.objects.create(
            artist=self.user,
            title='Blob BloodBeat',
            audio_url=(
                'https://store.public.blob.vercel-storage.com/'
                'tracks/track-random.mp3?version=1'
            ),
        )
        self.assertEqual(
            blob_track.download_url,
            (
                'https://store.public.blob.vercel-storage.com/'
                'tracks/track-random.mp3?version=1&download=1'
            ),
        )

        supabase_track = InfernalTrack.objects.create(
            artist=self.user,
            title='Supabase BloodBeat',
            audio_url=(
                'https://project.supabase.co/storage/v1/object/public/'
                'tracks/audio/demo.mp3?cache=1&download=0'
            ),
        )
        self.assertEqual(
            supabase_track.download_url,
            (
                'https://project.supabase.co/storage/v1/object/public/'
                'tracks/audio/demo.mp3?cache=1&download=1'
            ),
        )

    def test_bloodbeat_rejects_unsupported_audio_uploads(self):
        force_login_verified(self.client, self.user)
        response = self.client.post(
            '/beats/',
            {
                'title': 'Invalid BloodBeat',
                'album': 'Test Album',
                'genre': 'Test',
                'bpm': 128,
                'synth_preset': 'crimson_boss',
                'audio_file': SimpleUploadedFile(
                    'not-audio.txt',
                    b'not audio',
                    content_type='text/plain',
                ),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            InfernalTrack.objects.filter(title='Invalid BloodBeat').exists()
        )

    @override_settings(VERCEL=True)
    @patch('rest.wsgi.call_command')
    @patch('rest.wsgi.MigrationExecutor')
    def test_vercel_wsgi_runs_pending_migrations_automatically(
        self, mock_executor, mock_call_command
    ):
        from rest.wsgi import _ensure_vercel_migrations

        mock_executor.return_value.migration_plan.return_value = [('0008', False)]
        _ensure_vercel_migrations()
        mock_call_command.assert_called_once_with(
            'migrate', verbosity=0, interactive=False
        )

        mock_call_command.reset_mock()
        mock_executor.return_value.migration_plan.return_value = []
        _ensure_vercel_migrations()
        mock_call_command.assert_not_called()
