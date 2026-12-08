from django.conf import settings
from django.db.utils import OperationalError, ProgrammingError

from .models import InfernalTrack
from .payments import (
    is_paystack_configured,
    is_stripe_configured,
    paystack_mode,
    stripe_mode,
)


def _serialized_player_tracks():
    try:
        tracks = InfernalTrack.objects.select_related('artist')[:12]
        return [
            {
                'id': track.pk,
                'title': track.title,
                'artist': track.artist.get_full_name() or track.artist.username,
                'album': track.album,
                'genre': track.genre,
                'bpm': track.bpm,
                'duration_seconds': track.duration_seconds,
                'duration_formatted': track.duration_formatted,
                'synth_preset': track.synth_preset,
                'audio_url': track.playback_url,
                'plays_count': track.plays_count,
            }
            for track in tracks
        ]
    except (OperationalError, ProgrammingError):
        return []


def portal_context(request):
    _ = request
    return {
        'google_auth_enabled': bool(
            settings.SOCIALACCOUNT_PROVIDERS['google']['APP']['client_id']
            and settings.SOCIALACCOUNT_PROVIDERS['google']['APP']['secret']
        ),
        'subscription_price_ngn': (
            settings.PORTAL_SUBSCRIPTION_AMOUNT_KOBO // 100
        ),
        'paystack_configured': is_paystack_configured(),
        'stripe_configured': is_stripe_configured(),
        'paystack_mode': paystack_mode(),
        'stripe_mode': stripe_mode(),
        'player_tracks': _serialized_player_tracks(),
    }
