// MiniMax H3 Studio — shared site module (SITE_STANDARD v2.0)
// Progressive enhancement: content stays fully accessible without JS;
// this module wires nav, i18n, theme, tabs, live filters, interactive
// pipelines, diagram-to-tab syncing, counters, scroll reveals, lightbox & FX.

import { DICT } from './i18n.js';

document.documentElement.classList.add('js');

const fileName = location.pathname.split('/').pop() || 'index.html';
const STORAGE_PREFIX = 'h3_';
const REDUCED_MOTION = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

function readStorage(key) {
  try {
    return localStorage.getItem(STORAGE_PREFIX + key);
  } catch (error) {
    return null;
  }
}

function writeStorage(key, value) {
  try {
    localStorage.setItem(STORAGE_PREFIX + key, value);
  } catch (error) {
    /* private mode or storage disabled: the choice lasts for this page only */
  }
}

const storedLanguage = readStorage('lang');
let LANG = storedLanguage === 'en' || storedLanguage === 'it' ? storedLanguage : 'it';
let THEME = document.documentElement.dataset.theme === 'light' ? 'light' : 'dark';

function t(key, lang = LANG) {
  return DICT[lang]?.[key] ?? DICT.it?.[key] ?? key;
}

function translationFor(element, lang) {
  const primary = element.dataset.i18n;
  const alternate = element.dataset.i18nEn;
  if (lang === 'en' && alternate) return DICT.en?.[alternate] ?? primary;
  if (lang === 'it' && element.dataset.i18nIt) {
    return DICT.it?.[element.dataset.i18nIt] ?? primary;
  }
  return DICT[lang]?.[primary] ?? primary;
}

function setMetaContent(selector, value) {
  document.querySelectorAll(selector).forEach((element) => {
    element.setAttribute('content', value);
  });
}

function applyLang() {
  document.documentElement.lang = LANG;

  document.querySelectorAll('[data-i18n]').forEach((element) => {
    const value = translationFor(element, LANG);
    if (value !== element.dataset.i18n) element.innerHTML = value;
  });

  document.querySelectorAll('[data-i18n-title]').forEach((element) => {
    const value = t(element.dataset.i18nTitle, LANG);
    if (element.tagName === 'TITLE') element.textContent = value;
    else element.title = value;
  });

  const description = document.querySelector('meta[name="description"][data-i18n-description]');
  if (description) {
    description.content = t(description.dataset.i18nDescription, LANG);
    setMetaContent('meta[property="og:title"], meta[name="twitter:title"]', document.title);
    setMetaContent(
      'meta[property="og:description"], meta[name="twitter:description"]',
      description.content
    );
  }

  document.querySelectorAll('[data-i18n-attr]').forEach((element) => {
    element.dataset.i18nAttr.split(';').forEach((entry) => {
      const [attribute, key] = entry.split(':').map((part) => part.trim());
      if (attribute && key) element.setAttribute(attribute, t(key, LANG));
    });
  });

  document.querySelectorAll('[data-lang-code]').forEach((element) => {
    const isCurrent = element.dataset.langCode === LANG;
    element.classList.toggle('is-current', isCurrent);
    element.setAttribute('aria-current', isCurrent ? 'true' : 'false');
  });

  const langButton = document.getElementById('langBtn');
  if (langButton) {
    const target = LANG === 'it' ? 'en' : 'it';
    langButton.setAttribute('aria-label', t(target === 'en' ? 'lang.switchToEn' : 'lang.switchToIt', LANG));
    langButton.setAttribute('title', t(target === 'en' ? 'lang.switchToEn' : 'lang.switchToIt', LANG));
  }

  const menuButton = document.getElementById('menuToggle');
  if (menuButton) {
    const open = menuButton.getAttribute('aria-expanded') === 'true';
    menuButton.setAttribute('aria-label', t(open ? 'nav.closeMenu' : 'nav.openMenu', LANG));
    menuButton.setAttribute('title', t(open ? 'nav.closeMenu' : 'nav.openMenu', LANG));
  }

  const topButton = document.getElementById('backToTop');
  if (topButton) {
    topButton.setAttribute('aria-label', t('nav.top', LANG));
    topButton.setAttribute('title', t('nav.top', LANG));
  }

  document.dispatchEvent(new CustomEvent('h3:languagechange', { detail: { language: LANG } }));
}

function toggleLang() {
  LANG = LANG === 'it' ? 'en' : 'it';
  writeStorage('lang', LANG);
  applyLang();
}

