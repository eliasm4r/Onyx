// Faux Onyx : le vrai panneau (app/panel.html, copié depuis ui/ au déploiement) dans une iframe,
// et ici tout ce que fait la partie Python : appareils inventés, réglages, notifications, menu de l'icône.
"use strict";
(function () {
  const $ = id => document.getElementById(id);
  const desk = $('desk'), fly = $('fly'), frame = $('app'), tray = $('tray'), menu = $('menu'), sub = $('sub');
  const LANGS = ['en', 'fr', 'es', 'de', 'it', 'pt'];
  const PAGE = document.documentElement.lang.slice(0, 2), BASE = PAGE === 'en' ? '' : '../', STAGE = desk.hasAttribute('data-stage');
  // libellés des boutons sous le panneau, dans la langue de la page
  const L = {
    en: {plug: 'Plug in the DualSense', unplug: 'Unplug the DualSense', xon: 'Turn on the Xbox controller', xoff: 'Turn off the Xbox controller',
         bon: 'Take the AirPods out', boff: 'Put the AirPods back', mon: 'Use the mouse for hours', moff: 'Stop using the mouse',
         nodemo: 'Not in the demo: the real one asks first, then removes its settings and shortcut.'},
    fr: {plug: 'Brancher la DualSense', unplug: 'Débrancher la DualSense', xon: 'Allumer la manette Xbox', xoff: 'Éteindre la manette Xbox',
         bon: 'Sortir les AirPods', boff: 'Ranger les AirPods', mon: 'Utiliser la souris des heures', moff: 'Lâcher la souris',
         nodemo: 'Pas dans la démo : le vrai demande d\'abord, puis retire ses réglages et son raccourci.'},
  }[PAGE] || {};
  const PREFS = {notify_low: true, notify_critical: true, notify_full: true, notify_connect: true, low: 20, critical: 10,
                 game_mode: true, red_dot: true, spin: true, theme: 'dark', light_battery: false, auto_update: true, show_off: true};
  // appareils inventés ; hours = autonomie annoncée, sert à « x h restantes »
  const devs = [
    {k: 'ps5:demo', type: 'ps5', name: '@dualsense', link: 'Bluetooth', pct: 72, chg: false, on: true, hours: 7},
    {k: 'xbox:0', type: 'xbox', name: '@xbox', link: '@wireless', pct: 58, chg: false, on: false, hours: 30},
    {k: 'hc:1038:2202', type: 'headset', name: 'Arctis Nova 7', link: '@wireless', pct: 41, chg: false, on: true, hours: 38,
     hc: '1038:2202', caps: ['sidetone', 'lights', 'inactive time', 'equalizer preset'], presets: ['Default', 'Bass Boost', 'Smiley']},
    {k: 'logi:mx', type: 'mouse', name: 'MX Master 3S', link: '@wireless', pct: 34, chg: false, on: true, hours: 70},
    {k: 'bt:buds', type: 'earbuds', name: 'AirPods Pro', link: 'Bluetooth', pct: 80, chg: false, on: false, hours: 6},
  ];
  const st = {lang: LANGS.includes(PAGE) ? PAGE : 'en',
              prefs: {...PREFS}, colors: {}, names: {}, lights: {}, hidden: {}, autostart: true, welcome: !STAGE};
  let I18N = null, win = null, ready = false, visible = false, pinned = false, quit = false, notified = {};

  const T = (k, v = {}) => (!I18N ? k : (I18N[st.lang] || {})[k] ?? I18N.en[k] ?? k).replace(/\{(\w+)\}/g, (_, x) => v[x]);
  const tr = s => typeof s === 'string' && s.startsWith('@') ? T(s.slice(1)) : s;

  function state() {
    return {t: {...I18N.en, ...I18N[st.lang]}, lang: st.lang, langs: Object.fromEntries(LANGS.map(c => [c, I18N[c]._name])),
            prefs: st.prefs, autostart: st.autostart, hidden: Object.entries(st.hidden).map(([k, name]) => ({k, name})),
            version: 'demo', update: null};
  }
  function view() {
    return devs.filter(d => !st.hidden[d.k] && (d.on || st.prefs.show_off)).map(d => {
      const on = d.on, live = on && d.pct != null;
      const light = (d.type === 'ps5' || d.type === 'ps4') ? (st.prefs.light_battery ? (d.pct > 50 ? '#00d040' : d.pct > st.prefs.low ? '#ff7a00' : '#ff0000')
                    : (st.lights[d.k] || {}).color || null) : null;
      return {...d, on, name: st.names[d.k] || tr(d.name), orig: tr(d.name), link: tr(d.link), color: st.colors[d.k] || null,
              cfg: st.lights[d.k] || {}, left: live && !d.chg ? d.pct / (100 / d.hours) : null,
              full_in: live && d.chg && d.pct < 100 ? (100 - d.pct) / 45 : null, pad: d.type === 'ps5' || d.type === 'ps4', light};
    });
  }
  const js = (fn, ...a) => { if (ready && win && win[fn]) win[fn](...a); };
  const push = () => { js('setDevices', view()); drawIcon(); };
  const pushState = () => js('setState', state());

  // --- l'API que panel.html appelle (Panel en Python)
  const api = {
    ready() { ready = true; pushState(); push(); if (st.welcome) js('setWelcome', true); },
    finish(auto) { st.autostart = !!auto; st.welcome = false; hide(); js('setWelcome', false); toast(T('n_tray')); },
    set_color(k, c) { st.colors[k] = c; },
    set_pref(name, v) { if (name === 'autostart') st.autostart = !!v; else if (name in PREFS) st.prefs[name] = typeof PREFS[name] === 'number' ? Number(v) : v; pushState(); push(); },
    set_lang(c) { if (LANGS.includes(c)) { st.lang = c; $('tLang').value = c; pushState(); push(); } },
    rename(k, n) { n = (n || '').trim().slice(0, 40); if (n) st.names[k] = n; else delete st.names[k]; push(); },
    hide_device(k, n) { st.hidden[k] = n; pushState(); push(); },
    unhide(k) { delete st.hidden[k]; pushState(); push(); },
    forget(k) { delete st.colors[k]; delete st.names[k]; delete st.lights[k]; push(); },
    pad(k, what, v) { (st.lights[k] = st.lights[k] || {})[what] = v; push(); },
    vibrate() { return true; },
    power_off(k) { const d = devs.find(x => x.k === k); if (d) { d.on = false; push(); } return true; },
    headset() { return true; },
    report() { toast(T('n_report')); },
    uninstall() { toast(L.nodemo); },
    install_update() { return false; },
    fit(_w, h) { frame.style.height = Math.round(h / devicePixelRatio) + 'px'; },
    close() { if (!st.welcome) hide(); },
    blur() {},
  };
  const wrap = Object.fromEntries(Object.entries(api).map(([k, f]) => [k, (...a) => Promise.resolve(f(...a))]));

  function boot() {
    if (frame.src) return;
    frame.addEventListener('load', () => {
      win = frame.contentWindow;
      win.pywebview = {api: wrap};
      win.dispatchEvent(new Event('pywebviewready'));
    });
    frame.src = BASE + frame.dataset.src;
  }

  // --- panneau : ouvert au clic sur l'icône, fermé par un clic ailleurs
  function show(page) {
    if (quit || !I18N) return;
    boot(); visible = true; desk.classList.add('used', 'open'); fly.classList.add('show'); tray.classList.add('open');
    const go = () => { if (!ready) return setTimeout(go, 100); js('setVisible', true); if (page) js('openPage', page); };
    go();
  }
  function hide() { visible = false; desk.classList.remove('open'); fly.classList.remove('show'); tray.classList.remove('open'); js('setVisible', false); }
  tray.addEventListener('click', e => { e.stopPropagation(); closeMenus(); visible ? (st.welcome || STAGE || hide()) : show(); });
  desk.addEventListener('click', e => { closeMenus(); if (!STAGE && visible && !st.welcome && !fly.contains(e.target)) hide(); });

  // --- menu du clic droit, comme pystray
  function closeMenus() { menu.classList.remove('show'); sub.classList.remove('show'); }
  function item(label, fn, opts = {}) {
    const b = document.createElement('button');
    b.textContent = label;
    if (opts.on) b.classList.add('on');
    if (opts.radio) b.classList.add('radio');
    if (opts.sub) b.classList.add('sub');
    b.addEventListener('click', e => { e.stopPropagation(); if (opts.sub) return opts.sub(b); closeMenus(); fn && fn(); });
    if (opts.sub) b.addEventListener('mouseenter', () => opts.sub(b)); else b.addEventListener('mouseenter', () => sub.classList.remove('show'));
    return b;
  }
  const place = (m, x, y) => {
    m.classList.add('show');
    const r = desk.getBoundingClientRect();
    m.style.left = Math.max(8, Math.min(x, r.width - m.offsetWidth - 8)) + 'px';
    m.style.top = Math.max(8, Math.min(y, r.height - 48 - m.offsetHeight - 4)) + 'px';
  };
  tray.addEventListener('contextmenu', e => {
    e.preventDefault(); e.stopPropagation();
    if (visible && !st.welcome && !STAGE) hide();
    desk.classList.add('used');
    menu.replaceChildren(
      item(T('m_prefs'), () => show('prefs')),
      item(T('m_language'), null, {sub: b => {
        sub.replaceChildren(...LANGS.map(c => item(I18N[c]._name, () => api.set_lang(c), {on: c === st.lang, radio: true})));
        sub.classList.add('show');                       // à gauche du menu (l'icône est à droite de l'écran), à droite s'il n'y a pas la place
        const r = desk.getBoundingClientRect(), br = b.getBoundingClientRect(), mr = menu.getBoundingClientRect();
        const left = mr.left - r.left - sub.offsetWidth + 2;
        place(sub, left >= 8 ? left : mr.right - r.left - 2, br.top - r.top - 4);
      }}),
      item(T('m_autostart'), () => { st.autostart = !st.autostart; pushState(); }, {on: st.autostart}),
      document.createElement('hr'),
      item(T('m_report'), () => api.report()),
      item(T('m_uninstall'), () => api.uninstall()),
      item(T('m_quit'), () => { hide(); quit = true; tray.classList.add('gone'); $('quit').classList.add('show'); }));
    const r = desk.getBoundingClientRect();
    place(menu, e.clientX - r.left - menu.offsetWidth, e.clientY - r.top - 10);
  });
  $('restart').addEventListener('click', e => { e.stopPropagation(); quit = false; tray.classList.remove('gone'); $('quit').classList.remove('show'); show(); });

  // --- notifications Windows
  function toast(text) {
    const el = document.createElement('div');
    el.className = 'toast';
    el.innerHTML = `<img src="${BASE}img/logo.png" alt=""><b>Onyx</b><p></p>`;
    el.querySelector('p').textContent = text;
    $('toasts').append(el);
    setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 300); }, 5200);
  }
  function alerts(d, before) {
    const name = st.names[d.k] || tr(d.name), p = st.prefs;
    if (d.on && !before.on) { if (p.notify_connect) toast(T('n_connect', {name, pct: d.pct})); notified[d.k] = 0; return; }
    if (!d.on) return;
    if (d.chg) { if (d.pct >= 100 && before.pct < 100 && p.notify_full) toast(T('n_full', {name})); notified[d.k] = 0; return; }
    if (d.pct <= p.critical && before.pct > p.critical && p.notify_critical && notified[d.k] < 2) { notified[d.k] = 2; toast(T('n_critical', {name, pct: d.pct})); }
    else if (d.pct <= p.low && before.pct > p.low && p.notify_low && !notified[d.k]) { notified[d.k] = 1; toast(T('n_low', {name, pct: d.pct})); }
  }

  // --- les boutons « faire arriver quelque chose »
  const dev = k => devs.find(d => d.k === k);
  function change(k, fn) { const d = dev(k), before = {...d}; fn(d); alerts(d, before); push(); }
  function toggle(btn, on) { btn.setAttribute('aria-pressed', on); }
  $('tPlug').addEventListener('click', () => { const d = dev('ps5:demo'); change('ps5:demo', x => { x.chg = !x.chg; x.link = x.chg ? 'USB' : 'Bluetooth'; }); toggle($('tPlug'), d.chg);
    $('tPlug').textContent = d.chg ? L.unplug : L.plug; });
  $('tXbox').addEventListener('click', () => { const d = dev('xbox:0'); change('xbox:0', x => x.on = !x.on); toggle($('tXbox'), d.on);
    $('tXbox').textContent = d.on ? L.xoff : L.xon; });
  $('tBuds').addEventListener('click', () => { const d = dev('bt:buds'); change('bt:buds', x => x.on = !x.on); toggle($('tBuds'), d.on);
    $('tBuds').textContent = d.on ? L.boff : L.bon; });
  let drain = false;
  $('tDrain').addEventListener('click', () => { drain = !drain; toggle($('tDrain'), drain);
    if (drain && dev('logi:mx').pct <= 3) change('logi:mx', x => { x.pct = 34; });
    $('tDrain').textContent = drain ? L.moff : L.mon; });
  setInterval(() => {
    const ps = dev('ps5:demo'), mx = dev('logi:mx');
    if (ps.chg && ps.pct < 100) change('ps5:demo', x => x.pct = Math.min(100, x.pct + 2));
    if (drain && mx.pct > 2) change('logi:mx', x => x.pct -= 1);
  }, 450);

  // --- icône de la barre des tâches : logo, point rouge si une batterie est faible (comme make_icon)
  const logo = new Image(); logo.src = BASE + 'img/logo.png'; logo.onload = () => drawIcon();
  function drawIcon() {
    const c = $('ico').getContext('2d');
    c.clearRect(0, 0, 36, 36);
    if (logo.complete) c.drawImage(logo, 0, 0, 36, 36);
    const low = devs.some(d => d.on && d.pct != null && !d.chg && !st.hidden[d.k] && d.pct <= st.prefs.low);
    if (low && st.prefs.red_dot) { c.fillStyle = '#ff3b30'; c.beginPath(); c.arc(28, 8, 7, 0, 7); c.fill(); }
    tray.title = devs.filter(d => d.on && !st.hidden[d.k]).map(d => `${st.names[d.k] || tr(d.name)}: ${d.pct} %`).join('\n');
  }
  const clock = () => { const d = new Date(); $('clock').innerHTML = d.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'}) + '<br>' + d.toLocaleDateString(); };
  clock(); setInterval(clock, 10000);

  fetch(BASE + 'app/i18n.json').then(r => r.json()).then(j => {
    I18N = j;
    const sel = $('tLang');
    sel.innerHTML = LANGS.map(c => `<option value="${c}">${I18N[c]._name}</option>`).join('');
    sel.value = st.lang;
    sel.addEventListener('change', () => api.set_lang(sel.value));
    drawIcon();
    // le panneau (three.js + modèles 3D) ne se charge qu'à l'approche de la démo
    new IntersectionObserver((es, o) => { if (es.some(e => e.isIntersecting)) { STAGE ? show() : boot(); o.disconnect(); } }, {rootMargin: '300px'}).observe(desk);
  });
})();
