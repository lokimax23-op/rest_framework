from django.conf import settings
from django.db import migrations


def seed_lokispace_content(apps, schema_editor):
    app_label, model_name = settings.AUTH_USER_MODEL.split('.')
    User = apps.get_model(app_label, model_name)
    PulsePost = apps.get_model('resources_app', 'PulsePost')
    DemonVideo = apps.get_model('resources_app', 'DemonVideo')
    GameRepo = apps.get_model('resources_app', 'GameRepo')
    InfernalTrack = apps.get_model('resources_app', 'InfernalTrack')
    db = schema_editor.connection.alias

    architect, _ = User.objects.using(db).get_or_create(
        username='loki_overlord',
        defaults={
            'first_name': 'Loki',
            'last_name': 'Architect',
            'email': 'architect@lokispace.dev',
            'is_active': True,
            'password': '!',
        },
    )
    soundsmith, _ = User.objects.using(db).get_or_create(
        username='nyx_synth',
        defaults={
            'first_name': 'Nyx',
            'last_name': 'Valen',
            'email': 'nyx@lokispace.dev',
            'is_active': True,
            'password': '!',
        },
    )
    shader_witch, _ = User.objects.using(db).get_or_create(
        username='kael_vulkan',
        defaults={
            'first_name': 'Kael',
            'last_name': 'Draven',
            'email': 'kael@lokispace.dev',
            'is_active': True,
            'password': '!',
        },
    )

    posts = [
        (
            architect,
            'Just pushed v0.9.4-abyss of Crimson Abyss Engine. Volumetric hellfire fog now runs at 144fps on mid-tier GPUs using async compute raymarching.',
            'engine',
            342,
            88,
        ),
        (
            shader_witch,
            'Tip for indie devs: swap linear bloom for dual-kawase blood-halation + subtle chromatic edge tear when boss HP drops below 25%. Instant dread.',
            'shader',
            519,
            127,
        ),
        (
            soundsmith,
            'Dropped the 152 BPM boss-rush synth pack on BloodBeat. Sidechained sub-bass + distorted FM choir hits straight from the void.',
            'ost',
            284,
            64,
        ),
        (
            architect,
            'Nightly build #409 passed determinism tests across Windows & Linux rollback netcode. Who wants a key to the closed abyssal playtest?',
            'netcode',
            195,
            41,
        ),
    ]
    if not PulsePost.objects.using(db).exists():
        for author, content, tag, likes, reposts in posts:
            PulsePost.objects.using(db).create(
                author=author,
                content=content,
                tag=tag,
                likes_count=likes,
                reposts_count=reposts,
            )

    videos = [
        (
            architect,
            'Crimson Abyss — Real-Time Hellfire Raymarching Devlog #14',
            'Breaking down our custom Vulkan compute shader pipeline, GPU particle culling for 1M embers, and boss arena dynamic lighting.',
            'Shader Breakdown',
            '14:28',
            18420,
            '#ff1e42',
        ),
        (
            shader_witch,
            'Nocturne Protocol: Phase III Demon Boss AI Showcase',
            'Watch the adaptive behavior tree counter player dash patterns in real time, synced to dynamic BPM music stems.',
            'Boss Fight',
            '06:51',
            31290,
            '#ff6b2b',
        ),
        (
            soundsmith,
            'Scoring a Cyber-Demon Boss Theme Live in 10 Minutes',
            'Layering analog sawtooth bass, bitcrushed percussion, and gothic choir pads inside the BloodBeat synth rig.',
            'Live Jam',
            '10:12',
            9840,
            '#8b2cf5',
        ),
        (
            architect,
            'Obsidian Roguelike — Official Teaser Trailer (60fps Capture)',
            'Captured in-engine. Procedural catacombs, parry-driven melee combat, and destructible obsidian pillars.',
            'Trailer',
            '02:37',
            54110,
            '#ff1e42',
        ),
    ]
    if not DemonVideo.objects.using(db).exists():
        for creator, title, description, category, duration, views, accent in videos:
            DemonVideo.objects.using(db).create(
                creator=creator,
                title=title,
                description=description,
                category=category,
                duration_label=duration,
                views_count=views,
                accent_color=accent,
            )

    repos = [
        (
            architect,
            'crimson-abyss-engine',
            'Crimson Abyss Engine',
            'Vulkan-backed 3D dark-fantasy game renderer with GPU-driven culling and hot-reloadable HLSL shaders.',
            'Custom C++',
            'C++20 / Vulkan',
            'v0.9.4-abyss',
            'High-performance dark-fantasy renderer built for action RPGs.\nIncludes clustered forward+ lighting, volumetric blood fog, and live shader hot-swap.',
            'void RenderHellfirePass(VkCommandBuffer cmd, const FrameArena& arena) {\n    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_COMPUTE, abyssPipeline);\n    vkCmdPushConstants(cmd, layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(EmberUniforms), &arena.embers);\n    vkCmdDispatch(cmd, (arena.particleCount + 63) / 64, 1, 1);\n}',
            1420,
            218,
        ),
        (
            shader_witch,
            'obsidian-roguelike',
            'Obsidian Roguelike',
            'Fast-paced isometric parry roguelike in Godot 4 with procedural catacomb generation and boss phase scripting.',
            'Godot 4',
            'GDScript',
            'v0.4.2-alpha',
            'Combat-first roguelike template featuring hitstop, input buffering, blood-parry windows, and wave-function catacomb rooms.',
            'func trigger_crimson_parry(attacker: Node3D, impulse: float) -> void:\n\tEngine.time_scale = 0.08\n\temit_signal("blood_parry_landed", attacker.global_position)\n\tawait get_tree().create_timer(0.06, true, false, true).timeout\n\tEngine.time_scale = 1.0',
            894,
            134,
        ),
        (
            architect,
            'hellgate-netcode',
            'Hellgate Rollback Netcode',
            'Deterministic lockstep & rollback networking crate for 60Hz fighting and arena action games.',
            'Bevy / Rust',
            'Rust',
            'v1.2.0',
            'Zero-allocation state snapshots with deterministic fixed-point math and jitter-adaptive frame delay.',
            'pub fn advance_rollback_frame<S: DeterministicState>(world: &mut S, inputs: &[InputMask]) {\n    world.save_snapshot(world.tick());\n    for (slot, input) in inputs.iter().enumerate() {\n        world.apply_player_input(slot, *input);\n    }\n    world.step_physics();\n}',
            1105,
            162,
        ),
        (
            shader_witch,
            'soul-shader-forge',
            'Soul Shader Forge',
            'Library of 40+ demonic dissolve, chromatic glitch, and procedural rune-circle shaders for Unreal 5 & Godot.',
            'Unreal 5',
            'HLSL / GLSL',
            'v2.1.0',
            'Drop-in material functions for hellfire portals, spectral blades, CRT scanline HUDs, and blood-splatter decals.',
            'float runeRing = smoothstep(0.02, 0.0, abs(length(uv) - 0.42));\nfloat pulse = 0.65 + 0.35 * sin(time * 4.2 + atan2(uv.y, uv.x) * 6.0);\nreturn float4(float3(1.0, 0.12, 0.25) * runeRing * pulse * 3.2, runeRing);',
            2048,
            390,
        ),
    ]
    for (
        owner,
        slug,
        name,
        tagline,
        engine,
        language,
        version,
        readme,
        code,
        stars,
        forks,
    ) in repos:
        GameRepo.objects.using(db).get_or_create(
            slug=slug,
            defaults={
                'owner': owner,
                'name': name,
                'tagline': tagline,
                'engine': engine,
                'language': language,
                'version': version,
                'readme_snippet': readme,
                'code_snippet': code,
                'stars_count': stars,
                'forks_count': forks,
            },
        )

    tracks = [
        (
            soundsmith,
            'Bloodline Boss Phase III',
            'Covenant OST',
            'Cyber-Metal Synth',
            152,
            188,
            'crimson_boss',
            48210,
        ),
        (
            soundsmith,
            'Cathedral of Chrome',
            'Abyssal Sessions',
            'Dark Synthwave',
            134,
            214,
            'cyber_ritual',
            36490,
        ),
        (
            architect,
            'Hellforge Overclock',
            'Kernel Panic Vol. 2',
            'Industrial Bass',
            140,
            176,
            'hellforge_drive',
            29140,
        ),
        (
            soundsmith,
            'Voidwalker Save Room',
            'Abyssal Sessions',
            'Dark Ambient',
            88,
            245,
            'void_ambient',
            21880,
        ),
    ]
    if not InfernalTrack.objects.using(db).exists():
        for artist, title, album, genre, bpm, duration, preset, plays in tracks:
            InfernalTrack.objects.using(db).create(
                artist=artist,
                title=title,
                album=album,
                genre=genre,
                bpm=bpm,
                duration_seconds=duration,
                synth_preset=preset,
                plays_count=plays,
            )


class Migration(migrations.Migration):
    dependencies = [
        ('resources_app', '0008_demonvideo_gamerepo_infernaltrack_pulsepost'),
    ]

    operations = [
        migrations.RunPython(seed_lokispace_content, migrations.RunPython.noop),
    ]
