import re

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import transaction
from django.db.models import F, Q
from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_POST

from .models import (
    AUDIO_UPLOAD_MAX_FILE_BYTES,
    VIDEO_UPLOAD_MAX_FILE_BYTES,
    VIDEO_THUMBNAIL_MAX_FILE_BYTES,
    DemonVideo,
    GameRepo,
    InfernalTrack,
    PulsePost,
)
from .profile_storage import ImageStorageError
from .supabase_storage import media_upload_sign


class PulsePostForm(forms.ModelForm):
    class Meta:
        model = PulsePost
        fields = ('content', 'tag')
        widgets = {
            'content': forms.Textarea(
                attrs={
                    'rows': 3,
                    'maxlength': 500,
                    'placeholder': 'Broadcast a devlog, shader breakthrough, or midnight thought...',
                }
            ),
            'tag': forms.TextInput(
                attrs={'placeholder': 'devlog, shader, ost, release'}
            ),
        }

    def clean_tag(self):
        raw = self.cleaned_data.get('tag', '').strip().lstrip('#').lower()
        cleaned = re.sub(r'[^a-z0-9_-]', '', raw)
        return cleaned or 'devlog'


class DemonVideoForm(forms.ModelForm):
    video_file = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(
            attrs={'accept': '.mp4,.webm,.ogv,video/mp4,video/webm,video/ogg'}
        ),
        help_text=(
            'Upload an MP4, WebM, or OGV file up to 500 MB. '
            'When configured, the file uploads directly to Supabase Storage. '
            'If both a file and URL are provided, the uploaded file is used.'
        ),
    )
    thumbnail = forms.ImageField(
        required=False,
        validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'webp'])],
        widget=forms.ClearableFileInput(
            attrs={'accept': 'image/jpeg,image/png,image/webp'}
        ),
        help_text='Optional JPEG, PNG, or WebP thumbnail; maximum size 5 MB.',
    )

    class Meta:
        model = DemonVideo
        fields = (
            'title',
            'category',
            'duration_label',
            'video_file',
            'thumbnail',
            'video_url',
            'description',
        )
        widgets = {
            'title': forms.TextInput(
                attrs={'placeholder': 'Boss Phase II AI State Machine'}
            ),
            'category': forms.TextInput(
                attrs={'placeholder': 'Devlog, Trailer, Shader Breakdown, Live Jam'}
            ),
            'duration_label': forms.TextInput(
                attrs={
                    'placeholder': 'Auto-detected from video',
                    'autocomplete': 'off',
                }
            ),
            'video_url': forms.URLInput(
                attrs={'placeholder': 'Optional YouTube or direct video URL'}
            ),
            'description': forms.Textarea(
                attrs={
                    'rows': 3,
                    'placeholder': 'Describe the build, shader, or boss encounter...',
                }
            ),
        }

    def clean_video_file(self):
        video_file = self.cleaned_data.get('video_file')
        if video_file and video_file.size > VIDEO_UPLOAD_MAX_FILE_BYTES:
            raise ValidationError('Video files must be 500 MB or smaller.')
        return video_file

    def clean_thumbnail(self):
        thumbnail = self.cleaned_data.get('thumbnail')
        if thumbnail and thumbnail.size > VIDEO_THUMBNAIL_MAX_FILE_BYTES:
            raise ValidationError('Video thumbnails must be 5 MB or smaller.')
        return thumbnail


class GameRepoForm(forms.ModelForm):
    class Meta:
        model = GameRepo
        fields = (
            'name',
            'tagline',
            'engine',
            'language',
            'version',
            'readme_snippet',
            'code_snippet',
        )
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'Abyssal Combat Framework'}),
            'tagline': forms.TextInput(
                attrs={'placeholder': 'Deterministic melee combat & parry system'}
            ),
            'engine': forms.TextInput(
                attrs={'placeholder': 'Godot 4, Unreal 5, Unity, Bevy / Rust, Custom C++'}
            ),
            'language': forms.TextInput(attrs={'placeholder': 'GDScript, Rust, C++20, HLSL'}),
            'version': forms.TextInput(attrs={'placeholder': 'v0.1.0-alpha'}),
            'readme_snippet': forms.Textarea(
                attrs={'rows': 3, 'placeholder': 'Overview of architecture and build steps...'}
            ),
            'code_snippet': forms.Textarea(
                attrs={'rows': 5, 'placeholder': 'Paste a core shader or gameplay loop snippet...'}
            ),
        }