function applyTheme() {
  document.documentElement.dataset.theme = THEME;

  const button = document.getElementById('themeBtn');
  if (button) {
    const isDark = THEME === 'dark';
    button.dataset.theme = THEME;
    const textEl = button.querySelector('.theme-text');
    if (textEl) textEl.textContent = t(isDark ? 'theme.dark' : 'theme.light', LANG);
    button.setAttribute('aria-pressed', String(isDark));
    button.setAttribute('aria-label', t(isDark ? 'theme.switchToLight' : 'theme.switchToDark', LANG));
    button.setAttribute('title', t(isDark ? 'theme.switchToLight' : 'theme.switchToDark', LANG));
  }

  document.dispatchEvent(new CustomEvent('h3:themechange', { detail: { theme: THEME } }));
}

function toggleTheme() {
  THEME = THEME === 'dark' ? 'light' : 'dark';
  writeStorage('theme', THEME);
  applyTheme();
}

function menuIconPath(open) {
  return open ? 'M6 6l12 12M18 6L6 18' : 'M4 7h16M4 12h16M4 17h16';
}

function revealChildren(container) {
  container.querySelectorAll('.pending').forEach((el) => {
    el.classList.remove('pending');
    el.classList.add('visible');
  });
}

// Tabs (supports .tab-btn pills as well as .topo-node diagram cards with [role="tab"][data-tab])
function initTabs() {
  const roots = [...document.querySelectorAll('[data-tabs]')];
  roots.forEach((root) => {
    const buttons = [...root.querySelectorAll('[role="tab"][data-tab]')];
    const panels = [...root.querySelectorAll(':scope > .tab-panel, .tab-panel')].filter(
      (p) => p.closest('[data-tabs]') === root
    );
    if (!buttons.length || !panels.length) return;

    const diagramNodes = [...document.querySelectorAll('[data-tab-target]')];

    const activate = (button, scrollTab = false) => {
      const target = button.dataset.tab;
      buttons.forEach((b) => {
        const on = b === button;
        b.classList.toggle('active', on);
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-selected', String(on));
        b.setAttribute('tabindex', on ? '0' : '-1');
      });
      panels.forEach((panel) => {
        const on = panel.dataset.tab === target;
        panel.classList.toggle('active', on);
        if (on) revealChildren(panel);
      });
      diagramNodes.forEach((node) => {
        const on = node.dataset.tabTarget === target;
        node.classList.toggle('is-active', on);
        node.setAttribute('aria-pressed', String(on));
      });
      if (scrollTab && button.scrollIntoView) {
        button.scrollIntoView({ behavior: REDUCED_MOTION() ? 'auto' : 'smooth', block: 'nearest', inline: 'center' });
      }
    };

    buttons.forEach((button, index) => {
      button.addEventListener('click', () => activate(button, true));
      button.addEventListener('keydown', (event) => {
        let next = null;
        if (event.key === 'ArrowRight') next = (index + 1) % buttons.length;
        else if (event.key === 'ArrowLeft') next = (index - 1 + buttons.length) % buttons.length;
        else if (event.key === 'Home') next = 0;
        else if (event.key === 'End') next = buttons.length - 1;
        if (next === null) return;
        event.preventDefault();
        buttons[next].focus();
        activate(buttons[next], true);
      });
    });

    diagramNodes.forEach((node) => {
      node.addEventListener('click', () => {
        const targetBtn = buttons.find((b) => b.dataset.tab === node.dataset.tabTarget);
        if (!targetBtn) return;
        activate(targetBtn, true);
        const tabSection = root.closest('section') || root;
        tabSection.scrollIntoView({ behavior: REDUCED_MOTION() ? 'auto' : 'smooth', block: 'start' });
      });
    });

    activate(buttons[0], false);
  });
}

// Interactive stage pipeline switcher ([data-pipeline])
function initPipelines() {
  document.querySelectorAll('[data-pipeline]').forEach((root) => {
    const buttons = [...root.querySelectorAll('[data-pipe-btn]')];
    const panels = [...root.querySelectorAll('[data-pipe-panel]')];
    if (!buttons.length || !panels.length) return;

    const activate = (button, scrollTab = false) => {
      const target = button.dataset.pipeBtn;
      buttons.forEach((b) => {
        const on = b === button;
        b.classList.toggle('active', on);
        b.setAttribute('aria-selected', String(on));
        b.setAttribute('tabindex', on ? '0' : '-1');
      });
      panels.forEach((panel) => {
        const on = panel.dataset.pipePanel === target;
        panel.classList.toggle('active', on);
        panel.hidden = !on;
        if (on) revealChildren(panel);
      });
      if (scrollTab && button.scrollIntoView) {
        button.scrollIntoView({ behavior: REDUCED_MOTION() ? 'auto' : 'smooth', block: 'nearest', inline: 'center' });
      }
    };

    buttons.forEach((button, index) => {
      button.addEventListener('click', () => activate(button, true));
      button.addEventListener('keydown', (event) => {
        let next = null;
        if (event.key === 'ArrowRight') next = (index + 1) % buttons.length;
        else if (event.key === 'ArrowLeft') next = (index - 1 + buttons.length) % buttons.length;
        else if (event.key === 'Home') next = 0;
        else if (event.key === 'End') next = buttons.length - 1;
        if (next === null) return;
        event.preventDefault();
        buttons[next].focus();
        activate(buttons[next], true);
      });
    });

    activate(buttons[0], false);
  });
}

