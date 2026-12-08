import hashlib
import hmac
import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

import stripe
from django.conf import settings
from django.urls import reverse

from .models import PortalSubscription


PAYSTACK_USER_AGENT = 'HiiT-Learning-Hub/1.0'


def payment_mode(secret_key):
    secret_key = secret_key.strip()
    if secret_key.startswith('sk_live_'):
        return 'live'
    if secret_key.startswith('sk_test_'):
        return 'test'
    return ''


def paystack_mode():
    return payment_mode(settings.PAYSTACK_SECRET_KEY)


def stripe_mode():
    return payment_mode(settings.STRIPE_SECRET_KEY)


def is_paystack_configured():
    return bool(paystack_mode() and settings.PAYSTACK_PLAN_CODE.strip())


def is_stripe_configured():
    return bool(
        stripe_mode()
        and settings.STRIPE_WEBHOOK_SECRET.strip().startswith('whsec_')
    )


def _paystack_headers(include_json=False):
    headers = {
        'Authorization': f'Bearer {settings.PAYSTACK_SECRET_KEY}',
        'Accept': 'application/json',
        'User-Agent': PAYSTACK_USER_AGENT,
    }
    if include_json:
        headers['Content-Type'] = 'application/json'
    return headers


def _paystack_error_message(response_body):
    try:
        response_data = json.loads(response_body)
    except (TypeError, UnicodeDecodeError, json.JSONDecodeError):
        return ''
    if not isinstance(response_data, dict):
        return ''
    message = response_data.get('message')
    if not isinstance(message, str):
        return ''
    return ' '.join(message.split())[:240]


def _paystack_http_error(exc):
    provider_message = _paystack_error_message(exc.read())
    detail = f' Paystack said: {provider_message}' if provider_message else ''
    mode = 'live' if paystack_mode() == 'live' else 'test'
    key_label = 'Live Secret Key' if mode == 'live' else 'Test Secret Key'
    if exc.code == 401:
        return RuntimeError(
            'Paystack rejected the API key (HTTP 401). Confirm '
            f'PAYSTACK_SECRET_KEY is the {key_label} from the same '
            f'Paystack account as the {mode} plan.' + detail
        )
    if exc.code == 400:
        return RuntimeError(
            'Paystack rejected the checkout details (HTTP 400). Confirm '
            f'PAYSTACK_PLAN_CODE is an active monthly {mode} plan from the same '
            f'account as the {key_label}.' + detail
        )
    if exc.code == 403:
        return RuntimeError(
            f'Paystack denied checkout access (HTTP 403). Confirm the {key_label} '
            f'and monthly {mode} plan belong to the same Paystack '
            'account, and that the account allows transaction initialization. '
            'If these are correct, contact Paystack support.' + detail
        )
    return RuntimeError(
        f'Paystack could not start checkout (HTTP {exc.code}). Try again '
        'later or check the provider settings.' + detail
    )


