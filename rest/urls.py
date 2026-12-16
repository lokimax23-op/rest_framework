"""
URL configuration for rest project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.conf import settings
from django.conf.urls.static import static

from resources_app import auth_views as portal_auth_views
from resources_app import nexus_views
from resources_app.login_forms import StudentAuthenticationForm
from resources_app import portal_views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', portal_views.portal_home, name='home'),
    path('pulse/', nexus_views.pulse_feed, name='pulse_feed'),
    path(
        'pulse/<int:post_id>/reply/',
        nexus_views.pulse_reply,
        name='pulse_reply',
    ),
    path(
        'pulse/<int:post_id>/like/',
        nexus_views.pulse_toggle_like,
        name='pulse_toggle_like',
    ),
    path(
        'pulse/<int:post_id>/repost/',
        nexus_views.pulse_toggle_repost,
        name='pulse_toggle_repost',
    ),
    path('streams/', nexus_views.streams_hub, name='streams_hub'),
    path(
        'streams/<int:video_id>/watch/',
        nexus_views.stream_watch,
        name='stream_watch',
    ),
    path('forge/', nexus_views.forge_hub, name='forge_hub'),
    path(
        'forge/<slug:slug>/',
        nexus_views.forge_repo_detail,
        name='forge_repo_detail',
    ),
    path(
        'forge/<slug:slug>/star/',
        nexus_views.forge_repo_star,
        name='forge_repo_star',
    ),
    path('beats/', nexus_views.beats_hub, name='beats_hub'),
    path(
        'media/upload-sign/',
        nexus_views.media_upload_sign,
        name='media_upload_sign',
    ),
    path(
        'beats/<int:track_id>/play/',
        nexus_views.beat_play,
        name='beat_play',
    ),
    path(
        'beats/<int:track_id>/audio/',
        nexus_views.beat_audio,
        name='beat_audio',
    ),
    path(
        'beats/<int:track_id>/download/',
        nexus_views.beat_download,
        name='beat_download',
    ),
    path('courses/', portal_views.course_catalog, name='course_catalog'),
    path('teach/apply/', portal_views.instructor_apply, name='instructor_apply'),
    path(
        'courses/paystack/return/',
        portal_views.course_paystack_return,
        name='course_paystack_return',
    ),
    path(
        'courses/stripe/return/',
        portal_views.course_stripe_return,
        name='course_stripe_return',
    ),
    path(
        'courses/<int:course_id>/enroll/',
        portal_views.enroll_course,
        name='enroll_course',
    ),
    path(
        'courses/<int:course_id>/assignments/',
        portal_views.course_assignments,
        name='course_assignments',
    ),
    path(
        'courses/<int:course_id>/assignments/<int:assignment_id>/submit/',
        portal_views.submit_assignment_answer,
        name='submit_assignment_answer',
    ),
    path(
        'courses/<int:course_id>/assignments/<int:assignment_id>/submissions/'
        '<int:submission_id>/files/<int:attachment_id>/',
        portal_views.download_assignment_attachment,
        name='download_assignment_attachment',
    ),
    path(
        'courses/<int:course_id>/assignments/<int:assignment_id>/submissions/'
        '<int:submission_id>/grade/',
        portal_views.grade_assignment_submission,
        name='grade_assignment_submission',
    ),
    path(
        'courses/<int:course_id>/assignments/<int:assignment_id>/delete/',
        portal_views.delete_course_assignment,
        name='delete_course_assignment',
    ),
    path(
        'courses/<int:course_id>/enrollments/<int:enrollment_id>/complete/',
        portal_views.complete_course_enrollment,
        name='complete_course_enrollment',
    ),
    path('settings/', portal_views.portal_settings, name='settings'),
    path('dashboard/', portal_views.student_dashboard, name='student_dashboard'),
    path(
        'dashboard/profile-picture/',
        portal_views.update_profile_picture,
        name='update_profile_picture',
    ),
    path('register/', portal_views.register, name='register'),
    path(
        'accounts/signup/',
        portal_views.register,
        name='account_signup',
    ),
    path(
        'accounts/verify-email/<str:uidb64>/<str:token>/',
        portal_auth_views.verify_email,
        name='verify_email',
    ),
    path(
        'accounts/verify-login/',
        portal_auth_views.verify_login_email,
        name='verify_login_email',
    ),
    path(
        'subscribe/newsletter/',
        portal_views.newsletter_subscribe,
        name='newsletter_subscribe',
    ),
    path(
        'membership/',
        portal_views.subscription_manage,
        name='subscription_manage',
    ),
    path(
        'membership/checkout/',
        portal_views.subscription_checkout,
        name='subscription_checkout',
    ),
    path(
        'membership/paystack/return/',
        portal_views.paystack_return,
        name='paystack_return',
    ),
    path(
        'membership/stripe/return/',
        portal_views.stripe_return,
        name='stripe_return',
    ),
    path(
        'webhooks/paystack/',
        portal_views.paystack_webhook,
        name='paystack_webhook',
    ),
    path(
        'webhooks/stripe/',
        portal_views.stripe_webhook,
        name='stripe_webhook',
    ),
    path(
        'accounts/login/',
        auth_views.LoginView.as_view(
            template_name='portal/login.html',
            authentication_form=StudentAuthenticationForm,
        ),
        name='login',
    ),
    path('accounts/logout/', portal_views.logout_view, name='logout'),
    path('accounts/', include('allauth.urls')),
    path('', include('restapp.urls')),
    path('resources/', include('resources_app.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
