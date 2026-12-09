"""Onyx : batteries des manettes, casques, souris… dans la barre des tâches. Clic sur l'icône = panneau 3D (ui/panel.html).
Les appareils sont relus toutes les 5 s (2 s panneau ouvert) ; le reste du temps tout dort."""
import ctypes, json, os, subprocess, sys, tempfile, threading, time, urllib.request, winreg
from ctypes import wintypes
import pystray, webview
import devices as D
from PIL import Image, ImageDraw

POLL_S, POLL_OPEN_S = 5, 2                           # relecture : panneau fermé / ouvert (lecture HID ~quelques ms)
LOW, GREEN, WHITE = (255, 77, 125), (108, 203, 95), (240, 240, 244)
WIDTH = 320                                          # largeur du panneau en px CSS
HERE = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))   # dossier des fichiers, aussi dans le .exe

u32 = ctypes.windll.user32
u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # pixels physiques partout : curseur, icône, fenêtre
u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
u32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t


# ---------------------------------------------------------------- appareils
DEMO = [  # --demo : un faux appareil de chaque type, pour voir tous les modèles
    D.dev('ps5:0', 'ps5', 'Manette DualSense', 'USB', 100, True, 7),
    D.dev('ps4:0', 'ps4', 'Manette DualShock 4', 'Bluetooth', 64, False, 6),
    D.dev('xbox:0', 'xbox', 'Manette Xbox', 'Sans fil', 25, False, 30),
    D.dev('hyperx', 'headset', 'HyperX Cloud III S', '2,4 GHz', 30, False, 120),
    D.dev('logi:mx', 'mouse', 'MX Master 3S', 'Sans fil', 80, True),
    D.dev('bt:kb', 'keyboard', 'Clavier K380', 'Bluetooth', 15, False),
    D.dev('bt:buds', 'earbuds', 'Galaxy Buds2', 'Bluetooth', 55, False),
]
seen = {}   # appareils vus depuis le lancement : restent affichés (grisés) une fois déconnectés


def devices():
    found = DEMO if IS_DEMO else D.scan()
    for d in found:
        seen[d['k']] = d
    now = {d['k'] for d in found}
    return [dict(d, on=d['on'] and d['k'] in now, color=settings['colors'].get(d['k'])) for d in seen.values()]


def make_icon(devs):
    """Batterie la plus faible des appareils connectés : blanc, vert si un appareil charge, rouge + point sous 20 %."""
    levels = [d['pct'] for d in devs if d['on']]
    low = any(d['on'] and d['pct'] <= 20 and not d.get('chg') for d in devs)
    chg = any(d['on'] and d.get('chg') for d in devs)
    img = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle((3, 18, 53, 46), 7, outline='white', width=4)
    dr.rounded_rectangle((55, 27, 61, 37), 2, fill='white')
    if levels:
        dr.rounded_rectangle((10, 25, 10 + max(3, round(36 * min(levels) / 100)), 39), 3, fill=LOW if low else GREEN if chg else WHITE)
    if low:
        dr.ellipse((46, 2, 62, 18), fill=LOW)
    if chg:   # éclair : au moins un appareil en charge
        dr.polygon([(33, 10), (18, 34), (28, 34), (24, 54), (40, 28), (30, 28), (36, 10)], fill='white', outline=(20, 20, 24), width=2)
    return img


# ---------------------------------------------------------------- installation
RUN_KEY, APP_KEY, APP = r'Software\Microsoft\Windows\CurrentVersion\Run', r'Software\Onyx', 'Onyx'
SETTINGS = os.path.join(os.environ.get('APPDATA', HERE), 'Onyx', 'settings.json')
WEBVIEW2 = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'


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
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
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


def first_run_setup():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:   # ancien nom de l'appli
        try:
            winreg.DeleteValue(k, 'BatteryTray')
        except FileNotFoundError:
            pass
    if autostart_on():
        set_autostart(True)                          # rafraîchit le chemin si le .exe a été déplacé


def load_settings():
    try:
        with open(SETTINGS, encoding='utf-8') as f:
            return dict({'colors': {}}, **json.load(f))
    except (OSError, ValueError):
        return {'colors': {}}