// Live client-side filtering ([data-filter-group])
function initFilters() {
  document.querySelectorAll('[data-filter-group]').forEach((group) => {
    const buttons = [...group.querySelectorAll('[data-filter]')];
    const targetSelector = group.dataset.filterTarget;
    const scope = targetSelector ? document.querySelector(targetSelector) : group;
    if (!scope || !buttons.length) return;

    const items = [...scope.querySelectorAll('[data-tags]')];
    const countEl = group.querySelector('[data-filter-count]');
    if (!items.length) return;

    const applyFilter = (value, scrollBtn = false) => {
      let visible = 0;
      items.forEach((item) => {
        const tags = (item.dataset.tags || '').split(',').map((s) => s.trim()).filter(Boolean);
        const match = value === 'all' || tags.includes(value);
        item.hidden = !match;
        if (match) {
          visible += 1;
          item.classList.remove('pending');
          item.classList.add('visible');
        }
      });

      buttons.forEach((b) => {
        const on = b.dataset.filter === value;
        b.classList.toggle('active', on);
        b.setAttribute('aria-pressed', String(on));
        if (on && scrollBtn && b.scrollIntoView) {
          b.scrollIntoView({ behavior: REDUCED_MOTION() ? 'auto' : 'smooth', block: 'nearest', inline: 'center' });
        }
      });

      if (countEl) {
        countEl.textContent = `${visible} / ${items.length}`;
      }
    };

    buttons.forEach((button) => {
      button.addEventListener('click', () => applyFilter(button.dataset.filter, true));
    });

    applyFilter('all', false);
  });
}

function initNav() {
  const header = document.getElementById('site-header');
  const menuButton = document.getElementById('menuToggle');
  const menu = document.getElementById('navLinks');
  const langButton = document.getElementById('langBtn');
  const themeButton = document.getElementById('themeBtn');
  const navGroups = [...document.querySelectorAll('[data-nav-group]')];

  const closeGroups = (except = null) => {
    navGroups.forEach((g) => {
      if (g === except) return;
      g.classList.remove('is-open');
      g.querySelector('.nav-group-trigger')?.setAttribute('aria-expanded', 'false');
    });
  };

  navGroups.forEach((group) => {
    const trigger = group.querySelector('.nav-group-trigger');
    if (!trigger) return;
    const dropdown = group.querySelector('.nav-dropdown');
    trigger.addEventListener('click', (event) => {
      event.stopPropagation();
      const willOpen = !group.classList.contains('is-open');
      closeGroups(willOpen ? group : null);
      group.classList.toggle('is-open', willOpen);
      trigger.setAttribute('aria-expanded', String(willOpen));
    });
    // Tastiera: Escape chiude il gruppo e restituisce il focus al trigger.
    group.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && group.classList.contains('is-open')) {
        closeGroups();
        trigger.focus();
      }
    });
    // Navigazione a frecce dentro il menu.
    dropdown?.addEventListener('keydown', (event) => {
      const items = [...dropdown.querySelectorAll('.nav-sublink')];
      const index = items.indexOf(document.activeElement);
      if (index === -1) return;
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        items[(index + 1) % items.length].focus();
      } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        items[(index - 1 + items.length) % items.length].focus();
      } else if (event.key === 'Home') {
        event.preventDefault();
        items[0].focus();
      } else if (event.key === 'End') {
        event.preventDefault();
        items[items.length - 1].focus();
      }
    });
  });

  if (menuButton && menu) {
    menuButton.hidden = false;

    const setMenu = (open) => {
      menu.classList.toggle('open', open);
      header?.classList.toggle('menu-open', open);
      menuButton.setAttribute('aria-expanded', String(open));
      menuButton.setAttribute('aria-label', t(open ? 'nav.closeMenu' : 'nav.openMenu', LANG));
      menuButton.setAttribute('title', t(open ? 'nav.closeMenu' : 'nav.openMenu', LANG));
      const iconPath = menuButton.querySelector('svg path');
      if (iconPath) iconPath.setAttribute('d', menuIconPath(open));
      if (!open) closeGroups();
    };

    menuButton.addEventListener('click', () => {
      const willOpen = menuButton.getAttribute('aria-expanded') !== 'true';
      setMenu(willOpen);
      if (!willOpen) menuButton.focus();
    });

    menu.querySelectorAll('a').forEach((link) => link.addEventListener('click', () => setMenu(false)));

    document.addEventListener('keydown', (event) => {
      if (event.key !== 'Escape') return;
      closeGroups();
      if (menu.classList.contains('open')) {
        setMenu(false);
        menuButton.focus();
      }
    });

    document.addEventListener('click', (event) => {
      if (!event.target.closest('[data-nav-group]')) closeGroups();
      if (menu.classList.contains('open') && !event.target.closest('#site-header')) setMenu(false);
    });

    const desktopQuery = window.matchMedia('(min-width: 1241px)');
    desktopQuery.addEventListener('change', (event) => {
      if (event.matches) setMenu(false);
    });
  }

  if (langButton) {
    langButton.hidden = false;
    langButton.addEventListener('click', toggleLang);
  }

  if (themeButton) {
    themeButton.hidden = false;
    themeButton.addEventListener('click', toggleTheme);
  }
}

