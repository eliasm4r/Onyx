"""Onyx : batteries des manettes, casques, souris… dans la barre des tâches. Clic sur l'icône = panneau 3D (ui/panel.html).
Les appareils sont relus toutes les 5 s (2 s panneau ouvert) ; le reste du temps tout dort."""
import ctypes, faulthandler, hashlib, json, os, platform, re, shutil, subprocess, sys, tempfile, threading, time, traceback, urllib.request, uuid, winreg
from ctypes import wintypes
import urllib.parse
import pystray, webview
import devices as D
from PIL import Image, ImageDraw, ImageFont

VERSION, REPO = '0.3.7', 'eliasm4r/Onyx'
POLL_S, POLL_OPEN_S = 5, 2                           # relecture : panneau fermé / ouvert (lecture HID ~quelques ms)
LOW = (255, 77, 125)
WIDTH = 320                                          # largeur du panneau en px CSS
HERE = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))   # dossier des fichiers, aussi dans le .exe
NO_WINDOW = 0x08000000

u32 = ctypes.windll.user32
u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # pixels physiques partout : curseur, icône, fenêtre
u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
u32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
u32.MonitorFromPoint.argtypes, u32.MonitorFromPoint.restype = [wintypes.POINT, wintypes.DWORD], ctypes.c_void_p


# ---------------------------------------------------------------- réglages et langue
PREFS = dict(notify_low=True, notify_critical=True, notify_full=True, notify_connect=True, low=20, critical=10,
             game_mode=True, red_dot=True, spin=True, theme='system', light_battery=False, auto_update=True, auto_install=True, show_off=True,
             tray_mode='off', tray_dev='', auto_off=0, off_open=False)   # off_open : groupe « déconnectés » déplié   # tray_mode : off, one (le % remplace le logo), many (une icône par appareil)
I18N = json.load(open(os.path.join(HERE, 'ui', 'i18n.json'), encoding='utf-8'))
LANGS = {0x0C: 'fr', 0x09: 'en', 0x0A: 'es', 0x07: 'de', 0x10: 'it', 0x16: 'pt'}   # langue principale Windows -> code
settings = {}


def system_lang():
    return LANGS.get(ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF, 'en')


def lang():
    return settings.get('lang') or system_lang()


def T(key, **kw):
    s = I18N.get(lang(), {}).get(key) or I18N['en'].get(key, key)
    return s.format(**kw) if kw else s


def tr(s):
    """Nom ou liaison venant de devices.py : '@clé' = à traduire."""
    return T(s[1:]) if isinstance(s, str) and s.startswith('@') else s


def prefs():
    return dict(PREFS, **settings.get('prefs', {}))


def light_theme():
    """Thème clair choisi, ou « Système » et Windows en mode clair pour les applis."""
    theme = prefs()['theme']
    if theme != 'system':
        return theme == 'light'
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as k:
            return winreg.QueryValueEx(k, 'AppsUseLightTheme')[0] == 1
    except OSError:
        return False


# ---------------------------------------------------------------- appareils
DEMO = [  # --demo : un faux appareil de chaque type, pour voir tous les modèles
    D.dev('ps5:demo', 'ps5', '@dualsense', 'USB', 100, True, 7, mac='a0ab51000001'),
    D.dev('ps4:demo', 'ps4', '@ds4', 'Bluetooth', 64, False, 6, mac='a0ab51000002'),
    D.dev('xbox:0', 'xbox', '@xbox', '@wireless', 25, False, 30),
    D.dev('hyperx', 'headset', 'HyperX Cloud III S', '@24ghz', 30, False, 120),
    D.dev('hc:1038:2202', 'headset', 'Arctis Nova 7', '@wireless', None, False, hc='1038:2202',
          caps=['sidetone', 'lights', 'inactive time', 'equalizer preset'], presets=['Default', 'Bass Boost', 'Smiley']),
    D.dev('logi:mx', 'mouse', 'MX Master 3S', '@wireless', 80, True),
    D.dev('bt:kb', 'keyboard', 'Clavier K380', 'Bluetooth', 15, False),
    D.dev('bt:buds', 'earbuds', 'Galaxy Buds2', 'Bluetooth', 55, False),
]
seen = {}    # appareils vus depuis le lancement : restent affichés (grisés) une fois déconnectés
track = {}   # clé -> (t0, pct0, en charge, dernier pct) : base du calcul d'autonomie


def eta(k, pct, chg, hours=None, now=None):
    """(heures restantes, heures avant la pleine charge) d'après la vitesse observée.
    Avant d'avoir vu 3 % de variation : vitesse apprise la dernière fois, sinon l'autonomie constructeur."""
    now = now or time.time()
    t0, p0, c0, last = track.get(k, (now, pct, chg, pct))
    if c0 != chg or (pct < p0 if chg else pct > p0):   # sens changé (branché / débranché) : on repart de zéro
        t0, p0 = now, pct
    track[k] = (t0, p0, chg, pct)
    dp, dt = abs(pct - p0), (now - t0) / 3600
    rate = dp / dt if dp >= 3 and dt > 0 else None      # % par heure
    if chg:
        return None, ((100 - pct) / rate if rate and pct < 100 else None)
    if rate and pct != last:
        settings['rates'][k] = round(rate, 2)
        save_settings()
    r = rate or settings['rates'].get(k) or (100 / hours if hours else None)
    return (pct / r if r else None), None


def light_of(d):
    """Couleur de la barre lumineuse d'une manette PlayStation : réglée par l'utilisateur ou selon la batterie."""
    if d['type'] not in ('ps5', 'ps4'):
        return None
    p = prefs()
    if p['light_battery'] and d['pct'] is not None:
        return '#00d040' if d['pct'] > 50 else '#ff7a00' if d['pct'] > p['low'] else '#ff0000'
    return settings['lights'].get(d['k'], {}).get('color')


def migrate_key(old, new):
    """Appareil passé à une nouvelle clé (ps5:0 -> MAC, corsair:2b11 -> nom) : ses réglages le suivent."""
    if not old or old == new:
        return
    moved = False
    for s in ('colors', 'names', 'lights', 'rates', 'tray', 'hidden'):
        if old in settings[s] and new not in settings[s]:
            settings[s][new] = settings[s].pop(old)
            moved = True
    if old in settings['order'] and new not in settings['order']:
        settings['order'][settings['order'].index(old)] = new
        moved = True
    if moved:
        save_settings()


def devices():
    found = DEMO if IS_DEMO else D.scan()
    for d in found:
        migrate_key(d.get('legacy'), d['k'])
        seen[d['k']] = d
    now, p, out = {d['k'] for d in found}, prefs(), []
    for k in [k for k in seen if k.startswith('usb:') and k not in now]:   # « batterie non lisible » parti : rien à garder
        del seen[k]
    for d in seen.values():
        on = d['on'] and d['k'] in now
        if d['k'] in settings['hidden'] or (not on and not p['show_off']):
            continue
        left, full_in = eta(d['k'], d['pct'], d['chg'], d.get('hours')) if on and d['pct'] is not None else (None, None)
        x = dict(d, on=on, name=settings['names'].get(d['k']) or tr(d['name']), orig=tr(d['name']), link=tr(d['link']),
                 color=settings['colors'].get(d['k']), cfg=settings['lights'].get(d['k'], {}), left=left, full_in=full_in, pad=d['k'] in D.PADS or IS_DEMO and d['type'] in ('ps5', 'ps4'),
                 calib=on and (D.calib_ok(d['k']) or IS_DEMO and d['type'] in ('ps5', 'ps4')))   # câble USB branché maintenant
        x['light'] = light_of(x)
        out.append(x)
    return in_order(out)


def in_order(devs):
    """Ordre choisi par glisser-déposer ; les appareils jamais rangés suivent, dans l'ordre où ils sont apparus."""
    idx = {k: i for i, k in enumerate(settings['order'])}
    return sorted(devs, key=lambda d: idx.get(d['k'], len(idx)))


def make_icon(devs, low=20):
    """Logo Onyx ; point rouge quand un appareil connecté passe sous le seuil (low=None : jamais de point)."""
    img = LOGO.copy()
    if low is not None and any(d['on'] and d['pct'] is not None and d['pct'] <= low and not d.get('chg') for d in devs):
        ImageDraw.Draw(img).ellipse((40, 0, 63, 23), fill=LOW, outline=(20, 20, 24), width=3)
    return img


def tooltip(devs):
    lines = ['Onyx'] + [f"{d['name']} {d['pct']} %" for d in devs if d['on'] and d['pct'] is not None]
    return '\n'.join(lines)[:127]