def external_object_id(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        object_id = value.get('id')
        return object_id if isinstance(object_id, str) else ''
    return ''


def paystack_subscription_code(data):
    if not isinstance(data, dict):
        return ''
    subscription_data = data.get('subscription')
    if isinstance(subscription_data, dict):
        code = subscription_data.get('subscription_code', '')
        return code if isinstance(code, str) else ''
    if isinstance(subscription_data, str):
        return subscription_data
    code = data.get('subscription_code', '')
    return code if isinstance(code, str) else ''


def is_verified_paystack_transaction(data, expected_reference, expected_email):
    return is_verified_paystack_charge(
        data,
        expected_reference,
        expected_email,
        settings.PORTAL_SUBSCRIPTION_AMOUNT_KOBO,
    )


def is_verified_paystack_charge(
    data,
    expected_reference,
    expected_email,
    expected_amount_kobo,
):
    if not isinstance(data, dict):
        return False
    customer_data = data.get('customer')
    if not isinstance(customer_data, dict):
        customer_data = {}
    return bool(
        expected_email
        and data.get('reference') == expected_reference
        and data.get('status') == 'success'
        and data.get('amount') == expected_amount_kobo
        and str(data.get('currency', '')).upper() == 'NGN'
        and str(customer_data.get('email', '')).lower() == expected_email.lower()
    )


def stripe_invoice_subscription_id(invoice):
    if not isinstance(invoice, dict):
        return ''
    subscription_id = external_object_id(invoice.get('subscription'))
    if subscription_id:
        return subscription_id
    parent = invoice.get('parent')
    if isinstance(parent, dict):
        sub_details = parent.get('subscription_details')
        if isinstance(sub_details, dict):
            return external_object_id(sub_details.get('subscription'))
    return ''


def create_paystack_checkout(request, checkout) -> str:
    if not is_paystack_configured():
        raise ValueError(
            'Paystack requires a valid PAYSTACK_SECRET_KEY and '
            'PAYSTACK_PLAN_CODE in the environment.'
        )

    email = (checkout.user.email or '').strip()
    if not email:
        raise ValueError(
            'Add an email address to your account before starting checkout.'
        )

    payload = json.dumps(
        {
            'email': email,
            'amount': settings.PORTAL_SUBSCRIPTION_AMOUNT_KOBO,
            'reference': checkout.reference,
            'plan': settings.PAYSTACK_PLAN_CODE,
            'callback_url': request.build_absolute_uri(
                reverse('paystack_return')
            ),
            'metadata': {
                'checkout_id': checkout.pk,
                'user_id': checkout.user_id,
            },
        }
    ).encode()
    return _initialize_paystack_checkout(checkout, payload)


def create_paystack_course_checkout(request, checkout) -> str:
    if not paystack_mode():
        raise ValueError(
            'Paystack course payments require a valid PAYSTACK_SECRET_KEY.'
        )

    user = checkout.student.user
    email = (user.email or '').strip()
    if not email:
        raise ValueError(
            'Add an email address to your account before starting checkout.'
        )

    payload = json.dumps(
        {
            'email': email,
            'amount': checkout.amount_ngn * 100,
            'currency': 'NGN',
            'reference': checkout.reference,
            'callback_url': request.build_absolute_uri(
                reverse('course_paystack_return')
            ),
            'metadata': {
                'course_payment_id': checkout.pk,
                'user_id': user.pk,
                'course_id': checkout.course_id,
            },
        }
    ).encode()
    return _initialize_paystack_checkout(checkout, payload)


def _initialize_paystack_checkout(checkout, payload):
    api_request = Request(
        'https://api.paystack.co/transaction/initialize',
        data=payload,
        headers=_paystack_headers(include_json=True),
        method='POST',
    )
    try:
        with urlopen(api_request, timeout=15) as response:
            result = json.load(response)
    except HTTPError as exc:
        raise _paystack_http_error(exc) from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError('Paystack checkout could not be started.') from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            'Paystack returned an unreadable checkout response.'
        ) from exc

    data = result.get('data') if isinstance(result, dict) else None
    if not isinstance(data, dict) or not result.get('status'):
        provider_message = (
            _paystack_error_message(json.dumps(result).encode())
            if isinstance(result, dict)
            else ''
        )
        detail = f' Paystack said: {provider_message}' if provider_message else ''
        raise RuntimeError(
            'Paystack declined to initialize checkout.' + detail
        )
    authorization_url = data.get('authorization_url')
    if not isinstance(authorization_url, str) or not authorization_url:
        raise RuntimeError('Paystack did not return a checkout link.')

    checkout.provider_checkout_id = data.get('access_code', '')
    update_fields = ['provider_checkout_id']
    if hasattr(checkout, 'checkout_url'):
        checkout.checkout_url = authorization_url
        update_fields.append('checkout_url')
    checkout.save(update_fields=update_fields)
    return authorization_url


def verify_paystack_transaction(reference):
    if not paystack_mode():
        raise ValueError('A valid Paystack secret key is not configured.')

    api_request = Request(
        f'https://api.paystack.co/transaction/verify/{quote(reference, safe="")}',
        headers=_paystack_headers(),
    )
    try:
        with urlopen(api_request, timeout=15) as response:
            result = json.load(response)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError('Paystack payment could not be verified.') from exc

    if not result.get('status') or not isinstance(result.get('data'), dict):
        raise RuntimeError('Paystack returned an invalid verification response.')
    return result['data']


def valid_paystack_signature(request):
    secret = settings.PAYSTACK_SECRET_KEY
    if not paystack_mode():
        return False
    expected = hmac.new(
        secret.encode(),
        request.body,
        hashlib.sha512,
    ).hexdigest()
    received = request.headers.get('x-paystack-signature', '')
    return bool(received) and hmac.compare_digest(expected, received)