function initCounters() {
  const targets = document.querySelectorAll('[data-stat]');

  const animate = (element) => {
    const target = Number(element.dataset.count);
    if (!Number.isFinite(target)) return;
    const divisor = Number(element.dataset.div || 1);
    const suffix = element.dataset.suffix || '';
    if (REDUCED_MOTION()) {
      element.textContent = (divisor > 1 ? (target / divisor).toFixed(1) : target) + suffix;
      return;
    }
    const start = performance.now();
    const duration = 900;

    const tick = (now) => {
      const progress = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      const value = Math.round(target * eased);
      element.textContent = (divisor > 1 ? (value / divisor).toFixed(1) : value) + suffix;
      if (progress < 1) requestAnimationFrame(tick);
    };

    requestAnimationFrame(tick);
  };

  if (!targets.length || !('IntersectionObserver' in window)) return;

  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      animate(entry.target);
      observer.unobserve(entry.target);
    });
  }, { threshold: 0.25 });

  targets.forEach((element) => observer.observe(element));
}

function initReveals() {
  const singles = [...document.querySelectorAll('.reveal')];
  const staggerChildren = [...document.querySelectorAll('.reveal-stagger > *')];
  if (!singles.length && !staggerChildren.length) return;

  if (REDUCED_MOTION() || !('IntersectionObserver' in window)) {
    singles.forEach((el) => el.classList.add('visible'));
    staggerChildren.forEach((el) => el.classList.add('visible'));
    return;
  }

  const observer = new IntersectionObserver((entries, instance) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      entry.target.classList.remove('pending');
      entry.target.classList.add('visible');
      instance.unobserve(entry.target);
    });
  }, { threshold: 0.01, rootMargin: '0px 0px 40px 0px' });

  const register = (element, delayMs = 0) => {
    if (delayMs > 0) element.style.transitionDelay = `${delayMs}ms`;
    const rect = element.getBoundingClientRect();
    if ((rect.width === 0 && rect.height === 0) || rect.top <= innerHeight * 0.96) {
      element.classList.add('visible');
    } else {
      element.classList.add('pending');
      observer.observe(element);
    }
  };

  singles.forEach((el) => register(el));
  document.querySelectorAll('.reveal-stagger').forEach((group) => {
    group.classList.add('visible');
    [...group.children].forEach((child, idx) => {
      register(child, (idx % 3) * 55);
    });
  });
}