def taskbar_light():
    """Barre des tâches claire (SystemUsesLightTheme) : les chiffres des icônes passent en noir."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as k:
            return winreg.QueryValueEx(k, 'SystemUsesLightTheme')[0] == 1
    except OSError:
        return False


def _font(size):
    for name in ('segoeuib.ttf', 'arialbd.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def pct_icon(pct, chg, low, light):
    """Icône de 64 px avec le pourcentage en gros : rouge sous le seuil, trait vert en dessous pendant la charge."""
    img = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    txt = str(pct)
    color = LOW if (low is not None and pct <= low and not chg) else (20, 20, 24, 255) if light else (255, 255, 255, 255)
    d.text((32, 30), txt, font=_font(56 if len(txt) < 3 else 38), fill=color, anchor='mm')
    if chg:
        d.rounded_rectangle((12, 55, 52, 62), radius=3, fill=(108, 203, 95, 255))
    return img


dev_icons = {}   # clé -> icône d'appareil affichée (mode « plusieurs icônes » : un clic dessus ne fait rien)


def main_icon(devs, p):
    """Mode « une icône » : le % de l'appareil choisi remplace le logo ; logo (et point rouge) sinon ou s'il est éteint."""
    d = next((d for d in devs if p['tray_mode'] == 'one' and d['k'] == p['tray_dev'] and d['on'] and d['pct'] is not None), None)
    if d:
        return pct_icon(d['pct'], d['chg'], p['low'], taskbar_light())
    return make_icon(devs, p['low'] if p['red_dot'] else None)


def update_dev_icons(devs, low, many=True):
    """Une icône par appareil choisi, connecté et lisible ; retirée quand il s'éteint ou qu'on la désactive."""
    want = {d['k']: d for d in devs if many and settings['tray'].get(d['k']) and d['on'] and d['pct'] is not None}
    for k in [k for k in dev_icons if k not in want or stopping.is_set()]:
        dev_icons.pop(k).stop()
    light, new = taskbar_light(), False
    for k, d in want.items():
        img, title = pct_icon(d['pct'], d['chg'], low, light), f"{d['name']}: {d['pct']} %"[:127]
        ic = dev_icons.get(k)
        if ic is None:
            ic = dev_icons[k] = pystray.Icon(f'onyx-{k}', img, title)
            threading.Thread(target=ic.run, daemon=True).start()
            new = True
        else:
            ic.icon, ic.title = img, title
    if new:
        threading.Timer(3, promote_icon, kwargs={'only_new': True}).start()   # pas sous ^ : l'utilisateur les a demandées


LOGO = Image.open(os.path.join(HERE, 'icon.ico')).convert('RGBA').resize((64, 64), Image.LANCZOS)


# ---------------------------------------------------------------- manettes : lumière, LEDs, vibrations


def apply_lights(devs):
    for d in devs:
        if not d['on'] or not d['pad']:
            continue
        cfg = settings['lights'].get(d['k'], {})
        kw = {}
        if d['light']:
            kw['light'] = tuple(bytes.fromhex(d['light'][1:]))
        if cfg.get('player') is not None:
            kw['player'] = int(cfg['player'])
        if cfg.get('mic') is not None:
            kw['mic'] = bool(cfg['mic'])
        if kw and not IS_DEMO:                   # rien de réglé : on laisse la manette telle quelle
            D.pad_send(d['k'], **kw)             # renvoyé à chaque tour : Steam ou un jeu remettent leur couleur sinon


# ---------------------------------------------------------------- installation
RUN_KEY, APP_KEY, APP = r'Software\Microsoft\Windows\CurrentVersion\Run', r'Software\Onyx', 'Onyx'
SETTINGS = os.path.join(os.environ.get('APPDATA', HERE), 'Onyx', 'settings.json')
WEBVIEW2 = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
LOGFILE = os.path.join(os.path.dirname(SETTINGS), 'onyx.log')
CRASHFILE = os.path.join(os.path.dirname(SETTINGS), 'crash.log')   # trace Python d'un plantage natif (faulthandler)
STARTED = time.time()


def log(msg):
    """Une ligne horodatée dans onyx.log (gardé court) : survit à la fermeture, pour savoir pourquoi Onyx s'est arrêté."""
    if settings.get('_gone'):                        # désinstallé : ne recrée pas le dossier
        return
    try:
        os.makedirs(os.path.dirname(LOGFILE), exist_ok=True)
        old = open(LOGFILE, encoding='utf-8', errors='replace').read().splitlines()[-199:] if os.path.exists(LOGFILE) else []
        with open(LOGFILE, 'w', encoding='utf-8') as f:
            f.write('\n'.join(old + [time.strftime('%Y-%m-%d %H:%M:%S ') + msg]) + '\n')
    except OSError:
        pass


def start_crash_guard():
    """Plantage brutal (bibliothèque USB, WebView2) : rien n'a le temps d'écrire dans onyx.log.
    faulthandler écrit la pile Python dans crash.log, et Windows relance Onyx après un plantage ou un gel."""
    global _crash_fh
    tail = log_tail(1)
    if tail and not tail[0].endswith(' quit'):
        log('previous run ended without Quit (crash, freeze or killed)')
    try:
        if os.path.exists(CRASHFILE) and os.path.getsize(CRASHFILE) > 64_000:
            os.remove(CRASHFILE)
        _crash_fh = open(CRASHFILE, 'a', encoding='utf-8')
        _crash_fh.write(f'--- {time.strftime("%Y-%m-%d %H:%M:%S")} start {VERSION}\n')
        _crash_fh.flush()
        faulthandler.enable(_crash_fh, all_threads=False)   # le fil qui plante suffit
    except OSError:
        pass
    sys.excepthook = lambda t, v, tb: log('fatal error: ' + ''.join(traceback.format_exception(t, v, tb))[-600:])
    if getattr(sys, 'frozen', False):
        ctypes.windll.kernel32.RegisterApplicationRestart('--startup', 4 | 8)   # crash ou gel ; pas après une mise à jour Windows


def stop_crash_guard():
    faulthandler.disable()
    fh = globals().get('_crash_fh')
    if fh:
        fh.close()


def crashed():
    """Le lancement précédent s'est arrêté sur une erreur (pile dans crash.log ou erreur fatale dans onyx.log),
    pas sur Quitter ni un arrêt de Windows."""
    try:
        crash = open(CRASHFILE, encoding='utf-8', errors='replace').read().split('\n--- ')[-1].strip().splitlines()[1:]
    except OSError:
        crash = []
    return bool(crash) or 'fatal error' in '\n'.join(log_tail(200)).rsplit(' start ', 1)[-1]


def log_tail(n=15):
    try:
        return open(LOGFILE, encoding='utf-8', errors='replace').read().splitlines()[-n:]
    except OSError:
        return []
DEFAULTS = lambda: dict(colors={}, names={}, hidden={}, lights={}, rates={}, tray={}, prefs={}, lang=None, order=[])


def launch_cmd():
    if getattr(sys, 'frozen', False):
        return f'"{sys.executable}" --startup'
    return f'"{os.path.join(os.path.dirname(sys.executable), "pythonw.exe")}" "{os.path.abspath(__file__)}" --startup'


def autostart_on(_=None):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP)
        return True
    except OSError:
        return False


def set_autostart(on):
    if IS_DEMO:
        return
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, APP, 0, winreg.REG_SZ, launch_cmd())
        else:
            try:
                winreg.DeleteValue(k, APP)
            except FileNotFoundError:
                pass


def installed():
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, APP_KEY).Close()
        return True
    except OSError:
        return False


def known_folder(guid):
    """Dossier Windows (bureau, OneDrive compris) d'après son identifiant ; None s'il n'existe pas."""
    buf, g = ctypes.c_wchar_p(), (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(guid).bytes_le)
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(buf)):
        return None
    try:
        return buf.value
    finally:
        ctypes.windll.ole32.CoTaskMemFree(buf)


def desktop_lnk():
    desk = known_folder('B4BFCC3A-DB2C-424C-B029-7FE99A87C641')   # FOLDERID_Desktop
    return os.path.join(desk, 'Onyx.lnk') if desk and os.path.isdir(desk) else None


def write_lnk(path, target):
    """Raccourci par WScript.Shell via .NET (déjà chargé pour le panneau) : pas de PowerShell, que les antivirus bloquent."""
    import clr  # noqa: F401  (charge .NET)
    from System import Activator, Type
    from System.Reflection import BindingFlags
    t = Type.GetTypeFromProgID('WScript.Shell')
    lnk = t.InvokeMember('CreateShortcut', BindingFlags.InvokeMethod, None, Activator.CreateInstance(t), [path])
    lt = lnk.GetType()
    for name, v in (('TargetPath', target), ('WorkingDirectory', os.path.dirname(target)), ('IconLocation', target + ',0'), ('Description', APP)):
        lt.InvokeMember(name, BindingFlags.SetProperty, None, lnk, [v])
    lt.InvokeMember('Save', BindingFlags.InvokeMethod, None, lnk, None)


