document.addEventListener('DOMContentLoaded', () => {
    const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || '';

    const detectDeviceProfile = () => {
        const ua = navigator.userAgent || '';
        const isIOS = /iPad|iPhone|iPod/i.test(ua)
            || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
        const isAndroid = /Android/i.test(ua);
        const os = isIOS ? 'ios' : isAndroid ? 'android' : 'desktop';

        const memory = Number(navigator.deviceMemory || 0);
        const cores = Number(navigator.hardwareConcurrency || 0);
        const conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
        const saveData = Boolean(conn && conn.saveData);
        const slowNet = Boolean(conn && ['slow-2g', '2g'].includes(conn.effectiveType));
        const dpr = window.devicePixelRatio || 1;
        const isSmallScreen = window.innerWidth <= 960;

        let tier = 'high';
        if (
            saveData
            || slowNet
            || (memory > 0 && memory <= 3)
            || (cores > 0 && cores <= 4 && isSmallScreen)
            || (isIOS && dpr < 2.5 && Math.min(window.screen.width, window.screen.height) <= 375)
        ) {
            tier = 'low';
        } else if (
            (memory > 0 && memory <= 4)
            || (cores > 0 && cores <= 6 && isSmallScreen)
            || (isAndroid && memory === 0 && dpr <= 2)
        ) {
            tier = 'mid';
        }

        document.documentElement.dataset.os = os;
        document.documentElement.dataset.deviceTier = tier;
        return { os, tier, dpr };
    };

    const deviceProfile = detectDeviceProfile();
    const themeColorMeta = document.querySelector('meta[name="theme-color"]');
    const THEME_META_COLORS = {
        good: '#f4f6fb',
        bad: '#07050b',
        mosh: '#0c0c0c',
        silver: '#0d1117',
        red: '#0b0305',
        korn: '#0d0812',
        knot: '#0d0d0d',
        hate: '#090b04',
        blood: '#090204',
        nino: '#0d0603',
        loki: '#030002',
    };

    const themeToggle = document.querySelector('.theme-toggle');
    const themeChoices = document.querySelectorAll('.js-select-theme[data-theme-choice]');
    const themes = [
        'good',
        'bad',
        'mosh',
        'silver',
        'red',
        'korn',
        'knot',
        'hate',
        'blood',
        'nino',
        'loki',
    ];
    const themeLabels = {
        silver: 'Silver',
        red: 'Red',
        korn: 'Korn',
        knot: 'Knot',
        hate: 'Hate',
        blood: 'Blood',
        nino: 'Nino',
        good: 'Good Mode',
        bad: 'Bad Mode',
        mosh: 'Mosh Mode',
        loki: 'Loki',
    };
    const brandNames = [
        { pattern: /\b(?:HellForge|DevForge)\b/gi, good: 'DevForge', bad: 'HellForge' },
        { pattern: /\b(?:DemonTube|Noxis)\b/gi, good: 'Noxis', bad: 'DemonTube' },
        { pattern: /\b(?:BloodBeat|LokiBeat)\b/gi, good: 'LokiBeat', bad: 'BloodBeat' },
    ];
    const applyThemeBrandNames = (theme) => {
        const labelSet =
            ['red', 'bad', 'loki', 'blood', 'mosh'].includes(theme)
                ? 'bad'
                : 'good';
        const replaceNames = (value) => brandNames.reduce(
            (text, brand) => text.replace(brand.pattern, brand[labelSet]),
            value
        );
        const textWalker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        let textNode;
        while ((textNode = textWalker.nextNode())) {
            if (!textNode.parentElement.closest('script, style')) {
                textNode.nodeValue = replaceNames(textNode.nodeValue);
            }
        }
        document.querySelectorAll(
            '[aria-label], [title], [placeholder], [alt], [data-text], [data-title], [data-description]'
        ).forEach((element) => {
            for (const attribute of [
                'aria-label',
                'title',
                'placeholder',
                'alt',
                'data-text',
                'data-title',
                'data-description',
            ]) {
                if (element.hasAttribute(attribute)) {
                    element.setAttribute(attribute, replaceNames(element.getAttribute(attribute)));
                }
            }
        });
        document.querySelectorAll('meta[content]').forEach((element) => {
            element.content = replaceNames(element.content);
        });
        document.title = replaceNames(document.title);
    };

    let triggerThemeBurst = null;

    const setTheme = (theme, animateSwitch = false) => {
        const activeTheme = themes.includes(theme) ? theme : 'good';
        const currentIndex = themes.indexOf(activeTheme);
        const nextTheme = themes[(currentIndex + 1) % themes.length];
        if (animateSwitch && !prefersReducedMotion) {
            document.documentElement.classList.remove('is-theme-switching');
            void document.documentElement.offsetWidth;
            document.documentElement.classList.add('is-theme-switching');
            window.setTimeout(() => {
                document.documentElement.classList.remove('is-theme-switching');
            }, 420);
        }
        document.documentElement.dataset.theme = activeTheme;
        if (themeColorMeta) {
            themeColorMeta.setAttribute('content', THEME_META_COLORS[activeTheme] || '#07050b');
        }
        if (['silver', 'red', 'korn', 'knot', 'hate', 'blood', 'nino'].includes(activeTheme)) {
            document.documentElement.classList.add('horror-theme');
        } else {
            document.documentElement.classList.remove('horror-theme');
        }
        document.documentElement.classList.toggle('loki-theme', activeTheme === 'loki');
        applyThemeBrandNames(activeTheme);
        if (themeToggle) {
            themeToggle.setAttribute(
                'aria-label',
                `Current mode: ${themeLabels[activeTheme]}. Switch to ${themeLabels[nextTheme]}`
            );
            themeToggle.textContent = themeLabels[activeTheme];
        }
        themeChoices.forEach((choice) => {
            const selected = choice.dataset.themeChoice === activeTheme;
            choice.classList.toggle('is-active', selected);
            choice.setAttribute('aria-pressed', String(selected));
        });
        try {
            localStorage.setItem('lokispace-theme', activeTheme);
        } catch (error) {
            console.warn('LokiSpace could not save the appearance setting.', error);
        }
        if (animateSwitch && typeof triggerThemeBurst === 'function') {
            triggerThemeBurst();
        }
    };

    setTheme(document.documentElement.dataset.theme, false);
    themeToggle?.addEventListener('click', () => {
        const currentIndex = themes.indexOf(document.documentElement.dataset.theme);
        setTheme(themes[(currentIndex + 1) % themes.length], true);
    });
    themeChoices.forEach((choice) => {
        choice.addEventListener('click', () => {
            setTheme(choice.dataset.themeChoice, true);
        });
    });

    document.querySelectorAll('video.js-video-thumbnail-preview').forEach((preview) => {
        const selectPreviewFrame = () => {
            if (!Number.isFinite(preview.duration) || preview.duration <= 0) return;
            preview.currentTime = Math.min(1, preview.duration / 2);
        };
        preview.addEventListener('loadedmetadata', selectPreviewFrame, { once: true });
        preview.addEventListener('seeked', () => preview.pause(), { once: true });
        preview.addEventListener('error', () => {
            preview.hidden = true;
        }, { once: true });
        if (preview.readyState >= HTMLMediaElement.HAVE_METADATA) {
            selectPreviewFrame();
        }
    });

    // 1. Mobile Navigation Drawer
    const menuToggle = document.querySelector('.nav-menu-toggle');
    const navWrap = menuToggle?.closest('.nav-wrap');
    const mainNavigation = menuToggle
        ? document.getElementById(menuToggle.getAttribute('aria-controls'))
        : null;

    if (menuToggle && navWrap && mainNavigation) {
        const setMenuOpen = (isOpen) => {
            navWrap.classList.toggle('is-menu-open', isOpen);
            mainNavigation.inert =
                !isOpen && window.matchMedia('(max-width: 960px)').matches;
            menuToggle.setAttribute('aria-expanded', String(isOpen));
            menuToggle.setAttribute(
                'aria-label',
                isOpen ? 'Close navigation menu' : 'Open navigation menu'
            );
            const label = menuToggle.querySelector('.nav-menu-label');
            if (label) label.textContent = isOpen ? 'Close' : 'Menu';
        };

        navWrap.classList.add('menu-ready');
        setMenuOpen(false);
        menuToggle.addEventListener('click', () => {
            setMenuOpen(menuToggle.getAttribute('aria-expanded') !== 'true');
        });
        mainNavigation.addEventListener('click', (event) => {
            if (event.target.closest('a')) setMenuOpen(false);
        });
        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape' && menuToggle.getAttribute('aria-expanded') === 'true') {
                setMenuOpen(false);
                menuToggle.focus();
            }
        });
        window.matchMedia('(min-width: 961px)').addEventListener('change', () => {
            setMenuOpen(false);
        });
    }

    // 2. Hellfire Ember & Ash Canvas
    const emberCanvas = document.getElementById('demonCanvas');
    if (emberCanvas && !prefersReducedMotion) {
        const ctx = emberCanvas.getContext('2d', { alpha: true });
        const embers = [];
        const pointer = { x: -999, y: -999 };
        const tierConfig = {
            low: { count: 18, max: 36, dprCap: 1, glowScale: 0, frameInterval: 33 },
            mid: { count: 32, max: 64, dprCap: 1.5, glowScale: 0.45, frameInterval: 16 },
            high: { count: 48, max: 120, dprCap: 2, glowScale: 1, frameInterval: 0 },
        }[deviceProfile.tier];

        let viewportW = window.innerWidth;
        let viewportH = window.innerHeight;
        const resize = () => {
            viewportW = window.innerWidth;
            viewportH = window.innerHeight;
            const dpr = Math.min(window.devicePixelRatio || 1, tierConfig.dprCap);
            emberCanvas.width = Math.floor(viewportW * dpr);
            emberCanvas.height = Math.floor(viewportH * dpr);
            emberCanvas.style.width = `${viewportW}px`;
            emberCanvas.style.height = `${viewportH}px`;
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        };
        resize();
        window.addEventListener('resize', resize, { passive: true });

        const THEME_PARTICLES = {
            good: ['#6546d7', '#087e9a', '#d66b45'],
            bad: ['#ff1e42', '#9333ea', '#ff6b2b', '#ff9b54'],
            silver: ['#b8c3cd', '#eef2f5', '#67e8f9'],
            red: ['#e42336', '#ff4d6d', '#990f1d'],
            korn: ['#a35ee0', '#cfb3ed', '#bec549'],
            knot: ['#c86a3f', '#96a1a9', '#d6dcdf'],
            hate: ['#bec549', '#e8df9b', '#7aff4f'],
            blood: ['#b0152b', '#ed4e54', '#5e0b19'],
            nino: ['#cb6636', '#edb16f', '#ff6b2b'],
            mosh: ['#e11d2e', '#ff6a3d', '#b7b7b7'],
            loki: ['#ff002b', '#ff5a00', '#ff1e42', '#990018'],
        };

        const THEME_MOTION = {
            good: { shape: 'orb', dir: 'up', speed: 0.75, drift: 0.35, gravity: 0, glow: 14 },
            bad: { shape: 'spark', dir: 'up', speed: 1.25, drift: 0.55, gravity: 0, glow: 12 },
            mosh: { shape: 'shard', dir: 'diagonal', speed: 1.65, drift: 0.9, gravity: 0.015, glow: 6 },
            silver: { shape: 'streak', dir: 'across', speed: 1.45, drift: 0.12, gravity: 0, glow: 12 },
            red: { shape: 'drop', dir: 'down', speed: 1.35, drift: 0.08, gravity: 0.02, glow: 8 },
            korn: { shape: 'square', dir: 'jitter', speed: 1.15, drift: 1.2, gravity: 0, glow: 6 },
            knot: { shape: 'spark', dir: 'down', speed: 1.1, drift: 0.45, gravity: 0.035, glow: 9 },
            hate: { shape: 'ring', dir: 'up', speed: 0.95, drift: 0.6, gravity: -0.005, glow: 14 },
            blood: { shape: 'diamond', dir: 'float', speed: 0.65, drift: 0.45, gravity: 0.006, glow: 12 },
            nino: { shape: 'orb', dir: 'up', speed: 1.05, drift: 0.3, gravity: -0.01, glow: 15 },
            loki: { shape: 'rune', dir: 'vortex', speed: 1.6, drift: 0.85, gravity: -0.012, glow: 16 },
        };

        const spawnEmber = (x, y, burst = false) => {
            const activeTheme = document.documentElement.dataset.theme || 'good';
            const palette = THEME_PARTICLES[activeTheme] || THEME_PARTICLES.good;
            const motion = THEME_MOTION[activeTheme] || THEME_MOTION.good;
            const speedBoost = motion.speed * (burst ? 1.35 : 1);
            let spawnX = x;
            let spawnY = y;
            let vx = (Math.random() - 0.5) * (burst ? 2.8 : 0.8) * speedBoost;
            let vy = -(Math.random() * (burst ? 2.6 : 1.4) + 0.5) * speedBoost;

            if (!burst) {
                if (motion.dir === 'down') {
                    spawnY = -Math.random() * 60;
                    vy = (Math.random() * 1.4 + 0.7) * speedBoost;
                } else if (motion.dir === 'across') {
                    spawnX = -Math.random() * 60;
                    spawnY = Math.random() * viewportH;
                    vx = (Math.random() * 1.8 + 0.9) * speedBoost;
                    vy = (Math.random() - 0.5) * 0.4;
                } else if (motion.dir === 'diagonal') {
                    spawnX = Math.random() * viewportW;
                    spawnY = viewportH + Math.random() * 40;
                    vx = (Math.random() > 0.5 ? 1 : -1) * (Math.random() * 1.2 + 0.6) * speedBoost;
                    vy = -(Math.random() * 1.6 + 0.8) * speedBoost;
                } else if (motion.dir === 'float') {
                    spawnY = Math.random() * viewportH;
                    vy = (Math.random() - 0.35) * 0.7 * speedBoost;
                }
            }

            return {
                x: spawnX ?? Math.random() * viewportW,
                y: spawnY ?? viewportH + Math.random() * 60,
                vx,
                vy,
                angle: Math.random() * Math.PI * 2,
                spin: (Math.random() - 0.5) * 0.09,
                size: Math.random() * (burst ? 3.2 : 2.6) + (activeTheme === 'loki' ? 1.2 : 0.9),
                alpha: Math.random() * 0.6 + (activeTheme === 'loki' || activeTheme === 'good' ? 0.3 : 0.25),
                life: burst ? 52 : 220 + Math.random() * 140,
                maxLife: burst ? 52 : 300,
                color: palette[Math.floor(Math.random() * palette.length)],
            };
        };

        triggerThemeBurst = () => {
            const cx = viewportW * 0.5;
            const cy = viewportH * 0.35;
            const burstCount = deviceProfile.tier === 'low' ? 8 : 20;
            for (let i = 0; i < burstCount; i++) {
                if (embers.length < tierConfig.max) {
                    embers.push(spawnEmber(cx + (Math.random() - 0.5) * 140, cy + (Math.random() - 0.5) * 90, true));
                }
            }
        };

        for (let i = 0; i < tierConfig.count; i++) {
            const e = spawnEmber();
            e.y = Math.random() * viewportH;
            embers.push(e);
        }

        window.addEventListener('pointermove', (event) => {
            if (event.pointerType === 'touch') return;
            pointer.x = event.clientX;
            pointer.y = event.clientY;
            if (Math.random() < 0.35 && embers.length < tierConfig.max) {
                embers.push(spawnEmber(pointer.x, pointer.y, true));
            }
        }, { passive: true });

        window.addEventListener(
            'pointerdown',
            (event) => {
                if (event.pointerType !== 'touch' || deviceProfile.tier === 'low') return;
                for (let i = 0; i < 6; i++) {
                    if (embers.length < tierConfig.max) {
                        embers.push(spawnEmber(event.clientX, event.clientY, true));
                    }
                }
            },
            { passive: true }
        );

        let lastFrameAt = 0;
        let rafId = null;

        const tickEmbers = (now = 0) => {
            if (document.hidden) {
                rafId = null;
                return;
            }
            if (tierConfig.frameInterval && now - lastFrameAt < tierConfig.frameInterval) {
                rafId = requestAnimationFrame(tickEmbers);
                return;
            }
            lastFrameAt = now;
            const activeTheme = document.documentElement.dataset.theme || 'good';
            const motion = THEME_MOTION[activeTheme] || THEME_MOTION.good;
            const blurAmount = motion.glow * tierConfig.glowScale;
            ctx.clearRect(0, 0, viewportW, viewportH);
            for (let i = embers.length - 1; i >= 0; i--) {
                const e = embers[i];
                if (motion.dir === 'vortex') {
                    e.x += e.vx + Math.sin(e.y * 0.025 + e.angle) * motion.drift;
                } else if (motion.dir === 'jitter') {
                    e.x += e.vx + (Math.random() - 0.5) * motion.drift;
                } else {
                    e.x += e.vx + Math.sin(e.y * 0.015) * motion.drift;
                }
                e.vy += motion.gravity;
                e.y += e.vy;
                e.angle += e.spin;
                e.life -= 1;
                const fade = Math.max(0, Math.min(1, e.life / (e.maxLife * 0.35)));
                ctx.globalAlpha = e.alpha * fade;
                ctx.fillStyle = e.color;
                ctx.strokeStyle = e.color;
                if (blurAmount > 0) {
                    ctx.shadowColor = e.color;
                    ctx.shadowBlur = blurAmount;
                } else {
                    ctx.shadowBlur = 0;
                }

                if (motion.shape === 'streak') {
                    ctx.lineWidth = Math.max(1, e.size * 0.55);
                    ctx.beginPath();
                    ctx.moveTo(e.x, e.y);
                    ctx.lineTo(e.x - e.vx * 6, e.y - e.vy * 6);
                    ctx.stroke();
                } else if (motion.shape === 'drop') {
                    ctx.lineWidth = Math.max(1.2, e.size * 0.6);
                    ctx.beginPath();
                    ctx.moveTo(e.x, e.y);
                    ctx.lineTo(e.x, e.y - e.size * 4.2);
                    ctx.stroke();
                } else if (motion.shape === 'square') {
                    ctx.save();
                    ctx.translate(e.x, e.y);
                    ctx.rotate(e.angle);
                    ctx.fillRect(-e.size, -e.size, e.size * 2, e.size * 2);
                    ctx.restore();
                } else if (motion.shape === 'shard') {
                    ctx.save();
                    ctx.translate(e.x, e.y);
                    ctx.rotate(e.angle);
                    ctx.beginPath();
                    ctx.moveTo(0, -e.size * 1.6);
                    ctx.lineTo(e.size * 1.1, e.size);
                    ctx.lineTo(-e.size * 1.1, e.size * 0.6);
                    ctx.closePath();
                    ctx.fill();
                    ctx.restore();
                } else if (motion.shape === 'ring') {
                    ctx.lineWidth = 1.4;
                    ctx.beginPath();
                    ctx.arc(e.x, e.y, e.size * 1.35, 0, Math.PI * 2);
                    ctx.stroke();
                } else if (motion.shape === 'diamond' || motion.shape === 'rune') {
                    ctx.save();
                    ctx.translate(e.x, e.y);
                    ctx.rotate(e.angle);
                    ctx.beginPath();
                    ctx.moveTo(0, -e.size * 1.5);
                    ctx.lineTo(e.size * 1.1, 0);
                    ctx.lineTo(0, e.size * 1.5);
                    ctx.lineTo(-e.size * 1.1, 0);
                    ctx.closePath();
                    if (motion.shape === 'rune') {
                        ctx.lineWidth = 1.2;
                        ctx.stroke();
                    } else {
                        ctx.fill();
                    }
                    ctx.restore();
                } else {
                    ctx.beginPath();
                    ctx.arc(e.x, e.y, e.size, 0, Math.PI * 2);
                    ctx.fill();
                }

                const outOfBounds =
                    e.y < -40 ||
                    e.y > viewportH + 60 ||
                    e.x < -60 ||
                    e.x > viewportW + 60;
                if (e.life <= 0 || outOfBounds) {
                    embers[i] = spawnEmber();
                }
            }
            ctx.globalAlpha = 1;
            ctx.shadowBlur = 0;
            rafId = requestAnimationFrame(tickEmbers);
        };
        rafId = requestAnimationFrame(tickEmbers);
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden && rafId === null) {
                rafId = requestAnimationFrame(tickEmbers);
            }
        });
    }

    // 3. 3D Card Tilt & Pointer Spotlight (Desktop / Fine Pointer)
    const supportsHoverTilt = window.matchMedia('(hover: hover) and (pointer: fine)').matches;
    if (!prefersReducedMotion && supportsHoverTilt) {
        document.querySelectorAll('.tilt-card').forEach((card) => {
            card.addEventListener('pointermove', (event) => {
                if (event.pointerType === 'touch') return;
                const rect = card.getBoundingClientRect();
                const px = (event.clientX - rect.left) / rect.width;
                const py = (event.clientY - rect.top) / rect.height;
                card.style.setProperty('--mx', `${px * 100}%`);
                card.style.setProperty('--my', `${py * 100}%`);
                const rx = (0.5 - py) * 5;
                const ry = (px - 0.5) * 6;
                card.style.transform = `perspective(900px) rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg) translateY(-2px)`;
            });
            card.addEventListener('pointerleave', () => {
                card.style.transform = '';
            });
        });
    }

    // 4. Scroll Reveal Animations & Header Elevation
    const siteHeader = document.querySelector('.site-header.loki-navbar');
    if (siteHeader) {
        const updateHeaderScroll = () => {
            siteHeader.classList.toggle('is-scrolled', window.scrollY > 18);
        };
        updateHeaderScroll();
        window.addEventListener('scroll', updateHeaderScroll, { passive: true });
    }

    const revealEls = document.querySelectorAll('.reveal-up');
    if ('IntersectionObserver' in window && revealEls.length) {
        const observer = new IntersectionObserver(
            (entries) => {
                let batchIndex = 0;
                entries.forEach((entry) => {
                    if (entry.isIntersecting) {
                        const delay = Math.min(batchIndex * 55, 275);
                        entry.target.style.transitionDelay = `${delay}ms`;
                        entry.target.classList.add('is-visible');
                        observer.unobserve(entry.target);
                        batchIndex += 1;
                    }
                });
            },
            { threshold: 0.08 }
        );
        revealEls.forEach((el) => observer.observe(el));
    } else {
        revealEls.forEach((el) => el.classList.add('is-visible'));
    }

    // 5. AJAX Social & Forge Actions (Likes, Reposts, Stars)
    document.querySelectorAll('.js-action-toggle').forEach((button) => {
        button.addEventListener('click', async (event) => {
            if (document.body.dataset.authenticated !== 'true') {
                return;
            }
            event.preventDefault();
            const url = button.dataset.url;
            if (!url) return;
            try {
                const response = await fetch(url, {
                    method: 'POST',
                    headers: {
                        'X-CSRFToken': csrfToken,
                        'X-Requested-With': 'XMLHttpRequest',
                        Accept: 'application/json',
                    },
                });
                if (!response.ok) return;
                const data = await response.json();
                const isActive = Boolean(data.liked ?? data.reposted ?? data.starred);
                button.classList.toggle('is-active', isActive);
                button.classList.remove('burst');
                void button.offsetWidth;
                button.classList.add('burst');
                const countNode = button.querySelector('.js-action-count');
                if (countNode && typeof data.count === 'number') {
                    countNode.textContent = String(data.count);
                }
            } catch (_) {
                // Fallback ignored; button remains interactive
            }
        });
    });

    // 6. Command Palette (Ctrl+K / /)
    const cmdModal = document.getElementById('commandPaletteModal');
    const cmdInput = document.getElementById('commandPaletteInput');
    const openPalette = () => {
        if (!cmdModal) return;
        cmdModal.classList.add('is-open');
        cmdModal.setAttribute('aria-hidden', 'false');
        window.setTimeout(() => cmdInput?.focus(), 40);
    };
    const closePalette = () => {
        if (!cmdModal) return;
        cmdModal.classList.remove('is-open');
        cmdModal.setAttribute('aria-hidden', 'true');
    };
    document.querySelectorAll('.js-open-palette').forEach((btn) => {
        btn.addEventListener('click', openPalette);
    });
    document.querySelectorAll('.js-close-palette').forEach((btn) => {
        btn.addEventListener('click', closePalette);
    });
    cmdModal?.addEventListener('click', (event) => {
        if (event.target === cmdModal) closePalette();
    });
    cmdInput?.addEventListener('input', () => {
        const term = cmdInput.value.trim().toLowerCase();
        cmdModal.querySelectorAll('.palette-item').forEach((item) => {
            const matches = item.textContent.toLowerCase().includes(term);
            item.style.display = matches ? 'flex' : 'none';
        });
    });
    document.addEventListener('keydown', (event) => {
        const activeTag = document.activeElement?.tagName;
        const typing = activeTag === 'INPUT' || activeTag === 'TEXTAREA' || activeTag === 'SELECT';
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
            event.preventDefault();
            cmdModal?.classList.contains('is-open') ? closePalette() : openPalette();
        } else if (!typing && event.key === '/') {
            event.preventDefault();
            openPalette();
        } else if (event.key === 'Escape') {
            closePalette();
            closeTheater();
        }
    });

    // 7. DemonTube Video Theater Modal + Procedural Shader Demo Reel
    const theaterModal = document.getElementById('theaterModal');
    const theaterStage = document.getElementById('theaterStage');
    const theaterTitle = document.getElementById('theaterTitle');
    const theaterMeta = document.getElementById('theaterMeta');
    const theaterDesc = document.getElementById('theaterDesc');
    let shaderFrameId = null;

    function stopShaderDemo() {
        if (shaderFrameId) {
            cancelAnimationFrame(shaderFrameId);
            shaderFrameId = null;
        }
    }

    function closeTheater() {
        if (!theaterModal) return;
        stopShaderDemo();
        theaterModal.classList.remove('is-open');
        theaterModal.setAttribute('aria-hidden', 'true');
        if (theaterStage) theaterStage.replaceChildren();
    }

    function startShaderDemo(accent = '#ff1e42', title = 'LokiSpace Engine Stream') {
        if (!theaterStage) return;
        const canvas = document.createElement('canvas');
        canvas.width = 960;
        canvas.height = 540;
        theaterStage.replaceChildren(canvas);
        const ctx = canvas.getContext('2d');
        let t = 0;

        const renderFrame = () => {
            t += 0.025;
            const w = canvas.width;
            const h = canvas.height;
            ctx.fillStyle = '#050408';
            ctx.fillRect(0, 0, w, h);

            // Perspective hellscape grid
            ctx.strokeStyle = 'rgba(255, 30, 66, 0.24)';
            ctx.lineWidth = 1;
            const horizon = h * 0.56;
            for (let i = -12; i <= 12; i++) {
                ctx.beginPath();
                ctx.moveTo(w / 2 + i * 24, horizon);
                ctx.lineTo(w / 2 + i * 115, h);
                ctx.stroke();
            }
            for (let j = 0; j < 10; j++) {
                const progress = ((j / 10 + (t * 0.35) % 0.1));
                const y = horizon + Math.pow(progress, 2) * (h - horizon);
                ctx.beginPath();
                ctx.moveTo(0, y);
                ctx.lineTo(w, y);
                ctx.stroke();
            }

            // Rotating demonic sigil core
            const cx = w / 2;
            const cy = h * 0.42;
            ctx.save();
            ctx.translate(cx, cy);
            ctx.rotate(t * 0.5);
            ctx.strokeStyle = accent;
            ctx.lineWidth = 2.5;
            ctx.shadowColor = accent;
            ctx.shadowBlur = 22;
            ctx.beginPath();
            ctx.arc(0, 0, 118, 0, Math.PI * 2);
            ctx.stroke();
            ctx.beginPath();
            for (let k = 0; k < 6; k++) {
                const a = (k / 6) * Math.PI * 2;
                const nx = Math.cos(a) * 118;
                const ny = Math.sin(a) * 118;
                const a2 = ((k + 2) / 6) * Math.PI * 2;
                ctx.moveTo(nx, ny);
                ctx.lineTo(Math.cos(a2) * 118, Math.sin(a2) * 118);
            }
            ctx.stroke();
            ctx.restore();
            ctx.shadowBlur = 0;

            // Telemetry HUD
            ctx.fillStyle = '#f4ece8';
            ctx.font = 'bold 20px monospace';
            ctx.fillText(`▶ LIVE ENGINE CAPTURE // ${title.slice(0, 42)}`, 28, 42);
            ctx.fillStyle = '#ff8ea1';
            ctx.font = '14px monospace';
            ctx.fillText(`60 FPS · VULKAN HELLFIRE PIPELINE · FRAME ${(t * 60) | 0}`, 28, h - 24);

            shaderFrameId = requestAnimationFrame(renderFrame);
        };
        renderFrame();
    }

    function getVideoSource(rawUrl) {
        try {
            const url = new URL(rawUrl);
            if (!['http:', 'https:'].includes(url.protocol)) return null;

            const hostname = url.hostname.toLowerCase();
            let videoId = '';
            if (hostname === 'youtu.be') {
                videoId = url.pathname.split('/').filter(Boolean)[0] || '';
            } else if (hostname === 'youtube.com' || hostname.endsWith('.youtube.com')) {
                videoId = url.searchParams.get('v') || '';
                if (!videoId) {
                    const pathParts = url.pathname.split('/').filter(Boolean);
                    if (['embed', 'shorts', 'live'].includes(pathParts[0])) {
                        videoId = pathParts[1] || '';
                    }
                }
            }

            if (/^[\w-]{11}$/.test(videoId)) {
                const embedUrl = new URL(`https://www.youtube.com/embed/${videoId}`);
                embedUrl.searchParams.set('autoplay', '1');
                embedUrl.searchParams.set('playsinline', '1');
                embedUrl.searchParams.set('rel', '0');
                return { type: 'youtube', url: embedUrl.href };
            }

            if (/\.(mp4|webm|ogv)$/i.test(url.pathname)) {
                return { type: 'file', url: url.href };
            }
        } catch (_) {
            return null;
        }
        return null;
    }

    function renderVideoSourceLink(rawUrl) {
        const link = document.createElement('a');
        link.href = rawUrl;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        link.textContent = 'Open original video';
        return link;
    }

    document.querySelectorAll('.js-watch-video').forEach((trigger) => {
        trigger.addEventListener('click', async () => {
            const watchUrl = trigger.dataset.watchUrl;
            const fallbackTitle =
                trigger.dataset.title ||
                (document.documentElement.dataset.theme === 'good'
                    ? 'Noxis Stream'
                    : 'DemonTube Stream');
            const fallbackDesc = trigger.dataset.description || '';
            const fallbackVideoUrl = trigger.dataset.videoUrl || '';
            const fallbackAccent = trigger.dataset.accent || '#ff1e42';

            let payload = {
                title: fallbackTitle,
                description: fallbackDesc,
                video_url: fallbackVideoUrl,
                accent_color: fallbackAccent,
                creator: trigger.dataset.creator || 'LokiSpace Creator',
                category: trigger.dataset.category || 'Stream',
                views_count: trigger.dataset.views || '1',
            };

            if (watchUrl) {
                try {
                    const response = await fetch(watchUrl, {
                        method: 'POST',
                        headers: { 'X-CSRFToken': csrfToken },
                    });
                    if (response.ok) {
                        payload = await response.json();
                        const viewCounter = trigger
                            .closest('.video-card')
                            ?.querySelector('.js-video-views');
                        if (viewCounter) {
                            viewCounter.textContent = `${payload.views_count} views`;
                        }
                    }
                } catch (_) {
                    // Use fallback payload
                }
            }

            if (theaterTitle) theaterTitle.textContent = payload.title;
            if (theaterMeta) {
                theaterMeta.textContent = `${payload.creator} · ${payload.category} · ${payload.views_count} views`;
            }
            if (theaterDesc) {
                theaterDesc.textContent = payload.description;
                if (payload.video_url) {
                    theaterDesc.append(
                        document.createTextNode(' '),
                        renderVideoSourceLink(payload.video_url)
                    );
                }
            }

            stopShaderDemo();
            const source = payload.video_url
                ? getVideoSource(payload.video_url)
                : null;
            if (source && theaterStage) {
                if (source.type === 'youtube') {
                    const iframe = document.createElement('iframe');
                    iframe.src = source.url;
                    iframe.title = payload.title;
                    iframe.referrerPolicy = 'strict-origin-when-cross-origin';
                    iframe.allow = 'autoplay; encrypted-media; picture-in-picture; web-share';
                    iframe.allowFullscreen = true;
                    theaterStage.replaceChildren(iframe);
                } else {
                    const video = document.createElement('video');
                    video.src = source.url;
                    video.controls = true;
                    video.playsInline = true;
                    video.preload = 'metadata';
                    theaterStage.replaceChildren(video);
                }
            } else if (payload.video_url && theaterStage) {
                const message = document.createElement('p');
                message.className = 'video-source-error';
                message.textContent = 'Unsupported video URL. Use a YouTube link or a direct MP4, WebM, or Ogg video URL.';
                theaterStage.replaceChildren(message);
            } else {
                startShaderDemo(payload.accent_color || '#ff1e42', payload.title);
            }

            theaterModal?.classList.add('is-open');
            theaterModal?.setAttribute('aria-hidden', 'false');
        });
    });

    document.querySelectorAll('.js-close-theater').forEach((btn) => {
        btn.addEventListener('click', closeTheater);
    });
    theaterModal?.addEventListener('click', (event) => {
        if (event.target === theaterModal) closeTheater();
    });

    // 8. Persistent Spotify-style BloodBeat Deck + Web Audio API Dark Synth
    const deck = document.getElementById('bloodbeatDeck');
    const tracksScript = document.getElementById('bloodbeatTracksData');
    const trackQueue = tracksScript ? JSON.parse(tracksScript.textContent) : [];

    if (deck && trackQueue.length) {
        const titleEl = deck.querySelector('.deck-title');
        const artistEl = deck.querySelector('.deck-artist');
        const playBtn = deck.querySelector('.js-deck-play');
        const prevBtn = deck.querySelector('.js-deck-prev');
        const nextBtn = deck.querySelector('.js-deck-next');
        const seekInput = deck.querySelector('.js-deck-seek');
        const elapsedEl = deck.querySelector('.js-deck-elapsed');
        const durationEl = deck.querySelector('.js-deck-duration');
        const volumeInput = deck.querySelector('.js-deck-volume');

        let currentIndex = Number(sessionStorage.getItem('loki_track_idx') || 0);
        if (currentIndex < 0 || currentIndex >= trackQueue.length) currentIndex = 0;
        let isPlaying = false;
        let elapsedSeconds = 0;
        let progressTimer = null;
        let stepTimer = null;
        let audioCtx = null;
        let masterGain = null;
        let htmlAudio = null;
        let stepIndex = 0;
        let playbackError = '';

        const SYNTH_SCALES = {
            crimson_boss: [55, 55, 65.41, 73.42, 82.41, 73.42, 61.74, 55],
            cyber_ritual: [65.41, 77.78, 98.0, 116.54, 98.0, 87.31, 77.78, 65.41],
            hellforge_drive: [49, 49, 98, 58.27, 49, 73.42, 65.41, 55],
            void_ambient: [43.65, 65.41, 87.31, 98.0, 82.41, 65.41, 55, 43.65],
        };

        const fmtTime = (sec) => {
            const s = Math.max(0, Math.floor(sec));
            return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
        };

        const ensureAudioContext = () => {
            if (!audioCtx) {
                const Ctx = window.AudioContext || window.webkitAudioContext;
                if (!Ctx) {
                    playbackError = 'This browser does not support audio playback.';
                    return null;
                }
                audioCtx = new Ctx();
                masterGain = audioCtx.createGain();
                masterGain.gain.value = Number(volumeInput?.value || 0.35);
                masterGain.connect(audioCtx.destination);
            }
            if (audioCtx.state === 'suspended') {
                audioCtx.resume().catch((error) => {
                    console.error('BloodBeat could not resume audio playback.', error);
                    playbackError = 'Audio is blocked by the browser. Tap play to try again.';
                    isPlaying = false;
                    stopAudioEngines();
                    renderDeckState();
                });
            }
            return audioCtx;
        };

        const triggerSynthStep = (track) => {
            const ctx = ensureAudioContext();
            if (!ctx || !masterGain) return;
            const scale = SYNTH_SCALES[track.synth_preset] || SYNTH_SCALES.crimson_boss;
            const freq = scale[stepIndex % scale.length];
            const now = ctx.currentTime;

            const osc = ctx.createOscillator();
            const sub = ctx.createOscillator();
            const filter = ctx.createBiquadFilter();
            const env = ctx.createGain();

            osc.type = track.synth_preset === 'void_ambient' ? 'triangle' : 'sawtooth';
            osc.frequency.setValueAtTime(freq * (stepIndex % 4 === 2 ? 2 : 1), now);
            sub.type = 'sine';
            sub.frequency.setValueAtTime(freq, now);

            filter.type = 'lowpass';
            filter.frequency.setValueAtTime(
                track.synth_preset === 'void_ambient' ? 420 : 1200,
                now
            );
            filter.frequency.exponentialRampToValueAtTime(220, now + 0.22);

            env.gain.setValueAtTime(0.001, now);
            env.gain.linearRampToValueAtTime(0.24, now + 0.02);
            env.gain.exponentialRampToValueAtTime(0.001, now + 0.28);

            osc.connect(filter);
            sub.connect(filter);
            filter.connect(env);
            env.connect(masterGain);

            osc.start(now);
            sub.start(now);
            osc.stop(now + 0.3);
            sub.stop(now + 0.3);
            stepIndex += 1;
        };

        const stopAudioEngines = () => {
            if (stepTimer) {
                clearInterval(stepTimer);
                stepTimer = null;
            }
            if (progressTimer) {
                clearInterval(progressTimer);
                progressTimer = null;
            }
            if (htmlAudio) {
                htmlAudio.pause();
            }
        };

        const renderDeckState = () => {
            const track = trackQueue[currentIndex];
            if (!track) return;
            if (titleEl) titleEl.textContent = track.title;
            if (artistEl) {
                artistEl.textContent =
                    playbackError || `${track.artist} · ${track.bpm} BPM`;
            }
            if (durationEl) durationEl.textContent = fmtTime(track.duration_seconds || 180);
            if (elapsedEl) elapsedEl.textContent = fmtTime(elapsedSeconds);
            if (seekInput) {
                const dur = track.duration_seconds || 180;
                seekInput.max = String(dur);
                seekInput.value = String(elapsedSeconds);
            }
            if (playBtn) playBtn.textContent = isPlaying ? '❚❚' : '▶';
            deck.classList.toggle('is-playing', isPlaying);

            document.querySelectorAll('.js-track-card').forEach((card) => {
                const active = Number(card.dataset.trackId) === Number(track.id);
                card.classList.toggle('is-playing', active && isPlaying);
                const btn = card.querySelector('.js-play-track');
                if (btn) btn.textContent = active && isPlaying ? '❚❚' : '▶';
            });
        };

        const startPlayback = () => {
            const track = trackQueue[currentIndex];
            if (!track) return;
            stopAudioEngines();
            playbackError = '';
            isPlaying = true;
            sessionStorage.setItem('loki_track_idx', String(currentIndex));

            if (track.audio_url) {
                if (!htmlAudio || htmlAudio.src !== track.audio_url) {
                    htmlAudio = new Audio(track.audio_url);
                    htmlAudio.volume = Number(volumeInput?.value || 0.35);
                    const audioElement = htmlAudio;
                    htmlAudio.addEventListener('error', () => {
                        if (!isPlaying || htmlAudio !== audioElement) return;
                        console.error(
                            'BloodBeat could not load the audio URL.',
                            audioElement.error
                        );
                        isPlaying = false;
                        stopAudioEngines();
                        playbackError =
                            'Could not play this audio URL. Use a direct MP3, OGG, WAV, or audio stream URL.';
                        renderDeckState();
                    });
                }
                htmlAudio.play().catch((error) => {
                    if (!isPlaying || trackQueue[currentIndex]?.id !== track.id) return;
                    console.error('BloodBeat could not start audio playback.', error);
                    isPlaying = false;
                    stopAudioEngines();
                    playbackError =
                        'Could not play this audio URL. Use a direct MP3, OGG, WAV, or audio stream URL.';
                    renderDeckState();
                });
            } else {
                if (!ensureAudioContext()) {
                    isPlaying = false;
                    renderDeckState();
                    return;
                }
                const stepMs = Math.max(140, Math.round((60 / (track.bpm || 128)) * 500));
                triggerSynthStep(track);
                stepTimer = setInterval(() => triggerSynthStep(track), stepMs);
            }

            progressTimer = setInterval(() => {
                elapsedSeconds += 1;
                if (elapsedSeconds >= (track.duration_seconds || 180)) {
                    currentIndex = (currentIndex + 1) % trackQueue.length;
                    elapsedSeconds = 0;
                    startPlayback();
                    return;
                }
                renderDeckState();
            }, 1000);
            renderDeckState();
        };

        const pausePlayback = () => {
            isPlaying = false;
            stopAudioEngines();
            renderDeckState();
        };

        playBtn?.addEventListener('click', () => {
            if (isPlaying) pausePlayback();
            else startPlayback();
        });
        prevBtn?.addEventListener('click', () => {
            currentIndex = (currentIndex - 1 + trackQueue.length) % trackQueue.length;
            elapsedSeconds = 0;
            startPlayback();
        });
        nextBtn?.addEventListener('click', () => {
            currentIndex = (currentIndex + 1) % trackQueue.length;
            elapsedSeconds = 0;
            startPlayback();
        });
        seekInput?.addEventListener('input', () => {
            elapsedSeconds = Number(seekInput.value || 0);
            if (htmlAudio && Number.isFinite(htmlAudio.duration)) {
                htmlAudio.currentTime = elapsedSeconds;
            }
            renderDeckState();
        });
        volumeInput?.addEventListener('input', () => {
            const vol = Number(volumeInput.value || 0.35);
            if (masterGain && audioCtx) {
                masterGain.gain.setValueAtTime(vol, audioCtx.currentTime);
            }
            if (htmlAudio) htmlAudio.volume = vol;
        });

        document.querySelectorAll('.js-play-track').forEach((btn) => {
            btn.addEventListener('click', async () => {
                const id = Number(btn.dataset.trackId);
                let foundIdx = trackQueue.findIndex((t) => Number(t.id) === id);
                const playUrl = btn.dataset.playUrl;

                if (foundIdx === -1) {
                    trackQueue.push({
                        id,
                        title: btn.dataset.trackTitle,
                        artist: btn.dataset.trackArtist,
                        bpm: Number(btn.dataset.trackBpm || 128),
                        duration_seconds: Number(btn.dataset.trackDuration || 180),
                        synth_preset: btn.dataset.synthPreset || 'crimson_boss',
                        audio_url: btn.dataset.audioUrl || '',
                        plays_count: Number(btn.dataset.playsCount || 0),
                    });
                    foundIdx = trackQueue.length - 1;
                }

                if (currentIndex === foundIdx && isPlaying) {
                    pausePlayback();
                } else {
                    currentIndex = foundIdx;
                    elapsedSeconds = 0;
                    startPlayback();
                }

                if (playUrl) {
                    try {
                        const res = await fetch(playUrl, {
                            method: 'POST',
                            headers: { 'X-CSRFToken': csrfToken },
                        });
                        if (res.ok) {
                            const updated = await res.json();
                            trackQueue[foundIdx] = {
                                ...trackQueue[foundIdx],
                                ...updated,
                            };
                            const playsNode = btn
                                .closest('.js-track-card')
                                ?.querySelector('.js-track-plays');
                            if (playsNode) {
                                playsNode.textContent = `${updated.plays_count} plays`;
                            }
                            if (currentIndex === foundIdx) renderDeckState();
                        }
                    } catch (error) {
                        console.error('BloodBeat could not update the play count.', error);
                    }
                }
            });
        });

        renderDeckState();
    }

    // 9. Course / Guild Quest Live AJAX Search (preserves existing catalog search)
    const searchInput = document.getElementById('courseSearchInput');
    const courseResults = document.getElementById('courseResults');
    const resultCount = document.getElementById('courseResultsCount');
    let searchTimer;
    let activeRequest;

    const makeElement = (tag, className, text) => {
        const element = document.createElement(tag);
        if (className) element.className = className;
        if (text) element.textContent = text;
        return element;
    };

    if (searchInput && courseResults && resultCount) {
        const renderCourses = (courses) => {
            courseResults.replaceChildren();
            resultCount.textContent = `${courses.length} course${courses.length === 1 ? '' : 's'} found`;

            if (!courses.length) {
                const empty = makeElement('div', 'empty-state');
                empty.append(
                    makeElement('h2', '', 'No quests found'),
                    makeElement('p', '', 'Try another search, or check back for newly forged trails.')
                );
                courseResults.append(empty);
                return;
            }

            const authenticated = document.body.dataset.authenticated === 'true';

            courses.forEach((course) => {
                const card = makeElement('article', 'course-card demon-panel tilt-card');
                card.append(
                    makeElement('div', 'course-tag', course.code),
                    makeElement('h2', '', course.title),
                    makeElement('p', '', course.description),
                    makeElement('p', '', `Guild Master: ${course.instructor}`),
                    makeElement(
                        'p',
                        'course-instructor',
                        course.learner_count
                            ? `${course.learner_count} initiate${course.learner_count === 1 ? '' : 's'} enrolled`
                            : 'Be the first to enroll'
                    )
                );

                const footer = makeElement('div', 'card-footer');
                footer.append(makeElement('span', '', `${course.duration_weeks} weeks`));
                footer.append(
                    makeElement('span', '', `Enrollment: ₦${course.enrollment_price_ngn}`)
                );
                if (course.can_manage) {
                    const manageLink = makeElement('a', 'text-link', 'Manage assignments');
                    manageLink.href = course.assignments_url;
                    footer.append(manageLink);
                }
                if (authenticated) {
                    if (course.is_enrolled) {
                        const openLink = makeElement('a', 'text-link', 'Open course');
                        openLink.href = course.assignments_url;
                        footer.append(openLink);
                    } else if (course.can_manage) {
                        footer.append(makeElement('span', 'muted-text', 'Instructor access'));
                    } else {
                        const addPaymentForm = (provider, mode) => {
                            const form = document.createElement('form');
                            form.method = 'post';
                            form.action = course.enrollment_url;
                            const csrf = document.createElement('input');
                            csrf.type = 'hidden';
                            csrf.name = 'csrfmiddlewaretoken';
                            csrf.value = csrfToken;
                            const providerInput = document.createElement('input');
                            providerInput.type = 'hidden';
                            providerInput.name = 'provider';
                            providerInput.value = provider;
                            const button = makeElement(
                                'button',
                                'text-button',
                                `Pay with ${provider[0].toUpperCase()}${provider.slice(1)} (${mode})`
                            );
                            button.type = 'submit';
                            form.append(csrf, providerInput, button);
                            footer.append(form);
                        };

                        if (course.paystack_mode) {
                            addPaymentForm('paystack', course.paystack_mode);
                        }
                        if (course.stripe_mode) {
                            addPaymentForm('stripe', course.stripe_mode);
                        }
                        if (!course.paystack_mode && !course.stripe_mode) {
                            footer.append(
                                makeElement(
                                    'span',
                                    'muted-text',
                                    'Enrollment payments are currently unavailable.'
                                )
                            );
                        }
                    }
                } else {
                    const loginLink = makeElement('a', '', 'Log in to enroll');
                    loginLink.href = '/accounts/login/?next=/courses/';
                    footer.append(loginLink);
                }
                card.append(footer);
                courseResults.append(card);
            });
        };

        searchInput.addEventListener('input', () => {
            window.clearTimeout(searchTimer);
            searchTimer = window.setTimeout(async () => {
                if (activeRequest) activeRequest.abort();
                activeRequest = new AbortController();
                const url = new URL(courseResults.dataset.catalogUrl, window.location.origin);
                url.searchParams.set('format', 'json');
                url.searchParams.set('q', searchInput.value.trim());

                try {
                    const response = await fetch(url, {
                        headers: { Accept: 'application/json' },
                        signal: activeRequest.signal,
                    });
                    if (!response.ok) throw new Error(`Course search failed (${response.status}).`);
                    const data = await response.json();
                    renderCourses(data.courses);
                } catch (error) {
                    if (error.name === 'AbortError') return;
                    resultCount.textContent = error.message;
                }
            }, 180);
        });
    }

    // 10. Registration Validation
    const registrationForm = document.getElementById('registrationForm');
    if (registrationForm) {
        const feedback = document.getElementById('registrationFeedback');
        const password = registrationForm.elements.password1;
        const confirmation = registrationForm.elements.password2;
        const validateForm = () => {
            confirmation.setCustomValidity(
                password.value && confirmation.value && password.value !== confirmation.value
                    ? 'Passwords do not match.'
                    : ''
            );

            const invalid = registrationForm.querySelector(':invalid');
            registrationForm.querySelectorAll('input').forEach((input) => {
                input.setAttribute('aria-invalid', String(!input.checkValidity()));
            });
            feedback.textContent = invalid
                ? invalid.validationMessage || 'Please complete this field.'
                : '';
            return !invalid;
        };

        registrationForm.addEventListener('input', validateForm);
        registrationForm.addEventListener('submit', (event) => {
            if (!validateForm()) {
                event.preventDefault();
                registrationForm.querySelector(':invalid')?.focus();
            }
        });
    }

    // 11. Flash Alert Auto-Fade
    document.querySelectorAll('.alert-message').forEach((alert) => {
        window.setTimeout(() => {
            alert.style.opacity = '0';
            window.setTimeout(() => alert.remove(), 450);
        }, 4500);
    });
});