function initLightbox() {
  const images = [...document.querySelectorAll('main img')].filter(
    (image) => !image.closest('a') && image.dataset.zoom !== 'off'
  );
  if (!images.length) return;

  const icons = {
    close: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    prev: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>',
    next: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>',
    zoom: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l4.5 4.5"/></svg>',
  };

  let overlay = null;
  let current = 0;
  let opener = null;

  const describe = (image) => `${image.alt || t('zoom.dialog')} — ${t('zoom.open')}`;

  function syncLabels() {
    images.forEach((image) => image.setAttribute('aria-label', describe(image)));
    if (!overlay) return;
    overlay.setAttribute('aria-label', t('zoom.dialog'));
    const buttons = [
      ['.lightbox-close', 'zoom.close'],
      ['.lightbox-prev', 'zoom.prev'],
      ['.lightbox-next', 'zoom.next'],
    ];
    buttons.forEach(([selector, key]) => {
      const button = overlay.querySelector(selector);
      if (!button) return;
      button.setAttribute('aria-label', t(key));
      button.setAttribute('title', t(key));
    });
  }

  function fit() {
    const target = overlay?.querySelector('.lightbox-image');
    if (!target || !target.naturalWidth) return;
    const isMobile = window.innerWidth <= 640;
    const boxWidth = Math.min(window.innerWidth * (isMobile ? 0.94 : 0.88), 1400);
    const boxHeight = window.innerHeight * (isMobile ? 0.66 : 0.78);
    const scale = Math.min(boxWidth / target.naturalWidth, boxHeight / target.naturalHeight, 2.6);
    target.style.width = `${Math.round(target.naturalWidth * scale)}px`;
    target.style.height = `${Math.round(target.naturalHeight * scale)}px`;
    target.classList.toggle('is-upscaled', scale > 1.02);
    const canActual = target.naturalWidth > Math.round(target.naturalWidth * scale) + 1;
    target.dataset.canActual = canActual ? '1' : '0';
    const hint = overlay.querySelector('.lightbox-hint');
    hint.hidden = !canActual;
    if (canActual) hint.textContent = t('zoom.actual');
  }

  function toggleActual() {
    const target = overlay.querySelector('.lightbox-image');
    if (target.dataset.canActual !== '1') return;
    const panel = overlay.querySelector('.lightbox-panel');
    const actual = panel.classList.toggle('is-actual');
    if (actual) {
      target.style.width = `${target.naturalWidth}px`;
      target.style.height = `${target.naturalHeight}px`;
    } else {
      panel.classList.remove('is-actual');
      fit();
    }
  }

  function show(index) {
    current = (index + images.length) % images.length;
    const source = images[current];
    const target = overlay.querySelector('.lightbox-image');
    target.src = source.currentSrc || source.src;
    target.alt = source.alt || '';
    target.classList.toggle('is-dark-screen', source.classList.contains('dark-screen'));
    fit();
    if (!target.complete) target.addEventListener('load', fit, { once: true });

    const caption = overlay.querySelector('.lightbox-caption');
    const sourceCaption = source.closest('figure')?.querySelector('figcaption');
    caption.replaceChildren();
    if (sourceCaption) [...sourceCaption.childNodes].forEach((node) => caption.appendChild(node.cloneNode(true)));
    else if (source.alt) caption.textContent = source.alt;

    overlay.querySelector('.lightbox-panel').classList.remove('is-actual');
    overlay.querySelector('.lightbox-counter').textContent = `${current + 1} / ${images.length}`;
    const single = images.length < 2;
    overlay.querySelector('.lightbox-prev').hidden = single;
    overlay.querySelector('.lightbox-next').hidden = single;
  }

  function step(delta) {
    show(current + delta);
  }

  function open(index, trigger) {
    if (!overlay) buildOverlay();
    opener = trigger;
    overlay.hidden = false;
    document.body.classList.add('lightbox-open');
    const scrollbar = window.innerWidth - document.documentElement.clientWidth;
    if (scrollbar > 0) document.body.style.paddingRight = `${scrollbar}px`;
    syncLabels();
    show(index);
    overlay.querySelector('.lightbox-close').focus({ preventScroll: true });
  }

  function close() {
    if (!overlay || overlay.hidden) return;
    overlay.hidden = true;
    document.body.classList.remove('lightbox-open');
    document.body.style.paddingRight = '';
    opener?.focus({ preventScroll: true });
    opener = null;
  }

  function trapFocus(event) {
    const buttons = [...overlay.querySelectorAll('button:not([hidden])')];
    if (!buttons.length) return;
    const first = buttons[0];
    const last = buttons[buttons.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  function buildOverlay() {
    overlay = document.createElement('div');
    overlay.className = 'lightbox';
    overlay.hidden = true;
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.innerHTML = `
      <div class="lightbox-backdrop" data-lb="close"></div>
      <figure class="lightbox-panel">
        <img class="lightbox-image" alt="">
        <figcaption class="lightbox-caption"></figcaption>
      </figure>
      <button class="lightbox-btn lightbox-close" type="button" data-lb="close">${icons.close}</button>
      <div class="lightbox-controls">
        <button class="lightbox-btn lightbox-prev" type="button" data-lb="prev">${icons.prev}</button>
        <p class="lightbox-counter" aria-live="polite"></p>
        <button class="lightbox-btn lightbox-next" type="button" data-lb="next">${icons.next}</button>
      </div>
      <p class="lightbox-hint" hidden></p>`;
    document.body.appendChild(overlay);

    overlay.addEventListener('click', (event) => {
      const action = event.target.closest('[data-lb]')?.dataset.lb;
      if (action === 'close') close();
      else if (action === 'prev') step(-1);
      else if (action === 'next') step(1);
      else if (event.target.classList.contains('lightbox-image')) toggleActual();
    });

    let touchStartX = 0;
    let touchStartY = 0;
    overlay.addEventListener('touchstart', (event) => {
      if (event.touches.length !== 1) return;
      touchStartX = event.touches[0].clientX;
      touchStartY = event.touches[0].clientY;
    }, { passive: true });

    overlay.addEventListener('touchend', (event) => {
      if (event.changedTouches.length !== 1) return;
      const panel = overlay.querySelector('.lightbox-panel');
      if (panel.classList.contains('is-actual')) return;
      const dx = event.changedTouches[0].clientX - touchStartX;
      const dy = event.changedTouches[0].clientY - touchStartY;
      if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.3) {
        step(dx < 0 ? 1 : -1);
      } else if (dy > 80 && Math.abs(dy) > Math.abs(dx) * 1.5) {
        close();
      }
    }, { passive: true });

    document.addEventListener('keydown', (event) => {
      if (!overlay || overlay.hidden) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        close();
      } else if (event.key === 'ArrowLeft') {
        event.preventDefault();
        step(-1);
      } else if (event.key === 'ArrowRight') {
        event.preventDefault();
        step(1);
      } else if (event.key === 'Tab') {
        trapFocus(event);
      }
    });

    window.addEventListener('resize', () => {
      if (overlay && !overlay.hidden) fit();
    });
    document.addEventListener('h3:languagechange', syncLabels);
  }

  images.forEach((image, index) => {
    image.classList.add('is-zoomable');
    image.setAttribute('tabindex', '0');
    image.setAttribute('role', 'button');
    image.setAttribute('aria-haspopup', 'dialog');
    const holder = image.closest('figure') || image.parentElement;
    if (holder && !holder.querySelector(':scope > .zoom-badge')) {
      holder.classList.add('has-zoom');
      const badge = document.createElement('span');
      badge.className = 'zoom-badge';
      badge.setAttribute('aria-hidden', 'true');
      badge.innerHTML = icons.zoom;
      holder.appendChild(badge);
    }
    image.addEventListener('click', () => open(index, image));
    image.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      event.preventDefault();
      open(index, image);
    });
  });

  syncLabels();
}

