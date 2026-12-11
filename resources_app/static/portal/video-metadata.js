document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('demonTubeUploadForm');
    const fileInput = form?.querySelector('input[name="video_file"]');
    const urlInput = form?.querySelector('input[name="video_url"]');
    const durationInput = form?.querySelector('input[name="duration_label"]');
    const status = document.getElementById('videoDurationStatus');

    if (!form || !fileInput || !urlInput || !durationInput || !status) return;

    const metadataVideo = document.createElement('video');
    metadataVideo.preload = 'metadata';
    let activeObjectUrl = '';
    let sourceVersion = 0;

    const formatDuration = (duration) => {
        const totalSeconds = Math.round(duration);
        const seconds = String(totalSeconds % 60).padStart(2, '0');
        const minutes = Math.floor(totalSeconds / 60) % 60;
        const hours = Math.floor(totalSeconds / 3600);

        return hours
            ? `${hours}:${String(minutes).padStart(2, '0')}:${seconds}`
            : `${Math.floor(totalSeconds / 60)}:${seconds}`;
    };

    const readDuration = (source, objectUrl = '') => {
        const version = ++sourceVersion;
        metadataVideo.onloadedmetadata = () => {
            if (version !== sourceVersion) return;
            if (Number.isFinite(metadataVideo.duration) && metadataVideo.duration > 0) {
                durationInput.value = formatDuration(metadataVideo.duration);
                status.textContent = `Detected video duration: ${durationInput.value}.`;
            } else {
                status.textContent = 'Could not detect duration. Enter it manually.';
            }
            if (objectUrl) URL.revokeObjectURL(objectUrl);
        };
        metadataVideo.onerror = () => {
            if (version !== sourceVersion) return;
            status.textContent = 'Duration could not be detected. Enter it manually (required for some video sites).';
            if (objectUrl) URL.revokeObjectURL(objectUrl);
        };
        metadataVideo.src = source;
        metadataVideo.load();
    };

    fileInput.addEventListener('change', () => {
        const file = fileInput.files?.[0];
        if (activeObjectUrl) URL.revokeObjectURL(activeObjectUrl);
        activeObjectUrl = '';
        durationInput.value = '';
        if (!file) {
            sourceVersion += 1;
            if (urlInput.value.trim()) readDuration(urlInput.value.trim());
            else status.textContent = 'Select a video file or enter a direct video URL.';
            return;
        }
        activeObjectUrl = URL.createObjectURL(file);
        status.textContent = 'Reading video duration…';
        readDuration(activeObjectUrl, activeObjectUrl);
    });

    urlInput.addEventListener('change', () => {
        if (fileInput.files?.length) return;
        durationInput.value = '';
        if (!urlInput.value.trim()) {
            status.textContent = 'Select a video file or enter a direct video URL.';
            return;
        }
        status.textContent = 'Reading video duration…';
        readDuration(urlInput.value.trim());
    });

    if (urlInput.value.trim()) readDuration(urlInput.value.trim());
});