class InfernalTrackForm(forms.ModelForm):
    PRESET_CHOICES = (
        ('crimson_boss', 'Crimson Boss (152 BPM Cyber-Metal)'),
        ('cyber_ritual', 'Cyber Ritual (134 BPM Dark Synthwave)'),
        ('hellforge_drive', 'Hellforge Drive (140 BPM Industrial)'),
        ('void_ambient', 'Void Ambient (88 BPM Save Room)'),
    )

    synth_preset = forms.ChoiceField(choices=PRESET_CHOICES)
    audio_file = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(
            attrs={'accept': '.mp3,.ogg,.wav,audio/mpeg,audio/ogg,audio/wav'}
        ),
        help_text=(
            'Upload an MP3, OGG, or WAV file up to 50 MB. '
            'When configured, the file uploads directly to Supabase Storage. '
            'If both a file and URL are provided, the uploaded file is used.'
        ),
    )

    class Meta:
        model = InfernalTrack
        fields = (
            'title',
            'album',
            'genre',
            'bpm',
            'synth_preset',
            'audio_file',
            'audio_url',
        )
        widgets = {
            'title': forms.TextInput(attrs={'placeholder': 'Bloodline Overdrive'}),
            'album': forms.TextInput(attrs={'placeholder': 'Abyssal Sessions'}),
            'genre': forms.TextInput(attrs={'placeholder': 'Dark Synthwave'}),
            'bpm': forms.NumberInput(attrs={'min': 60, 'max': 220}),
            'audio_url': forms.URLInput(
                attrs={
                    'placeholder': (
                        'Direct MP3/OGG/WAV URL (not a YouTube or Spotify page)'
                    )
                }
            ),
        }

    def clean_audio_file(self):
        audio_file = self.cleaned_data.get('audio_file')
        if audio_file and audio_file.size > AUDIO_UPLOAD_MAX_FILE_BYTES:
            raise ValidationError('Audio files must be 50 MB or smaller.')
        return audio_file


def _wants_json(request):
    return (
        request.headers.get('x-requested-with') == 'XMLHttpRequest'
        or 'application/json' in request.headers.get('accept', '')
    )


def pulse_feed(request):
    if request.method == 'POST':
        if not request.user.is_authenticated:
            return redirect('login')
        form = PulsePostForm(request.POST)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.save()
            messages.success(request, 'Pulse broadcast into the LokiSpace feed.')
            return redirect('pulse_feed')
    else:
        form = PulsePostForm()

    active_tag = request.GET.get('tag', '').strip().lstrip('#').lower()
    query = request.GET.get('q', '').strip()
    posts = (
        PulsePost.objects.filter(parent__isnull=True)
        .select_related('author', 'author__profile')
        .prefetch_related('replies__author', 'liked_by', 'reposted_by')
    )
    if active_tag:
        posts = posts.filter(tag__iexact=active_tag)
    if query:
        posts = posts.filter(
            Q(content__icontains=query)
            | Q(tag__icontains=query)
            | Q(author__username__icontains=query)
        )

    trending_tags = (
        PulsePost.objects.filter(parent__isnull=True)
        .exclude(tag='')
        .values_list('tag', flat=True)
        .distinct()[:8]
    )
    return render(
        request,
        'portal/pulse.html',
        {
            'page_title': 'X-Pulse Feed',
            'posts': posts,
            'form': form,
            'active_tag': active_tag,
            'search_query': query,
            'trending_tags': trending_tags,
        },
    )


@login_required
@require_POST
def pulse_reply(request, post_id):
    parent = get_object_or_404(PulsePost, pk=post_id)
    content = request.POST.get('content', '').strip()
    if not content:
        messages.error(request, 'Write a reply before summoning.')
        return redirect('pulse_feed')
    PulsePost.objects.create(
        author=request.user,
        parent=parent,
        content=content[:500],
        tag=parent.tag,
    )
    messages.success(request, 'Reply etched into the thread.')
    return redirect('pulse_feed')


@login_required
@require_POST
def pulse_toggle_like(request, post_id):
    post = get_object_or_404(PulsePost, pk=post_id)
    if post.liked_by.filter(pk=request.user.pk).exists():
        post.liked_by.remove(request.user)
        PulsePost.objects.filter(pk=post.pk, likes_count__gt=0).update(
            likes_count=F('likes_count') - 1
        )
        liked = False
    else:
        post.liked_by.add(request.user)
        PulsePost.objects.filter(pk=post.pk).update(
            likes_count=F('likes_count') + 1
        )
        liked = True
    post.refresh_from_db(fields=['likes_count'])
    if _wants_json(request):
        return JsonResponse({'liked': liked, 'count': post.likes_count})
    return redirect(request.META.get('HTTP_REFERER') or 'pulse_feed')