function initScrollFX() {
  const header = document.getElementById('site-header');
  let progressBar = null;
  if (header) {
    progressBar = document.createElement('div');
    progressBar.className = 'scroll-progress';
    progressBar.setAttribute('aria-hidden', 'true');
    const fill = document.createElement('span');
    progressBar.appendChild(fill);
    header.appendChild(progressBar);
  }

  const topBtn = document.createElement('button');
  topBtn.id = 'backToTop';
  topBtn.className = 'back-to-top';
  topBtn.type = 'button';
  topBtn.hidden = true;
  topBtn.setAttribute('aria-label', t('nav.top', LANG));
  topBtn.setAttribute('title', t('nav.top', LANG));
  topBtn.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>';
  topBtn.addEventListener('click', () => {
    window.scrollTo({ top: 0, behavior: REDUCED_MOTION() ? 'auto' : 'smooth' });
  });
  document.body.appendChild(topBtn);

  let ticking = false;
  const updateScroll = () => {
    ticking = false;
    const scrollY = window.scrollY || document.documentElement.scrollTop;
    const maxScroll = document.documentElement.scrollHeight - window.innerHeight;
    if (progressBar && maxScroll > 0) {
      const ratio = Math.min(1, Math.max(0, scrollY / maxScroll));
      progressBar.firstElementChild.style.width = `${ratio * 100}%`;
    }
    const showTop = scrollY > 420;
    if (topBtn.hidden === showTop) {
      topBtn.hidden = !showTop;
    }
    header?.classList.toggle('is-scrolled', scrollY > 12);
  };

  window.addEventListener('scroll', () => {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(updateScroll);
    }
  }, { passive: true });
  updateScroll();

  if (!REDUCED_MOTION() && matchMedia('(pointer: fine)').matches) {
    document.querySelectorAll('.card, .stat, .link-card, .eco-spoke, .dossier-card, .fork-card, .roadmap-card').forEach((el) => {
      el.addEventListener('pointermove', (e) => {
        const rect = el.getBoundingClientRect();
        el.style.setProperty('--mx', `${Math.round(e.clientX - rect.left)}px`);
        el.style.setProperty('--my', `${Math.round(e.clientY - rect.top)}px`);
      }, { passive: true });
    });
  }
}