def shortcut_setup(exe=None, lnk=None, key=APP_KEY):
    """Créé une seule fois sur le bureau : si l'utilisateur le supprime, il ne revient pas ; sinon il suit l'exe s'il est déplacé.
    Le drapeau n'est posé que si le raccourci existe vraiment (avant : posé même quand il partait dans le mauvais dossier)."""
    exe, lnk = exe or sys.executable, lnk or desktop_lnk()
    if not lnk:
        log('shortcut: no desktop folder')
        return
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
            try:
                winreg.QueryValueEx(k, 'DesktopShortcut')   # nouveau nom : ceux que l'ancien code a ratés l'ont une fois
                if os.path.exists(lnk):
                    write_lnk(lnk, exe)
            except FileNotFoundError:
                write_lnk(lnk, exe)
                if os.path.exists(lnk):
                    winreg.SetValueEx(k, 'DesktopShortcut', 0, winreg.REG_DWORD, 1)
                else:
                    log(f'shortcut: not created at {lnk}')
    except Exception:
        log(f'shortcut: {sys.exc_info()[1]!r}')


def first_run_setup():
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:   # ancien nom de l'appli
        try:
            winreg.DeleteValue(k, 'BatteryTray')
        except FileNotFoundError:
            pass
    if autostart_on():
        set_autostart(True)                          # rafraîchit le chemin si le .exe a été déplacé
    if getattr(sys, 'frozen', False):
        # restes de la dernière mise à jour, effacés après 30 s : d'ici là l'ancienne version peut encore reprendre sa place
        threading.Timer(30, clear_old, (sys.executable,)).start()
        threading.Thread(target=shortcut_setup, daemon=True).start()


def promote_icon(only_new=False):
    """Windows 11 range les nouvelles icônes sous ^ : on montre la nôtre, une seule fois (premier lancement).
    only_new : seulement les entrées que Windows vient de créer (sans choix de l'utilisateur), pour les icônes d'appareils."""
    if not getattr(sys, 'frozen', False):
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Control Panel\NotifyIconSettings') as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                with winreg.OpenKey(root, winreg.EnumKey(root, i), 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                    try:
                        path = winreg.QueryValueEx(k, 'ExecutablePath')[0]
                    except OSError:
                        continue
                    if os.path.basename(path).lower() == os.path.basename(sys.executable).lower():
                        if only_new:
                            try:
                                winreg.QueryValueEx(k, 'IsPromoted')
                                continue                 # déjà réglée, par Windows ou par l'utilisateur
                            except OSError:
                                pass
                        winreg.SetValueEx(k, 'IsPromoted', 0, winreg.REG_DWORD, 1)
    except OSError:
        pass


def load_settings():
    s = DEFAULTS()
    try:
        with open(SETTINGS, encoding='utf-8') as f:
            s.update(json.load(f))
    except (OSError, ValueError):
        pass
    if s['tray'] and 'tray_mode' not in s['prefs']:
        s['prefs']['tray_mode'] = 'many'
    if isinstance(s['hidden'], list):
        s['hidden'] = dict.fromkeys(s['hidden'], '')
    return s


SAVE_LOCK = threading.Lock()


def save_settings():
    """Appelé par la boucle et par le panneau (un fil par appel) : une écriture à la fois, sinon le fichier se corrompt."""
    if IS_DEMO or not settings or settings.get('_gone'):
        return
    with SAVE_LOCK:
        data = json.dumps(settings)                  # dumps (C, d'un bloc) : pas de dict modifié en cours d'écriture
        os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
        with open(SETTINGS + '.tmp', 'w', encoding='utf-8') as f:
            f.write(data)
        os.replace(SETTINGS + '.tmp', SETTINGS)      # écriture atomique : jamais de fichier à moitié écrit


def ensure_webview2():
    """Le panneau s'affiche avec Microsoft WebView2 (déjà présent sur Windows 11) ; sinon on l'installe. False si impossible."""
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, rf'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{WEBVIEW2}'),
                       (winreg.HKEY_CURRENT_USER, rf'Software\Microsoft\EdgeUpdate\Clients\{WEBVIEW2}')):
        try:
            with winreg.OpenKey(root, path) as k:
                if winreg.QueryValueEx(k, 'pv')[0] not in ('', '0.0.0.0'):
                    return True
        except OSError:
            pass
    u32.MessageBoxW(None, T('n_webview'), APP, 0x40)
    setup = os.path.join(tempfile.gettempdir(), 'MicrosoftEdgeWebview2Setup.exe')
    try:
        urllib.request.urlretrieve('https://go.microsoft.com/fwlink/p/?LinkId=2124703', setup)   # installeur officiel Microsoft
        return subprocess.run([setup, '/silent', '/install'], check=False).returncode == 0
    except OSError:                                  # pas d'internet
        u32.MessageBoxW(None, T('n_webview_fail'), APP, 0x10)
        return False


def uninstall():
    if u32.MessageBoxW(None, T('q_uninstall'), APP, 0x4 | 0x20 | 0x40000) != 6:   # Oui / Non, au premier plan
        return
    if not IS_DEMO:
        set_autostart(False)
        try:
            os.remove(desktop_lnk() or '')
        except OSError:
            pass
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, APP_KEY)
        except OSError:
            pass
        settings['_gone'] = True                     # plus aucune écriture
        stop_crash_guard()                           # crash.log ouvert = impossible à effacer
        shutil.rmtree(os.path.dirname(SETTINGS), ignore_errors=True)
    u32.MessageBoxW(None, T('n_uninstalled'), APP, 0x40 | 0x40000)
    quit_app()


# ---------------------------------------------------------------- rapport de diagnostic
def report(devs):
    lines = [f'Onyx {VERSION} · Windows {platform.version()} · {lang()}', '', '[devices]']
    lines += [f"{d['k']} | {d['type']} | {d['orig']} | {d['link']} | {d['pct']} % | chg={d['chg']} on={d['on']}" for d in devs]
    try:
        lines += ['', '[hid]'] + D.hid_summary()
    except Exception as e:
        lines += ['', f'[hid] {e!r}']
    try:
        lines += ['', '[sources]'] + D.status()
    except Exception as e:
        lines += ['', f'[sources] {e!r}']
    lines += ['', '[errors]'] + (D.LOG[-10:] or ['-'])
    lines += ['', '[log]'] + (log_tail() or ['-'])
    try:
        crash = open(CRASHFILE, encoding='utf-8', errors='replace').read().strip().splitlines()
    except OSError:
        crash = []
    if crash:
        lines += ['', '[crash]'] + crash[-40:]
    return anon('\n'.join(lines))


def anon(text):
    """Rapport public : adresses MAC, numéros de série, identifiants Bluetooth et nom d'utilisateur Windows masqués.
    Un même identifiant donne toujours le même code court : le rapport reste lisible (deux manettes = deux codes)."""
    code = lambda m: 'id-' + hashlib.sha256(re.sub(r'[:-]', '', m.group().lower()).encode()).hexdigest()[:6]
    text = re.sub(r'\b(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}\b', code, text)
    text = re.sub(r'\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b', code, text)
    text = re.sub(r'\b[0-9a-fA-F]{12,}\b', code, text)
    return re.sub(r'(?i)(\\users\\)[^\\\s]+', r'\1<user>', text)


def copy_text(text):
    k32 = ctypes.windll.kernel32
    k32.GlobalAlloc.restype = k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalLock.argtypes = k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    u32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    data = (text + '\0').encode('utf-16-le')
    mem = k32.GlobalAlloc(0x2, len(data))            # GMEM_MOVEABLE : le presse-papiers en devient propriétaire
    ctypes.memmove(k32.GlobalLock(mem), data, len(data))
    k32.GlobalUnlock(mem)
    if u32.OpenClipboard(None):
        u32.EmptyClipboard()
        u32.SetClipboardData(13, mem)                # CF_UNICODETEXT
        u32.CloseClipboard()


def copy_report():
    copy_text(report(panel._devs or []))
    icon.notify(T('n_report'), APP)


def issue_url(text, limit=7000):
    """Page « nouvelle issue » GitHub pré-remplie ; rapport trop long pour l'adresse : il est dans le presse-papiers."""
    q = lambda body: f'https://github.com/{REPO}/issues/new?' + urllib.parse.urlencode(dict(title=f'Report: Onyx {VERSION}', body=body))
    url = q(f'<!-- What happened? Which device? -->\n\n\n```\n{text}\n```\n')
    return url if len(url) <= limit else q('<!-- What happened? Which device? -->\n\n\nReport (paste it here with Ctrl+V):\n\n')


def send_report():
    """Rien n'est envoyé : la page GitHub s'ouvre remplie, la personne relit et clique sur « Create »."""
    text = report(panel._devs or [])
    copy_text(text)
    os.startfile(issue_url(text))
    icon.notify(T('n_send_report'), APP)


