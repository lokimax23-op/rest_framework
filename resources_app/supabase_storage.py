import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
import logging
from uuid import uuid4

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .models import AUDIO_UPLOAD_MAX_FILE_BYTES, VIDEO_UPLOAD_MAX_FILE_BYTES


logger = logging.getLogger(__name__)

MEDIA_TYPES = {
    'audio': {'mp3': 'audio/mpeg', 'ogg': 'audio/ogg', 'wav': 'audio/wav'},
    'video': {
        'mp4': 'video/mp4',
        'webm': 'video/webm',
        'ogv': 'video/ogg',
    },
}
MEDIA_LIMITS = {
    'audio': AUDIO_UPLOAD_MAX_FILE_BYTES,
    'video': VIDEO_UPLOAD_MAX_FILE_BYTES,
}


@require_POST
def media_upload_sign(request):
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentication required.'}, status=401)
    if not settings.SUPABASE_MEDIA_ENABLED:
        return JsonResponse(
            {'error': 'Supabase Storage uploads are not configured.'},
            status=503,
        )

    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'error': 'Invalid upload request.'}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({'error': 'Invalid upload request.'}, status=400)

    kind = payload.get('kind')
    filename = payload.get('filename')
    content_type = payload.get('contentType')
    file_size = payload.get('size')
    if kind not in MEDIA_TYPES or not isinstance(filename, str):
        return JsonResponse({'error': 'Choose a supported media file.'}, status=400)

    filename = filename.replace('\\', '/').rsplit('/', 1)[-1]
    extension = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if (
        MEDIA_TYPES[kind].get(extension) != content_type
        or not isinstance(file_size, int)
        or isinstance(file_size, bool)
        or file_size < 1
        or file_size > MEDIA_LIMITS[kind]
    ):
        limit_mb = MEDIA_LIMITS[kind] // (1024 * 1024)
        return JsonResponse(
            {'error': f'Choose a valid {kind} file up to {limit_mb} MB.'},
            status=400,
        )

    bucket = (
        settings.SUPABASE_AUDIO_BUCKET
        if kind == 'audio'
        else settings.SUPABASE_VIDEO_BUCKET
    )
    if not bucket:
        return JsonResponse(
            {'error': 'Supabase Storage buckets are not configured.'},
            status=503,
        )

    path = f'{kind}/{request.user.pk}/{uuid4().hex}.{extension}'
    encoded_bucket = quote(bucket, safe='')
    encoded_path = quote(path, safe='/')
    upload_endpoint = (
        f'{settings.SUPABASE_URL}/storage/v1/object/upload/sign/'
        f'{encoded_bucket}/{encoded_path}'
    )
    storage_request = Request(
        upload_endpoint,
        data=b'',
        headers={
            'apikey': settings.SUPABASE_SERVICE_ROLE_KEY,
            'Authorization': f'Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}',
            'x-upsert': 'false',
        },
        method='POST',
    )
    try:
        with urlopen(storage_request, timeout=15) as response:
            signed_upload = json.loads(response.read().decode('utf-8'))
    except HTTPError as error:
        logger.warning('Supabase Storage signing returned HTTP %s.', error.code)
        return JsonResponse(
            {'error': 'Supabase could not prepare this upload.'},
            status=502,
        )
    except (URLError, OSError, ValueError) as error:
        logger.warning(
            'Supabase Storage signing request failed (%s).',
            type(error).__name__,
        )
        return JsonResponse(
            {'error': 'Supabase could not prepare this upload.'},
            status=502,
        )

    token = signed_upload.get('token') if isinstance(signed_upload, dict) else None
    if not isinstance(token, str) or not token:
        return JsonResponse(
            {'error': 'Supabase returned an invalid upload token.'},
            status=502,
        )

    return JsonResponse(
        {
            'uploadUrl': f'{upload_endpoint}?token={quote(token, safe="")}',
            'publicUrl': (
                f'{settings.SUPABASE_URL}/storage/v1/object/public/'
                f'{encoded_bucket}/{encoded_path}'
            ),
        }
    )
