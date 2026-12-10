import logging
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from uuid import uuid4

from django.conf import settings
from django.core.files.base import ContentFile, File
from django.core.files.storage import FileSystemStorage, Storage
from django.utils.deconstruct import deconstructible


logger = logging.getLogger(__name__)

PROFILE_PICTURE_CONTENT_TYPES = {
    'jpg': 'image/jpeg',
    'jpeg': 'image/jpeg',
    'png': 'image/png',
    'webp': 'image/webp',
}


class ProfilePictureStorageError(Exception):
    pass


@deconstructible
class ProfilePictureStorage(Storage):
    def _local_storage(self):
        return FileSystemStorage(
            location=settings.MEDIA_ROOT,
            base_url=settings.MEDIA_URL,
        )

    def _remote_object_url(self, name):
        bucket = quote(settings.SUPABASE_PROFILE_BUCKET, safe='')
        path = quote(name, safe='/')
        return (
            f'{settings.SUPABASE_URL}/storage/v1/object/public/'
            f'{bucket}/{path}'
        )

    def _remote_headers(self, content_type=None):
        headers = {'apikey': settings.SUPABASE_SERVICE_ROLE_KEY}
        if settings.SUPABASE_SERVICE_ROLE_KEY.startswith('eyJ'):
            headers['Authorization'] = (
                f'Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}'
            )
        if content_type:
            headers['Content-Type'] = content_type
        return headers

    def exists(self, name):
        if not settings.SUPABASE_MEDIA_ENABLED:
            return self._local_storage().exists(name)
        return False

    def delete(self, name):
        if not settings.SUPABASE_MEDIA_ENABLED:
            self._local_storage().delete(name)
            return

        bucket = settings.SUPABASE_PROFILE_BUCKET.strip()
        endpoint = (
            f'{settings.SUPABASE_URL}/storage/v1/object/'
            f'{quote(bucket, safe="")}/{quote(name, safe="/")}'
        )
        request = Request(
            endpoint,
            headers=self._remote_headers(),
            method='DELETE',
        )
        try:
            with urlopen(request, timeout=15):
                pass
        except HTTPError as error:
            if error.code == 404:
                return
            logger.warning(
                'Supabase profile picture deletion failed (HTTP %s).',
                error.code,
            )
            raise ProfilePictureStorageError(
                'We could not remove this profile picture.'
            ) from error
        except (URLError, OSError, ValueError) as error:
            logger.warning(
                'Supabase profile picture deletion failed (%s).',
                type(error).__name__,
            )
            raise ProfilePictureStorageError(
                'We could not remove this profile picture.'
            ) from error

    def _save(self, name, content):
        extension = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
        content_type = PROFILE_PICTURE_CONTENT_TYPES.get(extension)
        if not content_type:
            raise ProfilePictureStorageError(
                'Choose a JPEG, PNG, or WebP profile picture.'
            )
        object_name = f'profiles/{uuid4().hex}.{extension}'

        if not settings.SUPABASE_MEDIA_ENABLED:
            if not settings.DEBUG:
                raise ProfilePictureStorageError(
                    'Profile picture storage is not configured. Please try again later.'
                )
            return self._local_storage().save(object_name, content)

        bucket = settings.SUPABASE_PROFILE_BUCKET.strip()
        if not bucket:
            raise ProfilePictureStorageError(
                'Profile picture storage is not configured. Please try again later.'
            )
        endpoint = (
            f'{settings.SUPABASE_URL}/storage/v1/object/'
            f'{quote(bucket, safe="")}/{quote(object_name, safe="/")}'
        )
        request = Request(
            endpoint,
            data=b''.join(content.chunks()),
            headers=self._remote_headers(content_type),
            method='POST',
        )
        try:
            with urlopen(request, timeout=20):
                pass
        except (HTTPError, URLError, OSError, ValueError) as error:
            logger.warning(
                'Supabase profile picture upload failed (%s).',
                type(error).__name__,
            )
            raise ProfilePictureStorageError(
                'We could not save your profile picture. Please try again later.'
            ) from error
        return object_name

    def _open(self, name, mode='rb'):
        if not settings.SUPABASE_MEDIA_ENABLED:
            return self._local_storage().open(name, mode)
        try:
            with urlopen(self._remote_object_url(name), timeout=15) as response:
                return File(ContentFile(response.read()), name=name)
        except (HTTPError, URLError, OSError, ValueError) as error:
            logger.warning(
                'Supabase profile picture read failed (%s).',
                type(error).__name__,
            )
            raise ProfilePictureStorageError(
                'We could not load this profile picture.'
            ) from error

    def url(self, name):
        if not settings.SUPABASE_MEDIA_ENABLED:
            return self._local_storage().url(name)
        return self._remote_object_url(name)
