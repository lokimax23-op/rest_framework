import json
import logging
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from uuid import uuid4

from django.conf import settings
from django.core.files.base import ContentFile, File
from django.core.files.storage import FileSystemStorage, Storage
from django.urls import reverse
from django.utils.deconstruct import deconstructible


logger = logging.getLogger(__name__)

IMAGE_CONTENT_TYPES = {
    'jpg': 'image/jpeg',
    'jpeg': 'image/jpeg',
    'png': 'image/png',
    'webp': 'image/webp',
}
MAX_IMAGE_UPLOAD_BYTES = 5 * 1024 * 1024


class ImageStorageError(Exception):
    pass


@deconstructible
class SupabaseImageStorage(Storage):
    bucket_setting = ''
    object_directory = ''
    configure_bucket = False
    bucket_is_public = False

    def _local_storage(self):
        return FileSystemStorage(
            location=settings.MEDIA_ROOT,
            base_url=settings.MEDIA_URL,
        )

    def _bucket(self):
        return getattr(settings, self.bucket_setting).strip()

    def _remote_object_url(self, name):
        bucket = quote(self._bucket(), safe='')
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

    def _request(self, method, path, payload=None):
        data = json.dumps(payload).encode('utf-8') if payload is not None else None
        request = Request(
            f'{settings.SUPABASE_URL}/storage/v1/{path}',
            data=data,
            headers=self._remote_headers(
                'application/json' if payload is not None else None
            ),
            method=method,
        )
        return urlopen(request, timeout=15)

    def _ensure_bucket(self):
        if not self.configure_bucket:
            return

        bucket = self._bucket()
        encoded_bucket = quote(bucket, safe='')
        try:
            with self._request('GET', f'bucket/{encoded_bucket}') as response:
                details = json.loads(response.read().decode('utf-8'))
        except HTTPError as error:
            if error.code != 404:
                raise
            try:
                with self._request(
                    'POST',
                    'bucket',
                    {
                        'id': bucket,
                        'name': bucket,
                        'public': self.bucket_is_public,
                        'fileSizeLimit': MAX_IMAGE_UPLOAD_BYTES,
                        'allowedMimeTypes': sorted(set(IMAGE_CONTENT_TYPES.values())),
                    },
                ):
                    return
            except HTTPError as create_error:
                if create_error.code != 409:
                    raise
                with self._request(
                    'GET',
                    f'bucket/{encoded_bucket}',
                ) as response:
                    details = json.loads(response.read().decode('utf-8'))

        if (
            isinstance(details, dict)
            and details.get('public', False) != self.bucket_is_public
        ):
            with self._request(
                'PUT',
                f'bucket/{encoded_bucket}',
                {'public': self.bucket_is_public},
            ):
                pass

    def exists(self, name):
        if not settings.SUPABASE_MEDIA_ENABLED:
            return self._local_storage().exists(name)
        return False

    def delete(self, name):
        if not settings.SUPABASE_MEDIA_ENABLED:
            self._local_storage().delete(name)
            return

        bucket = self._bucket()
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
                'Supabase image deletion failed (HTTP %s).',
                error.code,
            )
            raise ImageStorageError('We could not remove this image.') from error
        except (URLError, OSError, ValueError) as error:
            logger.warning(
                'Supabase image deletion failed (%s).',
                type(error).__name__,
            )
            raise ImageStorageError(
                'We could not remove this image.'
            ) from error

    def _save(self, name, content):
        extension = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
        content_type = IMAGE_CONTENT_TYPES.get(extension)
        if not content_type:
            raise ImageStorageError(
                'Choose a JPEG, PNG, or WebP image.'
            )
        if content.size > MAX_IMAGE_UPLOAD_BYTES:
            raise ImageStorageError('Images must be 5 MB or smaller.')
        object_name = f'{self.object_directory}/{uuid4().hex}.{extension}'

        if not settings.SUPABASE_MEDIA_ENABLED:
            if not settings.DEBUG:
                raise ImageStorageError(
                    'Image storage is not configured. Please try again later.'
                )
            return self._local_storage().save(object_name, content)

        bucket = self._bucket()
        if not bucket:
            raise ImageStorageError(
                'Image storage is not configured. Please try again later.'
            )
        try:
            self._ensure_bucket()
        except (HTTPError, URLError, OSError, ValueError) as error:
            logger.warning(
                'Supabase image bucket setup failed (%s).',
                type(error).__name__,
            )
            raise ImageStorageError(
                'We could not prepare image storage. Please try again later.'
            ) from error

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
                'Supabase image upload failed (%s).',
                type(error).__name__,
            )
            raise ImageStorageError(
                'We could not save this image. Please try again later.'
            ) from error
        return object_name

    def _open(self, name, mode='rb'):
        if not settings.SUPABASE_MEDIA_ENABLED:
            return self._local_storage().open(name, mode)
        try:
            bucket = quote(self._bucket(), safe='')
            path = quote(name, safe='/')
            endpoint = (
                f'{settings.SUPABASE_URL}/storage/v1/object/'
                f'{bucket}/{path}'
            )
            request = Request(endpoint, headers=self._remote_headers())
            with urlopen(request, timeout=15) as response:
                return File(ContentFile(response.read()), name=name)
        except (HTTPError, URLError, OSError, ValueError) as error:
            logger.warning(
                'Supabase image read failed (%s).',
                type(error).__name__,
            )
            raise ImageStorageError(
                'We could not load this image.'
            ) from error

    def url(self, name):
        if not settings.SUPABASE_MEDIA_ENABLED:
            return self._local_storage().url(name)
        return self._remote_object_url(name)


@deconstructible
class ProfilePictureStorage(SupabaseImageStorage):
    bucket_setting = 'SUPABASE_PROFILE_BUCKET'
    object_directory = 'profiles'
    configure_bucket = True
    bucket_is_public = False

    def url(self, name):
        return reverse('profile_picture', kwargs={'name': name})


@deconstructible
class VideoThumbnailStorage(SupabaseImageStorage):
    bucket_setting = 'SUPABASE_VIDEO_BUCKET'
    object_directory = 'thumbnails'