# ---------------------------------------------------------------- mises à jour (dernière release GitHub)
update = {}


def newer(a, b):
    try:
        return tuple(map(int, a.split('.'))) > tuple(map(int, b.split('.')))
    except ValueError:
        return False


def pick_release(rels, version):
    """Release la plus récente, plus récente que version (pré-versions comprises, brouillons exclus)."""
    best = None
    for x in rels:
        tag = (x.get('tag_name') or '').lstrip('v')
        if not x.get('draft') and newer(tag, (best or {}).get('tag_name', version).lstrip('v')):
            best = x
    return best


UPDATE_EVERY_S = 6 * 3600


def managed():
    """Onyx installé par winget ou Scoop : c'est le gestionnaire de paquets qui le met à jour, pas Onyx."""
    exe = sys.executable.lower()
    return any(x in exe for x in ('\\scoop\\apps\\', '\\winget\\packages\\', '\\winget\\links\\'))


def find_update(timeout=15):
    """Remplit `update` si GitHub a une version plus récente ; True dans ce cas."""
    try:
        req = urllib.request.Request(f'https://api.github.com/repos/{REPO}/releases?per_page=10', headers={'User-Agent': APP})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            rels = json.load(r)                      # pas /latest : il ignore les pré-versions
    except (OSError, ValueError):
        return False
    rel = pick_release(rels, VERSION)
    if not rel:
        return False
    v = rel['tag_name'].lstrip('v')
    # Onyx-Windows.exe : nom que les versions <= 0.2.9 (installateur sans retour arrière) ne reconnaissent pas
    assets = {a.get('name', '').lower(): a for a in rel.get('assets', [])}
    asset = assets.get('onyx-windows.exe') or assets.get('onyx.exe') or {}
    url = asset.get('browser_download_url')
    update.update(v=v, url=url, sha=str(asset.get('digest') or '').removeprefix('sha256:').lower() or None, page=rel.get('html_url') or f'https://github.com/{REPO}/releases/latest')
    return True


def can_auto_install():
    """Installation sans clic possible : exe compilé, hors winget/Scoop, réglage actif, moins de 3 échecs pour cette version."""
    return (bool(update.get('url')) and getattr(sys, 'frozen', False) and not IS_DEMO and not managed() and prefs()['auto_install']
            and settings.get('update_fails', {}).get(update['v'], 0) < 3)


def install_failed():
    fails = settings.setdefault('update_fails', {})
    fails[update['v']] = fails.get(update['v'], 0) + 1
    save_settings()                                  # 3 échecs : on n'essaie plus seul, le bouton du panneau reste là


def check_update():
    """Toutes les 6 h pendant qu'Onyx tourne (au lancement, c'est startup_update qui s'en charge)."""
    if managed() or not find_update():
        return
    icon.update_menu()
    panel.push_state()                           # pas de notification Windows : l'écran du panneau et le menu suffisent
    if can_auto_install() and not install_update(auto=True, args=('--startup',)):
        install_failed()


def stale_instances(exe):
    """PID des anciens Onyx encore en mémoire, lancés depuis une version remplacée (Onyx.exe.old…)."""
    k32, out = ctypes.windll.kernel32, []
    pids, need = (wintypes.DWORD * 4096)(), wintypes.DWORD()
    if not ctypes.windll.psapi.EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(need)):
        return out
    prefix = os.path.normcase(exe + '.old')
    for pid in pids[:need.value // 4]:
        h = k32.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            continue
        buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) and os.path.normcase(buf.value).startswith(prefix):
            out.append(pid)
        k32.CloseHandle(h)
    return out


def clear_old(exe):
    """Ferme les anciennes versions restées bloquées en mémoire puis efface leurs fichiers (Onyx.exe.old, .old2…).
    Sans ça, une ancienne version figée garde Onyx.exe.old verrouillé et la mise à jour suivante échoue."""
    k32 = ctypes.windll.kernel32
    for pid in stale_instances(exe):
        h = k32.OpenProcess(0x0001 | 0x00100000, False, pid)   # PROCESS_TERMINATE | SYNCHRONIZE
        if h:
            k32.TerminateProcess(h, 0)
            k32.WaitForSingleObject(h, 3000)
            k32.CloseHandle(h)
    folder, name = os.path.split(exe)
    for f in os.listdir(folder or '.'):
        if f.lower().startswith((name.lower() + '.old', name.lower() + '.bad')):
            try:
                os.remove(os.path.join(folder, f))
            except OSError:
                pass


def old_name(exe):
    """Nom libre pour mettre l'exe en cours de côté (Onyx.exe.old, sinon .old2, .old3… si l'ancien est encore verrouillé)."""
    n = 1
    while os.path.exists(exe + ('.old' if n == 1 else f'.old{n}')):
        n += 1
    return exe + ('.old' if n == 1 else f'.old{n}')


def swap_in(exe, tries=20, wait=.5):
    """Met Onyx.exe.new à la place d'Onyx.exe ; l'ancien est mis de côté (Windows laisse renommer un .exe en cours).
    L'antivirus verrouille souvent le .exe qui vient d'être téléchargé : on réessaie ~10 s. Si ça échoue quand même,
    l'ancien reprend sa place : il doit toujours rester un Onyx.exe (sinon le raccourci ne lance plus rien)."""
    old = old_name(exe)
    os.replace(exe, old)
    for i in range(tries):
        try:
            os.replace(exe + '.new', exe)
            return old
        except OSError:
            if i == tries - 1:
                os.replace(old, exe)                 # retour à l'ancienne version
                raise
            time.sleep(wait)


INSTALL_LOCK = threading.Lock()


def install_update(auto=False, progress=None, args=None):
    """Une seule installation à la fois (bouton du panneau, menu, vérification des 6 h écrivent le même .new)."""
    if not INSTALL_LOCK.acquire(blocking=False):
        return True                                  # déjà en cours : elle s'en charge
    try:
        return _install_update(auto, progress, args)
    finally:
        INSTALL_LOCK.release()


def _install_update(auto=False, progress=None, args=None):
    """Télécharge le nouvel Onyx.exe, prend la place de l'ancien (renommé .old, supprimé au prochain lancement) et redémarre."""
    if not update:
        return False
    if not getattr(sys, 'frozen', False) or not update.get('url'):
        os.startfile(update['page'])                 # lancé depuis les sources : on ouvre la page de la release
        return True
    exe = sys.executable
    try:
        log(f'update to {update.get("v")}: downloading')
        urllib.request.urlretrieve(update['url'], exe + '.new',
                                   (lambda n, bs, total: progress(n * bs, total)) if progress else None)
        with open(exe + '.new', 'rb') as f:
            if f.read(2) != b'MZ' or os.path.getsize(exe + '.new') < 1_000_000:
                raise OSError('not an exe')
            f.seek(0)
            if update.get('sha') and hashlib.sha256(f.read()).hexdigest() != update['sha']:
                raise OSError('checksum mismatch')   # téléchargement tronqué ou abîmé : jamais installé
        with open(exe + '.new', 'rb+') as f:
            os.fsync(f.fileno())                     # sur le disque avant les renommages : une coupure ne laisse pas un exe vide
        clear_old(exe)
        old = swap_in(exe)
    except Exception:                                # réseau, antivirus, dossier protégé… : téléchargement à la main
        D.LOG.append(f'update failed: {sys.exc_info()[1]!r}')
        log(f'update to {update.get("v")} failed: {sys.exc_info()[1]!r}')
        try:
            os.remove(exe + '.new')
        except OSError:
            pass
        if auto:                                     # au lancement : pas de page qui s'ouvre toute seule, on réessaiera
            return False
        icon.notify(T('n_update_fail'), APP)
        os.startfile(update['page'])
        return False
    log(f'updated to {update.get("v")}, starting it')
    if not new_version_started(exe, old, args if args is not None else (('--startup',) if '--startup' in sys.argv else ())):
        return False                                 # l'ancienne version a repris sa place et continue de tourner
    quit_app()
    return True


def new_version_started(exe, old, args=(), within=8):
    """Lance la nouvelle version et surveille ses premières secondes. Si elle s'arrête sur une erreur,
    l'ancienne reprend sa place (celle-ci, qui tourne toujours) : il reste toujours un Onyx qui marche."""
    global MUTEX
    try:
        p = relaunch(exe, '--updated', *args)
        end = time.time() + within
        while p.poll() is None and time.time() < end:
            time.sleep(.2)
        if p.returncode in (None, 0):                # tourne encore, ou a passé la main à un Onyx déjà ouvert
            log('new version is running')
            return True
        why = f'exit code {p.returncode}'
    except OSError:
        why = repr(sys.exc_info()[1])
    log(f'new version stopped right after starting ({why}): previous version put back')
    try:
        os.replace(exe, exe + '.bad')
        os.replace(old, exe)
    except OSError:
        log(f'could not put the previous version back: {sys.exc_info()[1]!r}')
    MUTEX = ctypes.windll.kernel32.CreateMutexW(None, False, r'Local\OnyxBattery')
    return False