const GITHUB_REPO = 'marcoand75/MinimaxH3-Studio';
const RELEASE_CACHE_KEY = STORAGE_PREFIX + 'gh_latest_release_v1';
const RELEASE_CACHE_TTL_MS = 10 * 60 * 1000;
let LATEST_RELEASE_DATA = null;

function formatReleaseDate(iso) {
  if (!iso) return '';
  try {
    return new Intl.DateTimeFormat(LANG === 'en' ? 'en-US' : 'it-IT', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    }).format(new Date(iso));
  } catch (error) {
    return iso.slice(0, 10);
  }
}

function formatBytesMb(bytes) {
  if (!bytes || typeof bytes !== 'number') return '';
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function extractReleaseBullets(body, lang) {
  if (!body) return [];
  const text = String(body).replace(/\r\n/g, '\n');
  const itMatch = text.match(/##\s*Italiano\b([\s\S]*?)(?=\n##\s|$)/i);
  const enMatch = text.match(/##\s*English\b([\s\S]*?)(?=\n##\s|$)/i);
  const section = lang === 'en'
    ? (enMatch?.[1] || text)
    : (itMatch?.[1] || text);
  return section
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line.startsWith('- '))
    .map((line) => line.slice(2).replace(/\*\*(.*?)\*\*/g, '$1').replace(/`([^`]+)`/g, '$1').trim())
    .slice(0, 6);
}

function renderGitHubRelease(rel) {
  if (!rel || !rel.tag_name) return;
  const ver = String(rel.tag_name).replace(/^v/i, '');
  const dateLabel = formatReleaseDate(rel.published_at || rel.created_at);
  const assets = Array.isArray(rel.assets) ? rel.assets : [];
  const portable = assets.find((a) => /portable.*\.zip$/i.test(a.name)) || assets.find((a) => /\.zip$/i.test(a.name));
  const installerExe = assets.find((a) => /\.exe$/i.test(a.name));
  const wheels = assets.find((a) => /wheels.*\.zip$/i.test(a.name));
  const secondaryAsset = installerExe || wheels;
  const linuxAsset = assets.find((a) => /linux.*\.tar\.gz$/i.test(a.name));

  document.querySelectorAll('[data-gh-release="kicker"]').forEach((el) => {
    el.textContent = LANG === 'en'
      ? `Version ${ver} · Windows 10/11 x64${linuxAsset ? ' · Linux (experimental)' : ''}`
      : `Versione ${ver} · Windows 10/11 x64${linuxAsset ? ' · Linux (sperimentale)' : ''}`;
  });

  document.querySelectorAll('[data-gh-release="badge"]').forEach((el) => {
    el.textContent = dateLabel
      ? `Release ${rel.tag_name} · ${dateLabel}`
      : `Release ${rel.tag_name}`;
  });

  document.querySelectorAll('[data-gh-release="portable"]').forEach((el) => {
    if (portable?.browser_download_url) {
      el.setAttribute('href', portable.browser_download_url);
      const sz = formatBytesMb(portable.size);
      el.textContent = LANG === 'en'
        ? `⬇ Portable package (.zip${sz ? ' · ' + sz : ''})`
        : `⬇ Pacchetto portable (.zip${sz ? ' · ' + sz : ''})`;
    } else if (rel.html_url) {
      el.setAttribute('href', rel.html_url);
    }
  });

  document.querySelectorAll('[data-gh-release="secondary"]').forEach((el) => {
    if (secondaryAsset?.browser_download_url) {
      el.setAttribute('href', secondaryAsset.browser_download_url);
      const sz = formatBytesMb(secondaryAsset.size);
      if (installerExe) {
        el.textContent = LANG === 'en'
          ? `⬇ Installer (.exe${sz ? ' · ' + sz : ''})`
          : `⬇ Installer (.exe${sz ? ' · ' + sz : ''})`;
      } else {
        el.textContent = LANG === 'en'
          ? `⬇ Offline wheels (.zip${sz ? ' · ' + sz : ''})`
          : `⬇ Dipendenze offline (wheels.zip${sz ? ' · ' + sz : ''})`;
      }
    } else if (rel.html_url) {
      el.setAttribute('href', rel.html_url);
    }
  });

  document.querySelectorAll('[data-gh-release="linux"]').forEach((el) => {
    if (linuxAsset?.browser_download_url) {
      el.setAttribute('href', linuxAsset.browser_download_url);
      const sz = formatBytesMb(linuxAsset.size);
      el.textContent = LANG === 'en'
        ? `⬇ Linux (.tar.gz${sz ? ' · ' + sz : ''}, experimental)`
        : `⬇ Linux (.tar.gz${sz ? ' · ' + sz : ''}, sperimentale)`;
    } else if (rel.html_url) {
      el.setAttribute('href', rel.html_url);
    }
  });

  document.querySelectorAll('[data-gh-release="note"]').forEach((el) => {
    const linkLabel = LANG === 'en' ? `View release ${rel.tag_name} on GitHub` : `Vedi release ${rel.tag_name} su GitHub`;
    const prefix = LANG === 'en'
      ? `Live latest GitHub release: ${rel.name || rel.tag_name}.`
      : `Ultima release letta live da GitHub: ${rel.name || rel.tag_name}.`;
    el.textContent = '';
    el.appendChild(document.createTextNode(prefix + ' '));
    if (rel.html_url) {
      const a = document.createElement('a');
      a.href = rel.html_url;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      a.textContent = linkLabel + ' →';
      el.appendChild(a);
    }
  });

  document.querySelectorAll('[data-gh-release="notes-box"]').forEach((box) => {
    const bullets = extractReleaseBullets(rel.body, LANG);
    const titleEl = box.querySelector('[data-gh-notes-title]');
    const listEl = box.querySelector('[data-gh-notes-list]');
    const linkEl = box.querySelector('[data-gh-notes-link]');
    if (titleEl) {
      titleEl.textContent = LANG === 'en'
        ? `What's new in ${rel.tag_name}${dateLabel ? ' (' + dateLabel + ')' : ''}`
        : `Novità nella release ${rel.tag_name}${dateLabel ? ' (' + dateLabel + ')' : ''}`;
    }
    if (listEl) {
      listEl.innerHTML = '';
      bullets.forEach((b) => {
        const li = document.createElement('li');
        li.textContent = b;
        listEl.appendChild(li);
      });
    }
    if (linkEl && rel.html_url) {
      linkEl.href = rel.html_url;
      linkEl.textContent = LANG === 'en'
        ? `Full notes & assets for ${rel.tag_name} on GitHub →`
        : `Note complete e asset ${rel.tag_name} su GitHub →`;
    }
    box.hidden = bullets.length === 0 && !rel.html_url;
  });
}

