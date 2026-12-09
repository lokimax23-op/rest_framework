import { handleUpload, type HandleUploadBody } from '@vercel/blob/client';

const MAX_AUDIO_SIZE_BYTES = 50 * 1024 * 1024;
const MAX_VIDEO_SIZE_BYTES = 500 * 1024 * 1024;
const ALLOWED_VIDEO_TYPES = ['video/mp4', 'video/webm', 'video/ogg'];
const ALLOWED_AUDIO_TYPES = [
  'audio/mpeg',
  'audio/mp3',
  'audio/ogg',
  'application/ogg',
  'audio/wav',
  'audio/x-wav',
  'audio/wave',
];

export default async function handler(request: Request): Promise<Response> {
  if (request.method !== 'POST') {
    return new Response('Method not allowed', { status: 405 });
  }

  try {
    if (!process.env.BLOB_READ_WRITE_TOKEN) {
      return Response.json(
        { error: 'Configure a Vercel Blob read-write token for this project.' },
        { status: 503 },
      );
    }

    const body = (await request.json()) as HandleUploadBody;
    const response = await handleUpload({
      body,
      request,
      onBeforeGenerateToken: async (pathname) => {
        const requestUrl = new URL(request.url);
        const origin = request.headers.get('origin');
        if (origin && new URL(origin).origin !== requestUrl.origin) {
          throw new Error('Upload requests must come from this site.');
        }

        const sessionCookie = request.headers.get('cookie');
        if (!sessionCookie) {
          throw new Error('Log in and verify your email before uploading.');
        }

        const authorization = await fetch(
          new URL('/beats/blob-upload-authorize/', requestUrl),
          {
            headers: { cookie: sessionCookie },
            redirect: 'manual',
            cache: 'no-store',
          },
        );
        if (authorization.status !== 200) {
          throw new Error('Log in and verify your email before uploading.');
        }

        const isAudio = /^tracks\/[^/]+\.(mp3|ogg|wav)$/i.test(pathname);
        const isVideo = /^videos\/[^/]+\.(mp4|webm|ogv)$/i.test(pathname);
        if (!isAudio && !isVideo) {
          throw new Error('Choose a supported audio or video file.');
        }

        return {
          allowedContentTypes: isAudio ? ALLOWED_AUDIO_TYPES : ALLOWED_VIDEO_TYPES,
          addRandomSuffix: true,
          maximumSizeInBytes: isAudio
            ? MAX_AUDIO_SIZE_BYTES
            : MAX_VIDEO_SIZE_BYTES,
        };
      },
    });

    return Response.json(response);
  } catch (error) {
    const message =
      error instanceof Error ? error.message : 'The audio upload failed.';
    return Response.json({ error: message }, { status: 400 });
  }
}