@login_required
@require_POST
def pulse_toggle_repost(request, post_id):
    post = get_object_or_404(PulsePost, pk=post_id)
    if post.reposted_by.filter(pk=request.user.pk).exists():
        post.reposted_by.remove(request.user)
        PulsePost.objects.filter(pk=post.pk, reposts_count__gt=0).update(
            reposts_count=F('reposts_count') - 1
        )
        reposted = False
    else:
        post.reposted_by.add(request.user)
        PulsePost.objects.filter(pk=post.pk).update(
            reposts_count=F('reposts_count') + 1
        )
        reposted = True
    post.refresh_from_db(fields=['reposts_count'])
    if _wants_json(request):
        return JsonResponse({'reposted': reposted, 'count': post.reposts_count})
    return redirect(request.META.get('HTTP_REFERER') or 'pulse_feed')


def streams_hub(request):
    if request.method == 'POST':
        if not request.user.is_authenticated:
            return redirect('login')
        form = DemonVideoForm(request.POST, request.FILES)
        if form.is_valid():
            video = form.save(commit=False)
            video.creator = request.user
            try:
                with transaction.atomic():
                    video.save()
            except ImageStorageError as error:
                form.add_error('thumbnail', str(error))
            else:
                messages.success(request, 'Stream published to DemonTube.')
                return redirect('streams_hub')
    else:
        form = DemonVideoForm()

    active_category = request.GET.get('category', '').strip()
    query = request.GET.get('q', '').strip()
    videos = DemonVideo.objects.select_related('creator')
    if active_category:
        videos = videos.filter(category__iexact=active_category)
    if query:
        videos = videos.filter(
            Q(title__icontains=query)
            | Q(description__icontains=query)
            | Q(category__icontains=query)
        )

    categories = (
        DemonVideo.objects.exclude(category='')
        .values_list('category', flat=True)
        .distinct()
    )
    return render(
        request,
        'portal/streams.html',
        {
            'page_title': 'DemonTube Streams',
            'videos': videos,
            'form': form,
            'active_category': active_category,
            'search_query': query,
            'categories': categories,
            'direct_supabase_upload': settings.SUPABASE_MEDIA_ENABLED,
            'video_upload_max_file_bytes': VIDEO_UPLOAD_MAX_FILE_BYTES,
        },
    )


@require_POST
def stream_watch(request, video_id):
    video = get_object_or_404(DemonVideo, pk=video_id)
    DemonVideo.objects.filter(pk=video.pk).update(
        views_count=F('views_count') + 1
    )
    video.refresh_from_db(fields=['views_count'])
    return JsonResponse(
        {
            'id': video.pk,
            'title': video.title,
            'creator': video.creator.get_full_name() or video.creator.username,
            'category': video.category,
            'description': video.description,
            'video_url': video.playback_url,
            'accent_color': video.accent_color,
            'views_count': video.views_count,
        }
    )


def forge_hub(request):
    if request.method == 'POST':
        if not request.user.is_authenticated:
            return redirect('login')
        form = GameRepoForm(request.POST)
        if form.is_valid():
            repo = form.save(commit=False)
            repo.owner = request.user
            base_slug = slugify(repo.name) or 'hellforge-repo'
            candidate = base_slug
            counter = 1
            while GameRepo.objects.filter(slug=candidate).exists():
                counter += 1
                candidate = f'{base_slug}-{counter}'
            repo.slug = candidate
            repo.save()
            messages.success(request, f'Repository {repo.slug} forged.')
            return redirect('forge_repo_detail', slug=repo.slug)
    else:
        form = GameRepoForm()

    active_engine = request.GET.get('engine', '').strip()
    query = request.GET.get('q', '').strip()
    repos = GameRepo.objects.select_related('owner').prefetch_related('starred_by')
    if active_engine:
        repos = repos.filter(engine__iexact=active_engine)
    if query:
        repos = repos.filter(
            Q(name__icontains=query)
            | Q(tagline__icontains=query)
            | Q(engine__icontains=query)
            | Q(language__icontains=query)
        )

    engines = (
        GameRepo.objects.exclude(engine='')
        .values_list('engine', flat=True)
        .distinct()
    )
    return render(
        request,
        'portal/forge.html',
        {
            'page_title': 'HellForge Game Repos',
            'repos': repos,
            'form': form,
            'active_engine': active_engine,
            'search_query': query,
            'engines': engines,
        },
    )