def relaunch(exe, *args):
    ctypes.windll.kernel32.CloseHandle(MUTEX)       # le nouveau ne doit pas se croire déjà lancé
    # nouveau processus indépendant : sinon il réutilise le dossier _MEI de l'ancien, que l'ancien ne peut plus supprimer
    return subprocess.Popen([exe, *args], env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1'), cwd=os.path.dirname(exe),
                     close_fds=True, creationflags=0x00000008 | 0x00000200)   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


# ---------------------------------------------------------------- panneau
class MONITORINFO(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT), ('rcWork', wintypes.RECT), ('dwFlags', wintypes.DWORD)]


def ui_state():
    return dict(t=dict(I18N['en'], **I18N.get(lang(), {})), lang=lang(), langs={c: v['_name'] for c, v in I18N.items()},
                prefs=prefs(), tray=settings['tray'], autostart=autostart_on(), hidden=[{'k': k, 'name': n} for k, n in settings['hidden'].items()],
                version=VERSION, update=update.get('v'), news=settings.get('news') and T('news'))


class Panel:
    """Fenêtre web cachée en permanence, affichée au clic sur l'icône.
    Méthodes publiques = API appelée par ui/panel.html."""

    def __init__(self):
        self._hwnd = None
        self._height = 330
        self._visible = self._pinned = False
        self._shown_at = 0
        self._devs = None
        self._ready = False
        self._opened_once = False
        self._welcome = WELCOME
        self._updating = False
        self.loaded = threading.Event()
        self._mon = None

    # --- appelé par le JS
    def ready(self):
        self._ready = True
        self.push_state()
        if self._updating:
            window.evaluate_js(f'setUpdating({json.dumps(dict(old=VERSION, new=update["v"], p=0))})')
            self.loaded.set()
            return
        if self._devs:
            self.push(self._devs)
        if self._welcome:
            window.evaluate_js('setWelcome(true)')
        if OPEN_ON_START and not self._opened_once:  # lancé à la main : on montre tout de suite les appareils trouvés
            self._opened_once = True
            self._pinned = not self._welcome           # l'accueil ne se ferme pas en cliquant ailleurs
            self.show()

    def finish(self, autostart):
        """Bouton Terminer de l'accueil."""
        if not IS_DEMO:
            set_autostart(bool(autostart))
            winreg.CreateKey(winreg.HKEY_CURRENT_USER, APP_KEY).Close()
            promote_icon()
        self._welcome = False
        self.hide()
        window.evaluate_js('setWelcome(false)')
        icon.notify(T('n_tray'), APP)

    def set_color(self, k, color):
        settings['colors'][k] = color
        save_settings()

    def set_tray(self, k, on):
        """Afficher le pourcentage de cet appareil en icône dans la barre des tâches."""
        if on:
            settings['tray'][k] = True
        else:
            settings['tray'].pop(k, None)
        save_settings()
        refresh.set()

    def set_pref(self, name, value):
        if name == 'autostart':
            set_autostart(bool(value))
        elif name == 'theme' and value not in ('system', 'dark', 'light') or name == 'tray_mode' and value not in ('off', 'one', 'many'):
            return
        elif name in PREFS:
            settings['prefs'][name] = type(PREFS[name])(value)
            save_settings()
        self.push_state()
        refresh.set()

    def set_lang(self, code):
        if code in I18N:
            settings['lang'] = code
            save_settings()
            icon.update_menu()
            self.push_state()
            refresh.set()

    def rename(self, k, name):
        name = (name or '').strip()[:40]
        if name:
            settings['names'][k] = name
        else:
            settings['names'].pop(k, None)           # vide : retour au nom d'origine
        save_settings()
        refresh.set()

    def hide_device(self, k, name):
        settings['hidden'][k] = name
        save_settings()
        self.push_state()
        refresh.set()

    def unhide(self, k):
        settings['hidden'].pop(k, None)
        save_settings()
        self.push_state()
        refresh.set()

    def set_order(self, keys):
        """Nouvel ordre de la liste (glisser-déposer) ; les clés absentes (groupe replié) gardent leur rang relatif."""
        if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
            return
        settings['order'] = keys + [k for k in settings['order'] if k not in keys]
        save_settings()
        refresh.set()

    def forget(self, k):
        seen.pop(k, None)
        if k in settings['order']:
            settings['order'].remove(k)
        for s in ('colors', 'names', 'lights', 'rates', 'tray'):
            settings[s].pop(k, None)
        save_settings()
        refresh.set()

    def pad(self, k, what, value):
        """Lumière (#rrggbb ou None), LEDs joueur (0-4), LED micro : retenus et renvoyés à chaque reconnexion."""
        ok = {'color': value is None or isinstance(value, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', value),
              'player': value is None or type(value) is int and 0 <= value <= 4,
              'mic': value is None or isinstance(value, bool)}
        if ok.get(what):                             # une valeur invalide ferait échouer la boucle à chaque tour
            settings['lights'].setdefault(k, {})[what] = value
            save_settings()
            refresh.set()                            # envoyé par la boucle, qui est seule à parler aux manettes

    def vibrate(self, k):
        return IS_DEMO or D.pad_vibrate(k)

    def calibrate(self, k, action):
        """Calibration des joysticks (center, range_begin, range_end, save) -> [ok, détail]."""
        if IS_DEMO:
            time.sleep(1)
            return [True, 'temporary']
        return list(D.pad_calibrate(k, action))

    def power_off(self, k):
        return IS_DEMO or D.bt_disconnect((seen.get(k) or {}).get('mac'))

    def headset(self, k, what, value):
        d = seen.get(k) or {}
        return IS_DEMO or bool(d.get('hc')) and D.hc_set(d['hc'], what, value)

    def open_release(self):
        os.startfile(f'https://github.com/{REPO}/releases/tag/v{VERSION}')

    def news_seen(self):
        settings.pop('news', None)
        save_settings()

    def report(self):
        copy_report()

    def send_report(self):
        send_report()

    def uninstall(self):
        uninstall()

    def install_update(self):
        return install_update()

    def fit(self, _w, h):
        self._height = int(h)
        if self._visible:
            self._place()

    def close(self):
        if not self._welcome and not self._updating:
            self.hide()

    def blur(self):
        if not self._pinned or self._updating:
            return
        if time.time() - self._shown_at < .5:
            time.sleep(.15)   # la vue web envoie de fausses pertes de focus à l'ouverture : on vérifie le vrai premier plan
        fg = u32.GetForegroundWindow()
        if fg and (fg == self._hwnd or u32.GetAncestor(fg, 2) == self._hwnd) or over_icon():   # GA_ROOT
            return                                   # clic sur l'icône : c'est on_click qui referme
        self.hide()

    # --- côté Python
    def on_loaded(self):
        self._hwnd = window.native.Handle.ToInt64()                       # pas FindWindow : une autre instance peut avoir le même titre
        ex = u32.GetWindowLongPtrW(self._hwnd, -20)                       # GWL_EXSTYLE
        u32.SetWindowLongPtrW(self._hwnd, -20, (ex | 0x80) & ~0x40000)    # TOOLWINDOW, pas APPWINDOW : hors barre des tâches
        window.native.FormClosing += on_session_end                       # après celui de pywebview, qui a déjà refusé la fermeture
        corner = ctypes.c_int(2)                                          # DWMWCP_ROUND : coins arrondis Windows 11
        ctypes.windll.dwmapi.DwmSetWindowAttribute(self._hwnd, 33, ctypes.byref(corner), 4)

    def push_state(self):
        if not self._ready:
            return
        window.evaluate_js(f'setState({json.dumps(ui_state())})')

    def push(self, devs):
        self._devs = devs
        if self._ready:
            window.evaluate_js(f'setDevices({json.dumps(devs)})')

    def open_page(self, page):
        if self._ready and not self._welcome:
            window.evaluate_js(f'openPage({json.dumps(page)})')
            self._pinned = True
            self.show()

    def _screen(self):
        """(zone de travail, écran entier, échelle) de l'écran principal."""
        mi = MONITORINFO(ctypes.sizeof(MONITORINFO))
        u32.GetMonitorInfoW(ctypes.c_void_p(self._mon), ctypes.byref(mi))
        dpi = wintypes.UINT()
        if ctypes.windll.shcore.GetDpiForMonitor(ctypes.c_void_p(self._mon), 0, ctypes.byref(dpi), ctypes.byref(wintypes.UINT())):
            dpi.value = u32.GetDpiForWindow(self._hwnd)
        return mi.rcWork, mi.rcMonitor, dpi.value / 96

    def _place(self):
        """Coin de l'écran principal côté barre des tâches (en bas à droite, en haut, à gauche…)."""
        wa, ma, scale = self._screen()
        m = round(12 * scale)
        w, h = round(WIDTH * scale), min(self._height, wa.bottom - wa.top - 2 * m)   # jamais plus haut que l'écran
        if self._welcome or self._updating:
            x, y = (wa.left + wa.right - w) // 2, (wa.top + wa.bottom - h) // 2
        else:
            x = wa.left + m if wa.left > ma.left else wa.right - w - m   # barre à gauche : panneau à gauche
            y = wa.top + m if wa.top > ma.top else wa.bottom - h - m     # barre en haut : panneau en haut
        # HWND_TOPMOST, SWP_NOACTIVATE | SWP_SHOWWINDOW
        u32.SetWindowPos(self._hwnd, wintypes.HWND(-1), x, y, w, h, 0x10 | 0x40)

    def show(self):
        if not self._hwnd:
            return
        first = not self._visible
        self._visible = True
        if first:   # toujours l'écran principal (celui qui contient le point 0,0)
            self._shown_at = time.time()
            self._mon = u32.MonitorFromPoint(wintypes.POINT(0, 0), 1)   # MONITOR_DEFAULTTOPRIMARY
            wa, _, scale = self._screen()                                 # hauteur dispo en px CSS : les pages défilent au-delà
            window.evaluate_js(f'setMaxH({int((wa.bottom - wa.top) / scale) - 24})')
        window.show()                                                    # via pywebview, sinon la vue web reste vide
        self._place()
        u32.SetForegroundWindow(self._hwnd)                               # focus : un clic ailleurs le referme
        if first:
            window.evaluate_js('setVisible(true)')
            refresh.set()

    def hide(self):
        if not self._visible:
            return
        self._visible = self._pinned = False
        window.hide()
        window.evaluate_js('setVisible(false)')

    def on_click(self):
        if self._welcome:
            self.show()
        elif self._pinned:
            self.hide()
        else:
            self._pinned = True
            self.show()


class NOTIFYICONIDENTIFIER(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('hWnd', wintypes.HWND), ('uID', wintypes.UINT), ('guid', ctypes.c_byte * 16)]


def over_icon():
    """Souris sur l'icône Onyx : la perte de focus vient d'un clic dessus, qui refermera le panneau lui-même."""
    nid = NOTIFYICONIDENTIFIER(ctypes.sizeof(NOTIFYICONIDENTIFIER), icon._hwnd, id(icon) & 0xFFFFFFFF)   # uID = id() tronqué, comme pystray
    rc, pt = wintypes.RECT(), wintypes.POINT()
    if ctypes.windll.shell32.Shell_NotifyIconGetRect(ctypes.byref(nid), ctypes.byref(rc)) or not u32.GetCursorPos(ctypes.byref(pt)):
        return False
    return rc.left <= pt.x < rc.right and rc.top <= pt.y < rc.bottom


class TrayIcon(pystray.Icon):
    def _on_notify(self, wparam, lparam):
        if lparam == 0x0202:        # WM_LBUTTONUP : clic
            panel.on_click()
        else:
            super()._on_notify(wparam, lparam)


# ---------------------------------------------------------------- boucle
refresh = threading.Event()
stopping = threading.Event()   # Quitter : la boucle doit finir, sinon le processus (et son verrou) survit sans fenêtre


def alerts(devs, flags, p, first=False, now=None):
    """Messages à notifier. flags retient par appareil ce qui a déjà été signalé (une fois par charge/décharge)
    et quand il a été vu connecté (connexion = absent depuis plus d'une minute)."""
    now, out = now or time.time(), []
    for d in devs:
        st = flags.setdefault(d['k'], {'f': set(), 't': 0})
        f, pct = st['f'], d['pct']
        if not d['on']:
            continue
        if now - st['t'] > 60 and p['notify_connect']:
            out.append(T('n_connect', name=d['name'], pct=pct) if pct is not None else T('n_connect_unknown', name=d['name']))
        st['t'] = now
        if pct is None:
            continue
        if d['chg']:
            f -= {'low', 'crit'}
            if pct >= 100 and 'full' not in f:
                f.add('full')
                if p['notify_full']:
                    out.append(T('n_full', name=d['name']))
        else:
            f.discard('full')
            if pct <= p['critical'] and 'crit' not in f:
                f |= {'low', 'crit'}
                if p['notify_critical']:
                    out.append(T('n_critical', name=d['name'], pct=pct))
            elif pct <= p['low'] and 'low' not in f:
                f.add('low')
                if p['notify_low']:
                    out.append(T('n_low', name=d['name'], pct=pct))
    return [] if first else out   # au lancement : on note l'état sans notifier


def busy():
    """Jeu ou vidéo en plein écran, présentation : Windows lui-même retient ses notifications."""
    st = ctypes.c_int()
    return ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(st)) == 0 and st.value in (2, 3, 4)


