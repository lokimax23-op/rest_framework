import { upload } from '@vercel/blob/client';

document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('bloodbeatUploadForm');
    if (!form || form.dataset.directBlobUpload !== 'true') return;

    const fileInput = form.querySelector('input[type="file"]');
    const audioUrlInput = form.querySelector('input[name="audio_url"]');
    const status = document.getElementById('bloodbeatUploadStatus');
    const submitButton = form.querySelector('button[type="submit"]');
    const maxBytes = Number(form.dataset.uploadMaxBytes);
    let uploading = false;

    if (!fileInput || !audioUrlInput || !status || !submitButton) return;

    form.addEventListener('submit', async (event) => {
        const file = fileInput.files?.[0];
        if (!file) return;

        event.preventDefault();
        if (uploading) return;
        if (file.size > maxBytes) {
            status.hidden = false;
            status.textContent = 'Audio files must be 50 MB or smaller.';
            return;
        }

        const extension = file.name.split('.').pop()?.toLowerCase();
        const contentTypes = {
            mp3: 'audio/mpeg',
            ogg: 'audio/ogg',
            wav: 'audio/wav',
        };
        if (!extension || !contentTypes[extension]) {
            status.hidden = false;
            status.textContent = 'Choose an MP3, OGG, or WAV audio file.';
            return;
        }

        const safeStem = file.name
            .replace(/\.[^.]+$/, '')
            .replace(/[^a-zA-Z0-9_-]/g, '_')
            .replace(/^\.+/, '')
            .slice(0, 120);
        const safeName = `${safeStem || 'track'}.${extension}`;
        const uploadFile = new File([file], safeName, {
            type: contentTypes[extension],
        });

        uploading = true;
        submitButton.disabled = true;
        status.hidden = false;
        status.textContent = 'Preparing direct upload...';

        try {
            const blob = await upload(`tracks/${safeName}`, uploadFile, {
                access: 'public',
                handleUploadUrl: form.dataset.uploadEndpoint,
                onUploadProgress: ({ percentage }) => {
                    status.textContent = `Uploading audio: ${Math.round(percentage)}%`;
                },
            });

            audioUrlInput.value = blob.url;
            fileInput.value = '';
            status.textContent = 'Upload complete. Saving track...';
            HTMLFormElement.prototype.submit.call(form);
        } catch (error) {
            status.textContent =
                error instanceof Error
                    ? error.message
                    : 'Audio upload failed. Please try again.';
            submitButton.disabled = false;
            uploading = false;
        }
    });
});