def save_settings():
    if IS_DEMO:
        return
    os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
    with open(SETTINGS + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(settings, f)
    os.replace(SETTINGS + '.tmp', SETTINGS)          # écriture atomique : jamais de fichier à moitié écrit


def ensure_webview2():
    """Le panneau s'affiche avec Microsoft WebView2 (déjà présent sur Windows 11) ; sinon on l'installe."""
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, rf'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{WEBVIEW2}'),
                       (winreg.HKEY_CURRENT_USER, rf'Software\Microsoft\EdgeUpdate\Clients\{WEBVIEW2}')):
        try:
            with winreg.OpenKey(root, path) as k:
                if winreg.QueryValueEx(k, 'pv')[0] not in ('', '0.0.0.0'):
                    return
        except OSError:
            pass
    u32.MessageBoxW(None, "Installation du composant d'affichage Microsoft WebView2 (une seule fois)…", APP, 0x40)
    setup = os.path.join(tempfile.gettempdir(), 'MicrosoftEdgeWebview2Setup.exe')
    urllib.request.urlretrieve('https://go.microsoft.com/fwlink/p/?LinkId=2124703', setup)   # installeur officiel Microsoft
    subprocess.run([setup, '/silent', '/install'], check=False)


# ---------------------------------------------------------------- panneau
class Panel:
    """Fenêtre web cachée en permanence, affichée au clic sur l'icône.
    Méthodes publiques = API appelée par ui/panel.html."""

    def __init__(self):
        self._hwnd = None
        self._height = 330
        self._visible = self._pinned = False
        self._closed_at = 0
        self._devs = None
        self._ready = False
        self._opened_once = False
        self._welcome = WELCOME

    # --- appelé par le JS
    def ready(self):
        self._ready = True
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
        self._welcome = False
        self.hide()
        window.evaluate_js('setWelcome(false)')
        icon.notify("Onyx est en bas à droite. S'il n'apparaît pas, clique sur ^ et fais-le glisser dans la barre.", 'Onyx')

    def set_color(self, k, color):
        settings['colors'][k] = color
        save_settings()

    def fit(self, _w, h):
        self._height = int(h)
        if self._visible:
            self._place()

    def close(self):
        if not self._welcome:
            self.hide()

    def blur(self):
        if not self._pinned:
            return
        time.sleep(.15)   # la vue web envoie de fausses pertes de focus à l'ouverture : on vérifie le vrai premier plan
        fg = u32.GetForegroundWindow()
        if fg and (fg == self._hwnd or u32.GetAncestor(fg, 2) == self._hwnd):   # GA_ROOT
            return
        self._closed_at = time.time()
        self.hide()

    # --- côté Python
    def on_loaded(self):
        self._hwnd = window.native.Handle.ToInt64()                       # pas FindWindow : une autre instance peut avoir le même titre
        ex = u32.GetWindowLongPtrW(self._hwnd, -20)                       # GWL_EXSTYLE
        u32.SetWindowLongPtrW(self._hwnd, -20, (ex | 0x80) & ~0x40000)    # TOOLWINDOW, pas APPWINDOW : hors barre des tâches
        corner = ctypes.c_int(2)                                          # DWMWCP_ROUND : coins arrondis Windows 11
        ctypes.windll.dwmapi.DwmSetWindowAttribute(self._hwnd, 33, ctypes.byref(corner), 4)

    def push(self, devs):
        self._devs = devs
        if self._ready:
            window.evaluate_js(f'setDevices({json.dumps(devs)})')

    def _place(self):
        wa = wintypes.RECT()
        u32.SystemParametersInfoW(0x30, 0, ctypes.byref(wa), 0)          # SPI_GETWORKAREA : écran sans la barre des tâches
        scale = u32.GetDpiForWindow(self._hwnd) / 96
        w, h, m = round(WIDTH * scale), self._height, round(12 * scale)
        x, y = ((wa.left + wa.right - w) // 2, (wa.top + wa.bottom - h) // 2) if self._welcome else (wa.right - w - m, wa.bottom - h - m)
        # HWND_TOPMOST, SWP_NOACTIVATE | SWP_SHOWWINDOW
        u32.SetWindowPos(self._hwnd, wintypes.HWND(-1), x, y, w, h, 0x10 | 0x40)

    def show(self):
        if not self._hwnd:
            return
        first = not self._visible
        self._visible = True
        window.show()                                                     # via pywebview, sinon la vue web reste vide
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
        if time.time() - self._closed_at < .4:      # ce clic vient de fermer le panneau via la perte de focus
            return
        if self._welcome:
            self.show()
        elif self._pinned:
            self.hide()
        else:
            self._pinned = True
            self.show()


class TrayIcon(pystray.Icon):
    def _on_notify(self, wparam, lparam):
        if lparam == 0x0202:        # WM_LBUTTONUP : clic
            panel.on_click()
        else:
            super()._on_notify(wparam, lparam)


# ---------------------------------------------------------------- boucle
refresh = threading.Event()


def alerts(devs, flags, first=False):
    """Messages à notifier. flags retient ce qui a déjà été signalé par appareil (une fois par charge/décharge)."""
    out = []
    for d in devs:
        f = flags.setdefault(d['k'], set())
        if not d['on']:
            continue
        if d['chg']:
            f -= {10, 20}
            if d['pct'] >= 100 and 'full' not in f:
                f.add('full')
                out.append(f"{d['name']} : charge terminée (100 %).")
        else:
            f.discard('full')
            if d['pct'] <= 10 and 10 not in f:
                f |= {10, 20}
                out.append(f"{d['name']} : plus que {d['pct']} %, pense à le recharger.")
            elif d['pct'] <= 20 and 20 not in f:
                f.add(20)
                out.append(f"{d['name']} : batterie faible ({d['pct']} %).")
    return [] if first else out   # au lancement : on note l'état sans notifier


def poll_loop():
    threading.Thread(target=icon.run, daemon=True).start()
    flags, first = {}, True
    while True:
        devs = devices()
        icon.icon = make_icon(devs)
        panel.push(devs)
        msgs = alerts(devs, flags, first)
        first = False
        if msgs:
            icon.notify('\n'.join(msgs), 'Onyx')
        refresh.wait(POLL_OPEN_S if panel._visible else POLL_S)
        refresh.clear()


def quit_app():
    icon.stop()
    window.destroy()


def main():
    global panel, icon, window, settings
    if not IS_DEMO:
        ctypes.windll.kernel32.CreateMutexW(None, False, 'Local\\OnyxBattery')
        if ctypes.windll.kernel32.GetLastError() == 183:   # ERROR_ALREADY_EXISTS : Onyx tourne déjà
            u32.MessageBoxW(None, "Onyx est déjà lancé : clique sur son icône en bas à droite (ou dans ^).", APP, 0x40)
            return
    settings = load_settings()
    panel = Panel()
    ensure_webview2()
    if not IS_DEMO:
        first_run_setup()
    menu = pystray.Menu(
        pystray.MenuItem('Lancer au démarrage de Windows', lambda: set_autostart(not autostart_on()), checked=autostart_on),
        pystray.MenuItem('Quitter', quit_app))
    icon = TrayIcon('onyx', make_icon([]), 'Onyx', menu)
    window = webview.create_window('Onyx', os.path.join(HERE, 'ui', 'panel.html'), js_api=panel, width=WIDTH, height=330,
                                   frameless=True, hidden=True, on_top=True, resizable=False,
                                   background_color='#1F1F22')
    window.events.loaded += panel.on_loaded
    webview.start(poll_loop, http_server=True)


def self_test():
    D.self_test()
    devs = [dict(on=True, pct=15), dict(on=False, pct=0)]
    img = make_icon(devs)
    assert img.size == (64, 64) and img.getpixel((54, 10))[:3] == LOW   # point rouge sous 20 %
    assert make_icon([]).getpixel((54, 10))[3] == 0                     # rien de connecté : pas de point
    assert make_icon([dict(on=True, pct=50, chg=True)]).getpixel((26, 30))[:3] == (255, 255, 255)   # éclair en charge
    assert make_icon([dict(on=True, pct=50, chg=False)]).getpixel((34, 12))[3] == 0                 # pas d'éclair sinon
    assert launch_cmd().endswith('--startup')
    pad = lambda pct, chg=False, on=True: [dict(k='pad', name='Manette', on=on, pct=pct, chg=chg)]
    fl = {}
    assert alerts(pad(15), fl, first=True) == []                 # état initial : pas de notif
    assert alerts(pad(15), fl) == []                             # déjà noté
    assert alerts(pad(9), fl) == ['Manette : plus que 9 %, pense à le recharger.']
    assert alerts(pad(8), fl) == []                              # une seule fois
    assert alerts(pad(40, chg=True), fl) == []                   # recharge : on réarme
    assert alerts(pad(100, chg=True), fl) == ['Manette : charge terminée (100 %).']
    assert alerts(pad(100, chg=True), fl) == []
    assert alerts(pad(19), fl) == ['Manette : batterie faible (19 %).']
    assert alerts(pad(0, on=False), fl) == []                    # déconnecté : rien
    print('ok')


IS_DEMO = '--demo' in sys.argv
OPEN_ON_START = '--startup' not in sys.argv
WELCOME = '--welcome' in sys.argv or (OPEN_ON_START and not IS_DEMO and not installed())

if __name__ == '__main__':
    self_test() if '--test' in sys.argv else main()