offed = {}   # clé -> moment « touchée » au moment où on l'a éteinte : une seule tentative par période d'inactivité


def auto_off(devs, minutes, now=None, off=None):
    """Éteint les manettes Bluetooth que personne n'a touchées depuis `minutes` (0 = jamais)."""
    now, off = now or time.time(), off or D.bt_disconnect
    for d in devs:
        if minutes and d['on'] and d['link'] == 'Bluetooth' and d.get('mac') and d.get('touched')                 and now - d['touched'] > minutes * 60 and offed.get(d['k']) != d['touched']:
            offed[d['k']] = d['touched']
            log(f"{d['k']}: not touched for {minutes} min, turned off")
            if not IS_DEMO:
                off(d['mac'])


def poll_once(flags, first, pending):
    devs = devices()
    p = prefs()
    apply_lights(devs)
    icon.icon = main_icon(devs, p)
    icon.title = tooltip(devs)
    update_dev_icons(devs, p['low'], p['tray_mode'] == 'many')
    auto_off(devs, p['auto_off'])
    panel.push(devs)
    msgs = alerts(devs, flags, p, first)
    if msgs and p['game_mode'] and busy():
        return pending + msgs                        # résumé à la sortie du jeu
    if msgs or pending and not busy():
        icon.notify('\n'.join(([T('n_game')] + pending if pending else []) + msgs)[:255], APP)
        return []
    return pending


def startup_update():
    """Comme geng-fi : nouvelle version trouvée au lancement -> petite carte « Mise à jour » au centre, téléchargement,
    puis la nouvelle version s'ouvre seule (l'ancienne n'apparaît jamais). En cas d'échec, Onyx démarre normalement."""
    panel.loaded.wait(15)
    panel.show()
    def progress(done, total):
        if total > 0 and time.time() - progress.t > .1:
            progress.t = time.time()
            window.evaluate_js(f'setUpdating({json.dumps(dict(old=VERSION, new=update["v"], p=min(done / total, 1)))})')
    progress.t = 0
    if install_update(auto=True, progress=progress):
        return
    install_failed()
    panel._updating = False
    window.evaluate_js('setUpdating(null)')
    if OPEN_ON_START:                                # lancé à la main : on montre les appareils comme d'habitude
        panel._pinned = True
        panel._place()
    else:
        panel.hide()
    poll_loop(checked=True)


def poll_loop(checked=False):
    threading.Thread(target=icon.run, daemon=True).start()
    if prefs()['auto_update'] and not IS_DEMO and not checked:
        threading.Thread(target=check_update, daemon=True).start()
    flags, first, pending, checked = {}, True, [], time.time()
    while not stopping.is_set():
        # Onyx peut tourner des jours : on recherche une mise à jour toutes les 6 h, jamais en plein jeu ni panneau ouvert
        if time.time() - checked > UPDATE_EVERY_S and prefs()['auto_update'] and not IS_DEMO and not panel._visible and not busy():
            checked = time.time()
            threading.Thread(target=check_update, daemon=True).start()
        try:
            pending = poll_once(flags, first, pending)
        except Exception:                            # une erreur ne doit jamais figer le panneau sur « Recherche »
            D.LOG.append(traceback.format_exc())
        first = False
        refresh.wait(POLL_OPEN_S if panel._visible else POLL_S)
        refresh.clear()


def quit_app():
    log('quit')
    stopping.set()
    refresh.set()                                    # réveille la boucle tout de suite
    # filet : une lecture d'appareil bloquée ou WebView2 lent ne doit jamais garder Onyx (et son verrou) en vie
    threading.Timer(3, os._exit, (0,)).start()
    try:
        icon.stop()
        for ic in list(dev_icons.values()):
            ic.stop()
        window.destroy()
    except Exception:
        os._exit(0)