def forge_repo_detail(request, slug):
    repo = get_object_or_404(
        GameRepo.objects.select_related('owner').prefetch_related('starred_by'),
        slug=slug,
    )
    is_starred = bool(
        request.user.is_authenticated
        and repo.starred_by.filter(pk=request.user.pk).exists()
    )
    return render(
        request,
        'portal/forge_detail.html',
        {
            'page_title': f'{repo.owner.username}/{repo.slug}',
            'repo': repo,
            'is_starred': is_starred,
        },
    )


@login_required
@require_POST
def forge_repo_star(request, slug):
    repo = get_object_or_404(GameRepo, slug=slug)
    if repo.starred_by.filter(pk=request.user.pk).exists():
        repo.starred_by.remove(request.user)
        GameRepo.objects.filter(pk=repo.pk, stars_count__gt=0).update(
            stars_count=F('stars_count') - 1
        )
        starred = False
    else:
        repo.starred_by.add(request.user)
        GameRepo.objects.filter(pk=repo.pk).update(
            stars_count=F('stars_count') + 1
        )
        starred = True
    repo.refresh_from_db(fields=['stars_count'])
    if _wants_json(request):
        return JsonResponse({'starred': starred, 'count': repo.stars_count})
    return redirect(request.META.get('HTTP_REFERER') or 'forge_repo_detail', slug=repo.slug)


def beats_hub(request):
    if request.method == 'POST':
        if not request.user.is_authenticated:
            return redirect('login')
        form = InfernalTrackForm(request.POST, request.FILES)
        if form.is_valid():
            track = form.save(commit=False)
            track.artist = request.user
            track.save()
            messages.success(request, 'Track mastered into BloodBeat.')
            return redirect('beats_hub')
    else:
        form = InfernalTrackForm()

    active_genre = request.GET.get('genre', '').strip()
    tracks = InfernalTrack.objects.select_related('artist')
    if active_genre:
        tracks = tracks.filter(genre__iexact=active_genre)

    genres = (
        InfernalTrack.objects.exclude(genre='')
        .values_list('genre', flat=True)
        .distinct()
    )
    return render(
        request,
        'portal/beats.html',
        {
            'page_title': 'BloodBeat Audio',
            'tracks': tracks,
            'form': form,
            'active_genre': active_genre,
            'genres': genres,
            'direct_supabase_upload': settings.SUPABASE_MEDIA_ENABLED,
            'audio_upload_max_file_bytes': AUDIO_UPLOAD_MAX_FILE_BYTES,
        },
    )


def _track_audio_file_response(track, *, as_attachment=False):
    if not track.audio_file:
        return JsonResponse(
            {'detail': 'This track has no uploaded audio file.'},
            status=404,
        )

    content_types = {
        '.mp3': 'audio/mpeg',
        '.ogg': 'audio/ogg',
        '.wav': 'audio/wav',
    }
    extension = track.audio_file.name.rsplit('.', 1)[-1].lower()
    filename = track.audio_file.name.rsplit('/', 1)[-1]
    return FileResponse(
        track.audio_file.open('rb'),
        content_type=content_types.get(
            f'.{extension}',
            'application/octet-stream',
        ),
        filename=filename,
        as_attachment=as_attachment,
    )


@require_GET
def beat_audio(request, track_id):
    track = get_object_or_404(InfernalTrack, pk=track_id)
    return _track_audio_file_response(track)


@require_GET
def beat_download(request, track_id):
    track = get_object_or_404(InfernalTrack, pk=track_id)
    return _track_audio_file_response(track, as_attachment=True)


@require_POST
def beat_play(request, track_id):
    track = get_object_or_404(InfernalTrack, pk=track_id)
    InfernalTrack.objects.filter(pk=track.pk).update(
        plays_count=F('plays_count') + 1
    )
    track.refresh_from_db(fields=['plays_count'])
    return JsonResponse(
        {
            'id': track.pk,
            'title': track.title,
            'artist': track.artist.get_full_name() or track.artist.username,
            'album': track.album,
            'genre': track.genre,
            'bpm': track.bpm,
            'duration_seconds': track.duration_seconds,
            'synth_preset': track.synth_preset,
            'audio_url': track.playback_url,
            'plays_count': track.plays_count,
        }
    )
