function uploadToSupabase(uploadUrl, file, onProgress) {
    return new Promise((resolve, reject) => {
        const request = new XMLHttpRequest();
        request.open('PUT', uploadUrl);
        request.setRequestHeader('Content-Type', file.type);
        request.upload.addEventListener('progress', (event) => {
            if (event.lengthComputable) {
                onProgress((event.loaded / event.total) * 100);
            }
        });
        request.addEventListener('load', () => {
            if (request.status >= 200 && request.status < 300) {
                resolve();
            } else {
                reject(new Error(`Supabase upload failed (${request.status}).`));
            }
        });
        request.addEventListener('error', () => {
            reject(new Error('Supabase upload failed. Check your connection and try again.'));
        });
        request.send(file);
    });
}

document.addEventListener('DOMContentLoaded', () => {
    const uploadForms = [
        {
            id: 'bloodbeatUploadForm',
            kind: 'audio',
            fileField: 'audio_file',
            urlField: 'audio_url',
            statusId: 'bloodbeatUploadStatus',
            extensions: { mp3: 'audio/mpeg', ogg: 'audio/ogg', wav: 'audio/wav' },
        },
        {
            id: 'demonTubeUploadForm',
            kind: 'video',
            fileField: 'video_file',
            urlField: 'video_url',
            statusId: 'demonTubeUploadStatus',
            extensions: { mp4: 'video/mp4', webm: 'video/webm', ogv: 'video/ogg' },
        },
    ];

    uploadForms.forEach((config) => {
        const form = document.getElementById(config.id);
        if (!form || form.dataset.directSupabaseUpload !== 'true') return;

        const fileInput = form.querySelector(`input[name="${config.fileField}"]`);
        const mediaUrlInput = form.querySelector(`input[name="${config.urlField}"]`);
        const status = document.getElementById(config.statusId);
        const submitButton = form.querySelector('button[type="submit"]');
        const csrfToken = form.querySelector('input[name="csrfmiddlewaretoken"]')?.value;
        const maxBytes = Number(form.dataset.uploadMaxBytes);
        let uploading = false;

        if (!fileInput || !mediaUrlInput || !status || !submitButton) return;

        form.addEventListener('submit', async (event) => {
            const file = fileInput.files?.[0];
            if (!file) return;

            event.preventDefault();
            if (uploading) return;
            if (file.size > maxBytes) {
                status.hidden = false;
                status.textContent = `${config.kind === 'audio' ? 'Audio' : 'Video'} files must be ${config.kind === 'audio' ? '50' : '500'} MB or smaller.`;
                return;
            }

            const extension = file.name.split('.').pop()?.toLowerCase();
            const contentType = config.extensions[extension];
            if (!extension || !contentType) {
                status.hidden = false;
                status.textContent = config.kind === 'audio'
                    ? 'Choose an MP3, OGG, or WAV audio file.'
                    : 'Choose an MP4, WebM, or OGV video file.';
                return;
            }
            if (!csrfToken) {
                status.hidden = false;
                status.textContent = 'The upload form expired. Reload the page and try again.';
                return;
            }

            const safeStem = file.name
                .replace(/\.[^.]+$/, '')
                .replace(/[^a-zA-Z0-9_-]/g, '_')
                .replace(/^\.+/, '')
                .slice(0, 120);
            const safeName = `${safeStem || config.kind}.${extension}`;
            const uploadFile = new File([file], safeName, { type: contentType });

            uploading = true;
            submitButton.disabled = true;
            status.hidden = false;
            status.textContent = 'Preparing Supabase upload...';

            try {
                const signResponse = await fetch(form.dataset.uploadEndpoint, {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': csrfToken,
                    },
                    body: JSON.stringify({
                        kind: config.kind,
                        filename: safeName,
                        contentType,
                        size: file.size,
                    }),
                });
                let signedUpload;
                try {
                    signedUpload = await signResponse.json();
                } catch {
                    throw new Error('Could not prepare the Supabase upload.');
                }
                if (!signResponse.ok) {
                    throw new Error(signedUpload.error || 'Could not prepare the Supabase upload.');
                }

                await uploadToSupabase(signedUpload.uploadUrl, uploadFile, (percentage) => {
                    status.textContent = `Uploading ${config.kind}: ${Math.round(percentage)}%`;
                });

                mediaUrlInput.value = signedUpload.publicUrl;
                fileInput.value = '';
                status.textContent = `Upload complete. Saving ${config.kind}...`;
                HTMLFormElement.prototype.submit.call(form);
            } catch (error) {
                status.textContent = error instanceof Error
                    ? error.message
                    : `${config.kind} upload failed. Please try again.`;
                submitButton.disabled = false;
                uploading = false;
            }
        });
    });
});