def build_menu():
    item = pystray.MenuItem
    langs = [item(v['_name'], (lambda c: lambda: panel.set_lang(c))(c), checked=(lambda c: lambda _: lang() == c)(c), radio=True)
             for c, v in I18N.items()]
    return pystray.Menu(
        item(lambda _: T('m_update', v=update.get('v', '')), lambda: threading.Thread(target=install_update).start(),
             visible=lambda _: bool(update)),
        item(lambda _: T('m_prefs'), lambda: panel.open_page('prefs')),
        item(lambda _: T('m_language'), pystray.Menu(*langs)),
        item(lambda _: T('m_autostart'), lambda: (set_autostart(not autostart_on()), panel.push_state()), checked=autostart_on),
        pystray.Menu.SEPARATOR,
        item(lambda _: T('m_report'), copy_report),
        item(lambda _: T('m_send_report'), send_report),
        item(lambda _: T('m_uninstall'), lambda: threading.Thread(target=uninstall).start()),
        item(lambda _: T('m_quit'), quit_app))


def main():
    global panel, icon, window, settings, MUTEX
    threading.excepthook = lambda a: log('thread error: ' + ''.join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback))[-600:])
    settings = load_settings()
    if not IS_DEMO:                                  # le verrou d'abord : un 2e Onyx n'écrit rien
        for _ in range(50 if '--updated' in sys.argv else 1):   # tout juste installée : l'ancienne version finit de se fermer
            MUTEX = ctypes.windll.kernel32.CreateMutexW(None, False, 'Local\\OnyxBattery')
            if ctypes.windll.kernel32.GetLastError() != 183:
                break
            ctypes.windll.kernel32.CloseHandle(MUTEX)
            time.sleep(.2)
        else:                                        # ERROR_ALREADY_EXISTS : Onyx tourne déjà
            u32.MessageBoxW(None, T('n_running'), APP, 0x40)
            return
    if settings.get('version') != VERSION and installed() and newer(VERSION, settings.get('version') or '0'):
        settings['news'] = True                      # mis à jour (seul ou à la main) : « Quoi de neuf » à la prochaine ouverture
    settings['version'] = VERSION
    save_settings()
    panel = Panel()
    if not ensure_webview2():
        return
    # mise à jour avant tout (4 s au plus sans réponse) ; pas juste après en avoir installé une
    panel._updating = ('--updated' not in sys.argv and not WELCOME and prefs()['auto_update'] and getattr(sys, 'frozen', False)
                       and not IS_DEMO and not managed() and find_update(timeout=4) and can_auto_install())
    if not IS_DEMO:
        first_run_setup()
    icon = TrayIcon('onyx', make_icon([]), 'Onyx', build_menu())
    window = webview.create_window('Onyx', os.path.join(HERE, 'ui', 'panel.html'), js_api=panel, width=WIDTH, height=330,
                                   frameless=True, hidden=True, on_top=True, resizable=False,
                                   background_color='#F4F4F7' if light_theme() else '#1F1F22')   # pas d'éclair sombre en thème clair
    window.events.loaded += panel.on_loaded
    window.events.closing += on_closing
    if '--updated' in sys.argv:                      # on vient de se mettre à jour tout seul : on le dit, une fois
        threading.Timer(4, lambda: icon.notify(T('n_updated', v=VERSION), APP)).start()
    if not IS_DEMO:
        if crashed():                                # le précédent s'est planté : on propose d'envoyer le rapport
            threading.Timer(5, lambda: icon.notify(T('n_crashed'), APP)).start()
        start_crash_guard()
    log(f'start {VERSION}')
    webview.start(startup_update if panel._updating else poll_loop, http_server=True)
    if not stopping.is_set() and not u32.GetSystemMetrics(0x2000):   # SM_SHUTTINGDOWN ; fenêtre détruite sans Quitter (WebView2 tombé…) : Onyx revient
        log('window gone without Quit')
        if getattr(sys, 'frozen', False) and time.time() - STARTED > 60:   # pas de boucle si ça casse dès le lancement
            relaunch(sys.executable, '--startup')
    os._exit(0)                                      # on ne laisse aucun fil traîner


def on_session_end(_sender, args):
    """Arrêt de Windows : on laisse faire. Refuser (comme pour une fermeture ordinaire) bloquait l'extinction du PC."""
    if int(args.CloseReason) == 1:                   # CloseReason.WindowsShutDown
        args.Cancel = False
        log('Windows is closing the session: quit')


def on_closing():
    if stopping.is_set():
        return True
    log('close blocked')
    threading.Thread(target=panel.hide, daemon=True).start()   # pas sur le fil de l'interface : evaluate_js y attendrait
    return False                                     # False annule la fermeture