def create_stripe_checkout(request, checkout) -> str:
    if not is_stripe_configured():
        raise ValueError(
            'Stripe requires a valid STRIPE_SECRET_KEY and '
            'STRIPE_WEBHOOK_SECRET in the environment.'
        )

    stripe.api_key = settings.STRIPE_SECRET_KEY
    session_kwargs = {
        'mode': 'subscription',
        'line_items': [
            {
                'price_data': {
                    'currency': 'ngn',
                    'product_data': {'name': 'HiiT Learning Hub Monthly'},
                    'unit_amount': settings.PORTAL_SUBSCRIPTION_AMOUNT_KOBO,
                    'recurring': {'interval': 'month'},
                },
                'quantity': 1,
            }
        ],
        'client_reference_id': str(checkout.user_id),
        'metadata': {
            'checkout_id': str(checkout.pk),
            'user_id': str(checkout.user_id),
        },
        'subscription_data': {
            'metadata': {
                'checkout_id': str(checkout.pk),
                'user_id': str(checkout.user_id),
            }
        },
        'success_url': request.build_absolute_uri(
            reverse('stripe_return')
        ) + '?session_id={CHECKOUT_SESSION_ID}',
        'cancel_url': request.build_absolute_uri(reverse('subscription_manage')),
    }
    email = (checkout.user.email or '').strip()
    if email:
        session_kwargs['customer_email'] = email

    session = stripe.checkout.Session.create(**session_kwargs)
    checkout.provider_checkout_id = session.id
    checkout.save(update_fields=['provider_checkout_id'])
    if not session.url:
        raise RuntimeError('Stripe did not return a checkout link.')
    return session.url


def create_stripe_course_checkout(request, checkout) -> str:
    if not is_stripe_configured():
        raise ValueError(
            'Stripe course payments require a valid STRIPE_SECRET_KEY and '
            'STRIPE_WEBHOOK_SECRET.'
        )

    user = checkout.student.user
    stripe.api_key = settings.STRIPE_SECRET_KEY
    session_kwargs = {
        'mode': 'payment',
        'line_items': [
            {
                'price_data': {
                    'currency': 'ngn',
                    'product_data': {
                        'name': f'{checkout.course.code}: {checkout.course.title}'
                    },
                    'unit_amount': checkout.amount_ngn * 100,
                },
                'quantity': 1,
            }
        ],
        'client_reference_id': str(user.pk),
        'metadata': {
            'course_payment_id': str(checkout.pk),
            'user_id': str(user.pk),
            'course_id': str(checkout.course_id),
        },
        'success_url': request.build_absolute_uri(
            reverse('course_stripe_return')
        ) + '?session_id={CHECKOUT_SESSION_ID}',
        'cancel_url': request.build_absolute_uri(reverse('course_catalog')),
    }
    email = (user.email or '').strip()
    if email:
        session_kwargs['customer_email'] = email

    session = stripe.checkout.Session.create(**session_kwargs)
    if not session.url:
        raise RuntimeError('Stripe did not return a checkout link.')
    checkout.provider_checkout_id = session.id
    checkout.checkout_url = session.url
    checkout.save(update_fields=['provider_checkout_id', 'checkout_url'])
    return session.url


def activate_subscription(user, provider, subscription_id='', customer_id=''):
    subscription_id = str(subscription_id or '')
    customer_id = str(customer_id or '')
    existing = PortalSubscription.objects.filter(user=user).first()
    if existing and existing.provider == provider:
        subscription_id = subscription_id or existing.provider_subscription_id
        customer_id = customer_id or existing.provider_customer_id
    return PortalSubscription.objects.update_or_create(
        user=user,
        defaults={
            'provider': provider,
            'provider_subscription_id': subscription_id,
            'provider_customer_id': customer_id,
            'status': PortalSubscription.Status.ACTIVE,
        },
    )[0]


def cancel_subscription(user):
    return PortalSubscription.objects.filter(user=user).update(
        status=PortalSubscription.Status.CANCELED
    )


def set_subscription_status_by_provider_id(provider, subscription_id, status):
    if not subscription_id:
        return 0
    return PortalSubscription.objects.filter(
        provider=provider,
        provider_subscription_id=str(subscription_id),
    ).update(status=status)