async function initGitHubRelease() {
  const targets = document.querySelectorAll('[data-gh-release]');
  if (!targets.length) return;

  try {
    const raw = sessionStorage.getItem(RELEASE_CACHE_KEY);
    if (raw) {
      const cached = JSON.parse(raw);
      if (cached && cached.ts && Date.now() - cached.ts < RELEASE_CACHE_TTL_MS && cached.data) {
        LATEST_RELEASE_DATA = cached.data;
        renderGitHubRelease(LATEST_RELEASE_DATA);
        return;
      }
    }
  } catch (error) {
    /* ignore sessionStorage errors */
  }

  try {
    const res = await fetch(`https://api.github.com/repos/${GITHUB_REPO}/releases/latest`, {
      headers: { Accept: 'application/vnd.github+json' },
    });
    if (!res.ok) return;
    const data = await res.json();
    if (!data || !data.tag_name) return;
    LATEST_RELEASE_DATA = data;
    try {
      sessionStorage.setItem(RELEASE_CACHE_KEY, JSON.stringify({ ts: Date.now(), data }));
    } catch (error) {
      /* ignore quota errors */
    }
    renderGitHubRelease(LATEST_RELEASE_DATA);
  } catch (error) {
    /* network unavailable: keep safe static fallback */
  }
}

document.addEventListener('h3:languagechange', () => {
  if (LATEST_RELEASE_DATA) renderGitHubRelease(LATEST_RELEASE_DATA);
});

function init() {
  // applyLang/applyTheme per prime: impostano lingua e tema prima dei componenti.
  applyLang();
  applyTheme();
  // Ogni init è isolato: un errore in un componente non deve bloccare gli altri.
  [
    initTabs,
    initPipelines,
    initFilters,
    initNav,
    initCounters,
    initReveals,
    initLightbox,
    initScrollFX,
    initGitHubRelease,
  ].forEach((fn) => {
    try {
      fn();
    } catch (error) {
      console.error(`[H3Site] ${fn.name} failed:`, error);
    }
  });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init, { once: true });
} else {
  init();
}

window.H3Site = {
  get language() { return LANG; },
  get theme() { return THEME; },
  get page() { return fileName; },
  toggleLanguage: toggleLang,
  toggleTheme: toggleTheme,
};