def self_test():
    global settings, LOGFILE
    LOGFILE = os.path.join(tempfile.gettempdir(), 'onyx-test.log')
    D.self_test()
    d = tempfile.mkdtemp()
    exe = os.path.join(d, 'Onyx.exe')
    real, fails = os.replace, [0]
    def flaky(a, b):                                 # .new verrouillé (antivirus) pendant `fails` essais
        if a.endswith('.new') and fails[0] > 0:
            fails[0] -= 1
            raise PermissionError('locked')
        real(a, b)
    try:
        os.replace = flaky
        for n, ok in ((3, True), (99, False)):
            open(exe, 'w').write('old'); open(exe + '.new', 'w').write('new'); fails[0] = n
            try:
                swap_in(exe, tries=5, wait=0)
            except OSError:
                assert not ok
            assert open(exe).read() == ('new' if ok else 'old')   # jamais sans Onyx.exe
            for f in os.listdir(d):
                os.remove(os.path.join(d, f))
    finally:
        os.replace = real
        shutil.rmtree(d, ignore_errors=True)
    for pct, chg, light in ((5, False, False), (72, True, True), (100, False, False)):
        assert pct_icon(pct, chg, 20, light).getbbox()                # quelque chose est dessiné
    assert any(p[:3] == LOW[:3] for p in pct_icon(5, False, 20, False).get_flattened_data())          # sous le seuil : rouge
    assert not any(p[:3] == LOW[:3] for p in pct_icon(80, False, 20, False).get_flattened_data())
    assert any(p[:3] == (108, 203, 95) for p in pct_icon(50, True, 20, False).get_flattened_data())   # trait de charge
    settings = dict(DEFAULTS(), _gone=True)          # _gone : le test n'écrit jamais le vrai fichier de réglages
    settings['lang'] = 'fr'
    for code, s in I18N.items():                       # même jeu de clés dans toutes les langues
        assert set(s) == set(I18N['fr']), code
    assert tr('@dualsense') == 'Manette DualSense' and tr('USB') == 'USB' and T('n_low', name='X', pct=5) == 'X : batterie faible (5 %).'
    settings['lang'] = 'de'
    assert tr('@wireless') == 'Kabellos'
    settings['lang'] = 'fr'
    assert system_lang() in I18N
    assert light_theme() in (True, False)
    settings['prefs']['theme'] = 'light'
    assert light_theme()
    settings['prefs'].pop('theme')
    low = lambda devs: make_icon(devs).getpixel((52, 11))[:3] == LOW
    assert make_icon([]).size == (64, 64) and not low([])
    assert low([dict(on=True, pct=15)]) and not low([dict(on=True, pct=15, chg=True)]) and not low([dict(on=False, pct=0)])
    assert not low([dict(on=True, pct=None)]) and make_icon([dict(on=True, pct=15)], None).getpixel((52, 11))[:3] != LOW
    assert tooltip([dict(on=True, pct=50, name='Pad'), dict(on=False, pct=0, name='X')]) == 'Onyx\nPad 50 %'
    assert launch_cmd().endswith('--startup')
    # autonomie : 10 % en 1 h -> 10 %/h ; à 70 % il reste 7 h ; vitesse retenue pour la prochaine fois
    t = 1000.0
    assert eta('a', 80, False, hours=8, now=t) == (8 * .8, None)          # au début : autonomie constructeur
    assert eta('a', 70, False, now=t + 3600) == (7, None) and settings['rates']['a'] == 10
    track.clear()
    assert eta('a', 50, False, now=t) == (5, None)                       # vitesse apprise
    assert eta('b', 40, True, now=t) == (None, None)
    assert eta('b', 60, True, now=t + 1800) == (None, 1)                 # +20 % en 30 min -> 40 % en 1 h
    assert eta('b', 58, False, now=t + 1900)[1] is None                  # débranché : on repart
    # lumière selon la batterie
    settings['prefs']['light_battery'] = True
    assert light_of(dict(type='ps5', k='p', pct=80)) == '#00d040' and light_of(dict(type='ps5', k='p', pct=15)) == '#ff0000'
    assert light_of(dict(type='mouse', k='m', pct=15)) is None
    settings['prefs']['light_battery'] = False
    settings['lights']['p'] = {'color': '#123456'}
    assert light_of(dict(type='ps4', k='p', pct=80)) == '#123456'
    # raccourci : créé une fois, drapeau seulement s'il existe, pas recréé s'il a été supprimé, suit l'exe
    d, key = tempfile.mkdtemp(), r'Software\OnyxTest'
    lnk = os.path.join(d, 'Onyx.lnk')
    try:
        shortcut_setup(r'C:\A\Onyx.exe', lnk, key)
        assert os.path.exists(lnk)
        shortcut_setup(r'C:\B\Onyx.exe', lnk, key)
        data = open(lnk, 'rb').read()                                     # suit l'exe déplacé
        assert any(r'C:\B'.encode(c) in data for c in ('ascii', 'utf-16-le')) and r'C:\A'.encode('ascii') not in data
        os.remove(lnk)
        shortcut_setup(r'C:\A\Onyx.exe', lnk, key)
        assert not os.path.exists(lnk)
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        shutil.rmtree(d, ignore_errors=True)
    assert desktop_lnk() and desktop_lnk().endswith('Onyx.lnk')
    # pourcentage dans la barre des tâches
    pad1 = dict(k='p', on=True, pct=42, chg=False)
    p1 = dict(prefs(), tray_mode='one', tray_dev='p')
    assert main_icon([pad1], p1).tobytes() == pct_icon(42, False, p1['low'], taskbar_light()).tobytes()
    assert main_icon([dict(pad1, on=False)], p1).tobytes() == make_icon([]).tobytes()          # éteint : logo
    assert main_icon([pad1], dict(p1, tray_mode='many')).tobytes() == make_icon([]).tobytes()
    # extinction automatique : une seule fois par période d'inactivité, jamais en USB ni à 0 (désactivé)
    calls, bt = [], dict(k='b', on=True, link='Bluetooth', mac='a0ab51000001', touched=1)
    for devs, mins in (([bt], 0), ([dict(bt, link='USB')], 10), ([bt], 10), ([bt], 10), ([dict(bt, touched=500)], 10)):
        auto_off(devs, mins, now=1000, off=calls.append)
    assert calls == ['a0ab51000001']
    rels = [dict(tag_name='v0.3.0', draft=True), dict(tag_name='v0.2.1'), dict(tag_name='v0.1.0'), dict(tag_name='v0.2.5', prerelease=True)]
    assert pick_release(rels, '0.2.0')['tag_name'] == 'v0.2.5' and pick_release(rels, '0.2.5') is None
    assert newer('0.10.0', '0.9.1') and not newer('0.2.0', '0.2.0') and not newer('beta', '0.1.0')
    # notifications
    pad = lambda pct, chg=False, on=True: [dict(k='pad', name='Manette', on=on, pct=pct, chg=chg)]
    p, fl, t = prefs(), {}, 1000
    assert alerts(pad(15), fl, p, first=True, now=t) == []                       # état initial : pas de notif
    assert alerts(pad(15), fl, p, now=t + 5) == []                               # déjà noté
    assert alerts(pad(9), fl, p, now=t + 10) == ['Manette : plus que 9 %, pense à le recharger.']
    assert alerts(pad(8), fl, p, now=t + 15) == []                               # une seule fois
    assert alerts(pad(40, chg=True), fl, p, now=t + 20) == []                    # recharge : on réarme
    assert alerts(pad(100, chg=True), fl, p, now=t + 25) == ['Manette : charge terminée (100 %).']
    assert alerts(pad(100, chg=True), fl, p, now=t + 30) == []
    assert alerts(pad(19), fl, p, now=t + 35) == ['Manette : batterie faible (19 %).']
    assert alerts(pad(0, on=False), fl, p, now=t + 40) == []                     # déconnecté : rien
    assert alerts(pad(64), fl, p, now=t + 200) == ['Connecté : Manette · 64 %']   # revenu après plus d'une minute
    assert alerts(pad(5), dict(fl), dict(p, notify_critical=False), now=t + 205) == []   # notification désactivée
    assert alerts([dict(k='h', name='Casque', on=True, pct=None, chg=False)], fl, p, now=t) == ['Connecté : Casque']
    assert 'Onyx' in report([dict(k='a', type='ps5', orig='Pad', link='USB', pct=5, chg=False, on=True)])
    # nouvelle clé d'un appareil : tous ses réglages suivent, rien n'écrase un réglage déjà posé sur la nouvelle
    settings['names']['corsair:2b11'], settings['hidden']['corsair:2b11'], settings['order'] = 'Clavier', 'K65', ['x', 'corsair:2b11']
    settings['colors']['corsair:k65'] = '#000000'
    settings['colors']['corsair:2b11'] = '#ffffff'
    migrate_key('corsair:2b11', 'corsair:k65')
    assert settings['names']['corsair:k65'] == 'Clavier' and 'corsair:k65' in settings['hidden'] and settings['order'] == ['x', 'corsair:k65']
    assert settings['colors']['corsair:k65'] == '#000000' and 'corsair:2b11' not in settings['names']
    migrate_key(None, 'a')
    for s in ('names', 'hidden', 'colors'):
        settings[s].clear()
    # ordre de la liste : choisi d'abord, les autres ensuite dans leur ordre d'apparition
    settings['order'] = []
    pnl0 = Panel()
    pnl0.set_order(['c', 'a'])
    pnl0.set_order(['a'])                                  # groupe replié : 'c' n'est pas dans la liste envoyée
    assert settings['order'] == ['a', 'c'] and [d['k'] for d in in_order([dict(k=x) for x in 'xcba'])] == ['a', 'c', 'x', 'b']
    pnl0.set_order('nope')
    pnl0.forget('c')
    assert settings['order'] == ['a']
    # rapport public : identifiants masqués, toujours le même code pour le même appareil
    r = anon(r'ps5:a0ab51c0ffee | AA:BB:CC:DD:EE:FF {0b1c2d3e-0000-1111-2222-333344445555} C:\Users\Elias\x.py 054c:0ce6 0x00007ff812345678')
    assert 'a0ab51c0ffee' not in r and 'AA:BB' not in r and '0b1c2d3e' not in r and 'Elias' not in r, r
    assert '054c:0ce6' in r and '0x00007ff812345678' in r and anon('a0ab51c0ffee') == anon('A0:AB:51:C0:FF:EE')
    assert len(issue_url('x')) < 7000 and 'x%0A' in issue_url('x') and len(issue_url('y' * 9000)) < 7000
    # manette : valeurs invalides refusées (elles feraient échouer la boucle à chaque tour)
    pnl = Panel()
    for what, v, ok in (('color', '#12ab34', True), ('color', 'red', False), ('color', None, True), ('player', 3, True),
                        ('player', 9, False), ('player', True, False), ('mic', True, True), ('mic', 'x', False)):
        settings['lights'].pop('z', None)
        pnl.pad('z', what, v)
        assert ('z' in settings['lights']) == ok, (what, v)
    # plusieurs fils sauvent en même temps : le fichier reste lisible
    global SETTINGS
    real_set, SETTINGS = SETTINGS, os.path.join(tempfile.mkdtemp(), 'settings.json')
    settings.pop('_gone')
    try:
        def hammer(i):
            for j in range(200):
                settings['rates'][f'{i}-{j}'] = j
                save_settings()
        ts = [threading.Thread(target=hammer, args=(i,)) for i in range(6)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert len(json.load(open(SETTINGS, encoding='utf-8'))['rates']) >= 200
    finally:
        settings['_gone'] = True
        shutil.rmtree(os.path.dirname(SETTINGS), ignore_errors=True)
        SETTINGS = real_set
    # mise à jour : un Onyx.exe.old verrouillé (ancienne version figée) ne bloque plus le remplacement
    d = tempfile.mkdtemp()
    exe = os.path.join(d, 'Onyx.exe')
    for f in ('Onyx.exe', 'Onyx.exe.old', 'Onyx.exe.old2'):
        open(os.path.join(d, f), 'w').close()
    assert old_name(exe) == exe + '.old3'
    shutil.copy(os.path.join(os.environ['SystemRoot'], 'System32', 'PING.EXE'), exe + '.old')
    stale = subprocess.Popen([exe + '.old', '-n', '30', '127.0.0.1'], stdout=subprocess.DEVNULL, creationflags=NO_WINDOW)
    time.sleep(.5)
    assert stale.pid in stale_instances(exe)
    clear_old(exe)
    assert stale.wait(5) is not None and sorted(os.listdir(d)) == ['Onyx.exe']
    os.remove(exe)
    os.rmdir(d)
    print('ok')


IS_DEMO = '--demo' in sys.argv
OPEN_ON_START = '--startup' not in sys.argv
WELCOME = '--welcome' in sys.argv or (OPEN_ON_START and not IS_DEMO and not installed())
MUTEX = None

if __name__ == '__main__':
    self_test() if '--test' in sys.argv else main()
