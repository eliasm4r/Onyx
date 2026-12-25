"""Lecture des batteries. Chaque source renvoie des dicts :
{k: id stable, type: ps5|ps4|xbox|switch|headset|mouse|keyboard|earbuds|other, name, link, pct, chg, on, hours, ...}
pct peut valoir None (appareil trouvé mais batterie illisible). Un nom ou une liaison qui commence par @ est une clé de traduction.
Une source qui plante ne casse jamais les autres (voir scan())."""
import ctypes, json, os, re, subprocess, sys, threading, time, traceback, types, uuid, winreg, zlib
from ctypes import wintypes
import hid

# hidapi n'est pas sûr entre fils : hid_enumerate et hid_open_path vident une variable d'erreur globale,
# deux sources lues en même temps la libéraient deux fois -> tas corrompu (plantage 0xc0000374). Un seul à la fois.
HID_LOCK = threading.Lock()
_enumerate = hid.enumerate


def _locked_enumerate(*a):
    with HID_LOCK:
        return _enumerate(*a)


class _Device(hid.device):
    def open_path(self, path):
        with HID_LOCK:
            return super().open_path(path)

    def open(self, *a, **kw):
        with HID_LOCK:
            return super().open(*a, **kw)


hid.enumerate, hid.device = _locked_enumerate, _Device   # vendors.py passe aussi par là
import vendors

LOG = []   # dernières erreurs, pour le rapport de diagnostic


def note(msg):
    """Une fois, pas à chaque tour : sinon la même erreur répétée chasse toutes les autres du rapport."""
    if msg not in LOG:
        LOG.append(msg)


HERE = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
NO_WINDOW = 0x08000000


def dev(k, type, name, link, pct, chg, hours=None, on=True, **extra):
    pct = None if pct is None else max(0, min(100, int(pct)))
    return dict(k=k, type=type, name=name, link=link, pct=pct, chg=bool(chg), on=on, hours=hours, **extra)


def _clean_mac(s):
    s = re.sub(r'[^0-9a-fA-F]', '', s or '').lower()
    return s if len(s) == 12 and s != '0' * 12 else None


# ---------------------------------------------------------------- PlayStation (HID Sony)
SONY = 0x054C
PS5_PIDS = {0x0CE6: '@dualsense', 0x0DF2: '@dualsense_edge'}
PS4_PIDS = {0x05C4: '@ds4', 0x09CC: '@ds4', 0x0BA0: '@ds4'}
PADS = {}      # clé -> (chemin HID, ps5, bluetooth) : pour leur envoyer lumière / vibrations
PAD_PID = {}   # clé -> product id (la DualSense Edge n'a pas la même calibration)
_macs = {}     # chemin HID -> adresse MAC (lue une fois)


def parse_dualsense(r):
    """Rapport d'entrée -> (pct, en_charge, liaison) ou None. USB: id 0x01 octet 53, BT: id 0x31 octet 54."""
    if r and r[0] == 0x01 and len(r) >= 54:
        b, link = r[53], 'USB'
    elif r and r[0] == 0x31 and len(r) >= 55:
        b, link = r[54], 'Bluetooth'
    else:
        return None
    level, state = b & 0x0F, b >> 4                  # state: 0 décharge, 1 charge, 2 pleine
    return (100 if state == 2 else min(level * 10 + 5, 100)), state in (1, 2), link


def parse_ds4(r):
    """DualShock 4. USB/adaptateur: id 0x01 octet 30 ; BT: id 0x11 octet 32. Bit 4 = câble, bits 0-3 = niveau (0-10, 11 = plein)."""
    if r and r[0] == 0x01 and len(r) >= 31:
        b, link = r[30], 'USB'
    elif r and r[0] == 0x11 and len(r) >= 33:
        b, link = r[32], 'Bluetooth'
    else:
        return None
    cable, level = bool(b & 0x10), b & 0x0F
    pct = 100 if level >= 11 else min(level * 10 + (0 if cable else 5), 100)
    return pct, cable, link


def pad_input(r, ps5):
    """(sticks + gâchettes, boutons) d'un rapport d'entrée complet, pour savoir si quelqu'un touche la manette.
    DualSense : sticks/gâchettes 1-6, compteur en 7, boutons 8-10. DS4 : sticks 1-4, boutons 5-7 (compteur dans 7), gâchettes 8-9.
    En Bluetooth tout est décalé : +1 (DualSense 0x31), +2 (DS4 0x11)."""
    o = {0x31: 1, 0x11: 2}.get(r[0], 0)
    if ps5:
        return bytes(r[1 + o:7 + o]), bytes(r[8 + o:11 + o])
    return bytes(r[1 + o:5 + o]) + bytes(r[8 + o:10 + o]), bytes(r[5 + o:7 + o]) + bytes([r[7 + o] & 0x03])


IDLE = {}   # clé -> (commandes de référence, dernier moment touchée, dernière lecture)


def touched(k, inp, now):
    """Dernier moment où la manette a été touchée. Au repos les sticks tremblent de quelques unités : il faut un écart de plus de 20.
    shortcut: une lecture toutes les 5 s, un appui bref entre deux lectures passe inaperçu ; en jeu les sticks bougent, ça suffit."""
    ref, t, seen = IDLE.get(k, (None, now, now))
    if ref is None or now - seen > 30 or ref[1] != inp[1] or max(abs(a - b) for a, b in zip(ref[0], inp[0])) > 20:
        ref, t = inp, now                            # touchée, ou revenue après une absence : le compte repart
    IDLE[k] = ref, t, now
    return t


def _pad_mac(h, d, ps5):
    """MAC de la manette : même clé en USB et en Bluetooth, et deux manettes identiques ne se mélangent plus."""
    if d['path'] in _macs:
        return _macs[d['path']]
    mac = _clean_mac(d['serial_number'])
    if not mac:
        try:   # USB : rapport feature « appairage » (DualSense 0x09, DS4 0x12), MAC en octets 1-6, petit-boutiste
            r = h.get_feature_report(0x09 if ps5 else 0x12, 20 if ps5 else 16)
            mac = _clean_mac(bytes(reversed(bytes(r[1:7]))).hex()) if r and len(r) >= 7 else None
        except (OSError, ValueError):
            mac = None
    _macs[d['path']] = mac
    return mac


def read_playstation():
    out = []
    for d in hid.enumerate(SONY):
        pid = d['product_id']
        if d['usage_page'] != 1 or (pid not in PS5_PIDS and pid not in PS4_PIDS):
            continue
        ps5 = pid in PS5_PIDS
        h = hid.device()
        try:
            h.open_path(d['path'])
            r = h.read(78, 500)
            if r and r[0] == 0x01 and len(r) < 30:
                # Bluetooth en mode simple : lire un rapport feature bascule la manette en rapport complet
                h.get_feature_report(0x05 if ps5 else 0x02, 41 if ps5 else 37)
                r = h.read(78, 500)
            p = parse_dualsense(r) if ps5 else parse_ds4(r)
            mac = _pad_mac(h, d, ps5) if p else None
            inp = pad_input(r, ps5) if p else None
        except OSError:
            p = None
        finally:
            h.close()
        if p:
            t = 'ps5' if ps5 else 'ps4'
            n = sum(x['type'] == t for x in out)
            k = f'{t}:{mac}' if mac else f'{t}:{n}'
            PADS[k], PAD_PID[k] = (d['path'], ps5, p[2] == 'Bluetooth'), pid
            out.append(dev(k, t, (PS5_PIDS if ps5 else PS4_PIDS)[pid], p[2], p[0], p[1], hours=7 if ps5 else 6,
                           legacy=f'{t}:{n}', mac=mac, calib=calib_ok(k), touched=touched(k, inp, time.time())))
    return out


PLAYER_LEDS = [0, 0b00100, 0b01010, 0b10101, 0b11011]   # éteintes, joueur 1 à 4 (motif officiel)


def dualsense_report(bt, light=None, player=None, mic=None, rumble=None, seq=0):
    """Rapport de sortie DualSense (disposition du pilote Linux hid-playstation). light = (r, g, b)."""
    c = bytearray(47)                                  # partie commune USB / Bluetooth
    if rumble is not None:
        c[0] |= 0x03                                   # vibration compatible + sélection des moteurs
        c[2] = c[3] = rumble
    if mic is not None:
        c[1] |= 0x01
        c[8] = 1 if mic else 0
    if light is not None:
        c[1] |= 0x04
        c[38] |= 0x02                                  # coupe l'animation bleue de démarrage
        c[41] = 0x02
        c[44:47] = bytes(light)
    if player is not None:
        c[1] |= 0x10
        c[43] = PLAYER_LEDS[player] | 0x20             # 0x20 : allumage immédiat
    if not bt:
        return bytes([0x02]) + bytes(c) + bytes(15)    # 63 octets
    r = bytearray([0x31, (seq & 0x0F) << 4, 0x10]) + c + bytes(24) + bytes(4)
    r[74:78] = zlib.crc32(b'\xa2' + bytes(r[:74])).to_bytes(4, 'little')
    return bytes(r)                                    # 78 octets


def ds4_report(bt, light=None, rumble=None):
    c = bytearray(10)
    if rumble is not None:
        c[0] |= 0x01
        c[3] = c[4] = rumble
    if light is not None:
        c[0] |= 0x02
        c[5:8] = bytes(light)
    if not bt:
        return bytes([0x05]) + bytes(c) + bytes(21)    # 32 octets
    r = bytearray([0x11, 0xC0, 0x00]) + c + bytes(61) + bytes(4)
    r[74:78] = zlib.crc32(b'\xa2' + bytes(r[:74])).to_bytes(4, 'little')
    return bytes(r)


_seq = [0]


def pad_send(k, **kw):
    """Envoie lumière / LED joueur / LED micro / vibrations à une manette PlayStation. False si elle n'est pas joignable."""
    if k not in PADS:
        return False
    path, ps5, bt = PADS[k]
    if not ps5:
        kw.pop('player', None), kw.pop('mic', None)
    _seq[0] = (_seq[0] + 1) & 0x0F
    rep = dualsense_report(bt, seq=_seq[0], **kw) if ps5 else ds4_report(bt, **kw)
    h = hid.device()
    try:
        h.open_path(path)
        return h.write(rep) > 0
    except OSError:
        LOG.append(traceback.format_exc())
        return False
    finally:
        h.close()


# ---------------------------------------------------------------- calibration des joysticks
# Faite par la manette elle-même, avec les commandes de l'outil dualshock-tools (the_al, licence MIT) :
# centre = joysticks lâchés, amplitude = joysticks tournés contre leur bord. La manette l'applique tout de suite mais
# l'oublie à l'extinction, sauf si on l'enregistre (déverrouillage puis verrouillage de sa mémoire). Câble USB seulement :
# en Bluetooth ces rapports ont un autre format.
CAL_STEP, CAL_WHAT = {'begin': 1, 'end': 2, 'sample': 3}, {'center': 1, 'range': 2}
CAL_LOCK = threading.Lock()


class CalError(Exception):
    pass


def calib_ok(k):
    return k in PADS and not PADS[k][2] and PAD_PID.get(k) != 0x0DF2   # USB, pas la DualSense Edge


def cal_expect(ps5, step, what):
    """Rapport de réponse -> 4 premiers octets attendus pour une étape (sinon la manette n'a pas accepté)."""
    a, b = CAL_STEP[step], CAL_WHAT[what]
    if ps5:
        return {0x83: bytes([0x83, 1, b, 2 if a == 2 else 1])}
    return {0x91: bytes([0x91, 1, b, 2 if a == 2 else 1]), 0x92: bytes([0x92, 1, b, 1 if a == 2 else 0xFF])}


def cal_step(h, ps5, step, what):
    h.send_feature_report(bytes([0x82 if ps5 else 0x90, CAL_STEP[step], 1, CAL_WHAT[what]]))   # hidapi complète à la taille du rapport
    time.sleep(.05 if ps5 else .2)
    for rid, want in cal_expect(ps5, step, what).items():
        got = bytes(h.get_feature_report(rid, 64)[:4])
        if got != want:
            raise CalError(f'{step} {what}: {rid:02x} -> {got.hex()}')


def nv_status(h, ps5):
    """'temporary' (verrouillée : la calibration ne survit pas à l'extinction), 'permanent', 'pending_reboot' ou 'unknown'."""
    if ps5:
        h.send_feature_report(bytes([0x80, 3, 3]))
        r = bytes(h.get_feature_report(0x81, 64))
        return {0x03030201: 'temporary', 0x03030200: 'permanent', 0x15010100: 'pending_reboot'}.get(int.from_bytes(r[1:5], 'big'), 'unknown')
    h.send_feature_report(bytes([0x08, 0xFF, 0, 12]))
    r = bytes(h.get_feature_report(0x11, 64))
    return {1: 'temporary', 0: 'permanent'}.get(r[1] if len(r) > 1 else None, 'unknown')


def nv_save(h, ps5):
    """Écrit la calibration courante dans la mémoire de la manette : déverrouiller puis reverrouiller."""
    if ps5:
        h.send_feature_report(bytes([0x80, 3, 2, 101, 50, 64, 12])); h.get_feature_report(0x81, 64)
        h.send_feature_report(bytes([0x80, 3, 1])); h.get_feature_report(0x81, 64)
    else:
        h.send_feature_report(bytes([0xA0, 10, 2, 0x3E, 0x71, 0x7F, 0x89])); time.sleep(.1)
        h.send_feature_report(bytes([0xA0, 10, 1, 0])); time.sleep(.1)
    if nv_status(h, ps5) != 'temporary':             # la manette doit être revenue verrouillée
        raise CalError('save: controller did not lock again')


def pad_calibrate(k, action):
    """action : center | range_begin | range_end | save | status. -> (ok, état mémoire ou erreur)."""
    if not calib_ok(k):
        return False, 'usb'
    path, ps5, _ = PADS[k]
    with CAL_LOCK:
        h = hid.device()
        try:
            h.open_path(path)
            if action == 'center':                   # comme dualshock-tools : début, 4 mesures, fin
                cal_step(h, ps5, 'begin', 'center')
                for _ in range(4):
                    time.sleep(.2)
                    cal_step(h, ps5, 'sample', 'center')
                time.sleep(.5)
                cal_step(h, ps5, 'end', 'center')
            elif action == 'range_begin':
                cal_step(h, ps5, 'begin', 'range')
            elif action == 'range_end':
                cal_step(h, ps5, 'end', 'range')
            elif action == 'save':
                nv_save(h, ps5)
            elif action != 'status':
                return False, 'action'
            return True, nv_status(h, ps5)
        except (OSError, ValueError, CalError) as e:
            LOG.append(f'calibration {k} {action}: {e!r}')
            return False, str(e)
        finally:
            h.close()


def pad_vibrate(k):
    ok = pad_send(k, rumble=200)
    time.sleep(.45)
    pad_send(k, rumble=0)
    return ok


def bt_disconnect(mac):
    """Éteint une manette Bluetooth (la déconnecte de la radio du PC, elle s'éteint d'elle-même)."""
    if not mac:
        return False
    class FIND(ctypes.Structure):
        _fields_ = [('dwSize', wintypes.DWORD)]
    bt = ctypes.WinDLL('bthprops.cpl')
    bt.BluetoothFindFirstRadio.restype = ctypes.c_void_p
    bt.BluetoothFindFirstRadio.argtypes = [ctypes.POINTER(FIND), ctypes.POINTER(wintypes.HANDLE)]
    bt.BluetoothFindRadioClose.argtypes = [ctypes.c_void_p]
    k32 = ctypes.windll.kernel32
    k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                    wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    radio, ok = wintypes.HANDLE(), False
    find = bt.BluetoothFindFirstRadio(ctypes.byref(FIND(4)), ctypes.byref(radio))
    if not find:
        return False
    try:
        addr, ret = ctypes.c_ulonglong(int(mac, 16)), wintypes.DWORD()
        ok = bool(k32.DeviceIoControl(radio, 0x41000C, ctypes.byref(addr), 8, None, 0, ctypes.byref(ret), None))   # IOCTL_BTH_DISCONNECT_DEVICE
    finally:
        k32.CloseHandle(radio)
        bt.BluetoothFindRadioClose(find)
    return ok


# ---------------------------------------------------------------- Nintendo Switch (Pro, Joy-Con, 8BitDo en mode Switch)
NINTENDO = 0x057E
NS_PIDS = {0x2009: '@switch_pro', 0x2006: '@joycon_l', 0x2007: '@joycon_r'}
NS_LEVELS = {8: 100, 6: 70, 4: 40, 2: 15, 0: 0}


def parse_switch(r):
    """Rapport 0x21 / 0x30 / 0x31 : quartet haut de l'octet 2 = niveau (0, 2, 4, 6, 8) + bit 0 en charge."""
    if not r or r[0] not in (0x21, 0x30, 0x31) or len(r) < 3:
        return None
    b = r[2] >> 4
    return NS_LEVELS.get(b & 0x0E, 0), bool(b & 1)


def _ns_subcmd(h, n, cmd, *args):
    h.write(bytes([0x01, n & 0x0F, 0x00, 0x01, 0x40, 0x40, 0x00, 0x01, 0x40, 0x40, cmd, *args]).ljust(49, b'\0'))


def read_switch():
    out = []
    for d in hid.enumerate(NINTENDO):
        if d['product_id'] not in NS_PIDS:
            continue
        h, p = hid.device(), None
        try:
            h.open_path(d['path'])
            usb = d['interface_number'] >= 0
            if usb:                                      # USB : poignée de main pour recevoir les rapports
                h.write(bytes([0x80, 0x02]).ljust(64, b'\0'))
                h.write(bytes([0x80, 0x04]).ljust(64, b'\0'))
            end = time.time() + .35
            while p is None and time.time() < end:
                p = parse_switch(h.read(64, 100))
            if p is None:                                # mode simple (0x3F) : demande le mode complet 0x30
                _ns_subcmd(h, 1, 0x03, 0x30)
                end = time.time() + .5
                while p is None and time.time() < end:
                    p = parse_switch(h.read(64, 100))
        except OSError:
            p = None
        finally:
            h.close()
        if p:
            mac = _clean_mac(d['serial_number'])
            k = f'switch:{mac or d["product_id"]}'
            out.append(dev(k, 'switch', NS_PIDS[d['product_id']], 'USB' if usb else 'Bluetooth', p[0], p[1], hours=30))
    return out


# ---------------------------------------------------------------- HyperX Cloud III S (dongle 2,4 GHz)
HX_VID, HX_PIDS = 0x03F0, (0x06BE, 0x02CC)


def _hx_query(h, op):
    h.write(bytes([0x0C, 2, 3, 1, 0, op]) + bytes(58))
    end = time.time() + 1
    while time.time() < end:
        r = h.read(64, 300)
        if r and r[0] == 0x0C and r[5] == op:        # ignore les notifications 0x0D
            return r[6]
    return None


def read_hyperx():
    for d in hid.enumerate(HX_VID):
        if d['product_id'] in HX_PIDS and d['usage_page'] == 0x01C0:
            h = hid.device()
            try:
                h.open_path(d['path'])
                on = _hx_query(h, 0x02) == 0x02       # casque allumé et relié au dongle
                pct = _hx_query(h, 0x06) if on else None
                chg = _hx_query(h, 0x48) in (1, 2) if on else False   # 1 en charge, 2 pleine
            except OSError:
                return []
            finally:
                h.close()
            if pct is not None and pct > 100:
                pct = None
            return [dev('hyperx', 'headset', 'HyperX Cloud III S', '@24ghz', pct or 0, chg, hours=120, on=pct is not None,
                        usb=(HX_VID, d['product_id']))]
    return []


# ---------------------------------------------------------------- casques via HeadsetControl (SteelSeries, Logitech G, Corsair…)
HC = os.path.join(HERE, 'bin', 'headsetcontrol.exe')


def hc_run(*args, timeout=6):
    return subprocess.run([HC, *args], capture_output=True, timeout=timeout, creationflags=NO_WINDOW)


def parse_hc(data):
    out = []
    for d in data.get('devices', []):
        try:
            vid, pid = int(d['id_vendor'], 16), int(d['id_product'], 16)
        except (KeyError, ValueError):
            continue
        if vid == HX_VID and pid in HX_PIDS:            # déjà lu par read_hyperx
            continue
        b = d.get('battery') or {}
        st, level = b.get('status', ''), b.get('level', -1)
        on = st in ('BATTERY_AVAILABLE', 'BATTERY_CHARGING')
        tte = b.get('time_to_empty_min')
        out.append(dev(f'hc:{vid:04x}:{pid:04x}', 'headset', d.get('device') or d.get('product') or 'Headset', '@wireless',
                       level if on and level is not None and level >= 0 else None, st == 'BATTERY_CHARGING',
                       hours=tte / 60 if tte and tte > 0 else None, on=on, usb=(vid, pid), hc=f'{vid:04x}:{pid:04x}',
                       caps=d.get('capabilities_str', []), presets=list((d.get('equalizer_presets') or {}).keys())))
    return out


def read_headsetcontrol():
    if not os.path.exists(HC):
        return []
    p = hc_run('-b', '-o', 'json')
    return parse_hc(json.loads(p.stdout.decode('utf-8', 'replace') or '{}'))


HC_FLAGS = {'sidetone': '-s', 'lights': '-l', 'inactive': '-i', 'eq': '-p'}


def hc_set(hcid, what, value):
    """Réglage d'un casque HeadsetControl ; True si le casque l'a accepté."""
    if what not in HC_FLAGS or not os.path.exists(HC):
        return False
    try:
        return hc_run('-d', hcid, HC_FLAGS[what], str(int(value))).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        LOG.append(traceback.format_exc())
        return False


# ---------------------------------------------------------------- casques sans fil inconnus : affichés avec leur nom
HEADSET_WORDS = re.compile(r'headset|headphone|casque|arctis|cloud|kraken|barracuda|nari|virtuoso|void|astro|blackshark|'
                           r'hs\d{2}|g\d{3}|inzone|stealth|nova', re.I)
WIRELESS_WORDS = re.compile(r'wireless|sans fil|2\.4|dongle|receiver|lightspeed|hyperspeed|slipstream', re.I)


# casques qui n'existent qu'en sans fil, même si leur nom ne le dit pas
WIRELESS_MODELS = re.compile(r'nari|barracuda|virtuoso|maxwell|inzone\s*h|g435|g733|g935|cloud\s*(flight|mix)', re.I)
MEDIA_CLASS = '{4d36e96c-e325-11ce-bfc1-08002be10318}'   # classe Windows « Son, vidéo et contrôleurs de jeu »
_audio = [0, {}]


def audio_names(every=60):
    """(vid, pid) -> nom que Windows donne à la partie audio de l'appareil USB. Pour un casque c'est le vrai modèle,
    même quand sa partie HID s'appelle « Razer Hid Interface ». Registre relu au plus toutes les `every` s."""
    if time.time() - _audio[0] < every:
        return _audio[1]
    out = {}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Enum\USB') as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                hw = winreg.EnumKey(root, i)
                m = re.match(r'VID_([0-9A-F]{4})&PID_([0-9A-F]{4})', hw, re.I)
                if not m:
                    continue
                with winreg.OpenKey(root, hw) as k:
                    for j in range(winreg.QueryInfoKey(k)[0]):
                        with winreg.OpenKey(k, winreg.EnumKey(k, j)) as inst:
                            try:
                                if winreg.QueryValueEx(inst, 'ClassGUID')[0].lower() != MEDIA_CLASS:
                                    continue
                                name = winreg.QueryValueEx(inst, 'FriendlyName')[0].split(';')[-1].strip()
                            except OSError:
                                continue
                            if name and not re.fullmatch(r'usb\d? (digital )?audio( device)?', name, re.I):   # nom générique : inutile
                                out[int(m[1], 16), int(m[2], 16)] = name
    except OSError:
        LOG.append(traceback.format_exc())
    _audio[:] = [time.time(), out]
    return out


def unknown_headsets(hid_list, known, brands=(), audio=None):
    """Casques sans fil reconnus par leur nom (USB ou audio Windows) mais dont aucune source ne lit la batterie :
    affichés « batterie non lisible » plutôt que pas du tout. brands : marques dont un casque est déjà lu ;
    un autre de la même marque est le même casque vu par son câble."""
    out, seen, audio = [], set(known), audio or {}
    for d in hid_list:
        vp, name = (d['vendor_id'], d['product_id']), (d['product_string'] or '').strip()
        both = f'{name} {audio.get(vp, "")}'
        if vp in seen or vp[0] in brands or not (HEADSET_WORDS.search(both) and (WIRELESS_WORDS.search(both) or WIRELESS_MODELS.search(both))):
            continue
        seen.add(vp)
        if audio.get(vp) and not HEADSET_WORDS.search(name):   # nom HID générique : celui de Windows
            name = audio[vp]
        out.append(dev(f'usb:{vp[0]:04x}:{vp[1]:04x}', 'headset', RECEIVER_SUFFIX.sub('', name) or name, '@wireless', None, False, usb=vp))
    return out



# ---------------------------------------------------------------- Corsair sans fil (protocole « Bragi » : HS80, Virtuoso, HS55…)
# Même protocole que le Virtuoso XT de HeadsetControl, ouvert à tous les récepteurs Corsair : interface 3, page 0xFF42.
CORSAIR = 0x1B1C
RECEIVER_SUFFIX = re.compile(r'\s*(gaming\s+)?(receiver|dongle)$', re.I)


def parse_bragi(r, target, numbered=True):
    """Valeur (uint32) d'une réponse GET ; None si ce n'est pas la réponse attendue ou si l'appareil refuse.
    numbered=False : claviers et souris (K65 PLUS…), même réponse sans le numéro de rapport en tête."""
    if not numbered and r:
        r = [0x01] + list(r)
    if not r or len(r) < 8 or r[0] != 0x01 or r[1] != (0x00 if target == 0x08 else 0x01) or r[2] != 0x02:
        return None
    return int.from_bytes(bytes(r[4:8]), 'little') if r[3] == 0x00 else False   # False : réponse, mais propriété refusée


_bragi_last = [None]   # dernière réponse brute, pour le rapport de diagnostic quand rien n'est lisible


def _bragi_get(h, target, prop, timeout=300, numbered=True):
    for _ in range(32):                              # vide les rapports en attente (notifications)
        if not h.read(64, 1):                        # 1 ms : read(…, 0) attendrait indéfiniment
            break
    h.write(bytes([0x02, target, 0x02, prop]).ljust(64, b'\0') if numbered else bytes([0x00, target, 0x02, prop]).ljust(65, b'\0'))
    end = time.time() + 2 * timeout                  # en tout, pas par lecture : un casque éteint prenait 5 s par canal
    for _ in range(8):
        if time.time() > end:
            break
        r = h.read(64, timeout)
        if r:
            _bragi_last[0] = bytes(r[:12]).hex(' ')
        v = parse_bragi(r, target, numbered)
        if v is not None:
            return v
    return None


def corsair_battery(h, numbered_first=True):
    """(pct, en charge) ou None si l'appareil est éteint. Cible 0x09 = appareil derrière le récepteur, 0x08 = filaire.
    Les casques parlent avec un numéro de rapport (02), les claviers et souris sans (00) : la forme habituelle d'abord,
    l'autre seulement si l'appareil a répondu quelque chose d'illisible (un appareil muet ne coûte qu'un essai)."""
    for numbered in (numbered_first, not numbered_first):
        _bragi_last[0] = None
        for target in (0x09, 0x08):
            level = _bragi_get(h, target, 0x0F, numbered=numbered)   # batterie en dixièmes de %
            if level is not None and level is not False and level <= 1000:
                return level // 10, _bragi_get(h, target, 0x10, numbered=numbered) == 1   # état de charge : 1 = en charge
        if _bragi_last[0] is None:
            break
    return None


def parse_void(r):
    """Ancien protocole Corsair (Void, HS70, Virtuoso sans XT) : [0x64, 0, niveau | micro levé, 0xB1, état].
    État 0 = casque éteint, 1-2 = sur batterie, 4-5 = en charge. -> (pct, en charge) ou None."""
    if not r or len(r) < 5 or r[0] != 0x64 or r[4] == 0:
        return None
    pct = r[2] & 0x7F
    return (pct, r[4] in (4, 5)) if pct <= 100 else None


def corsair_void_battery(h):
    h.write(bytes([0xC9, 0x64]))                     # rapport 0xC9 : demande de batterie (comme HeadsetControl)
    for _ in range(4):
        b = parse_void(h.read(64, 300))
        if b:
            return b
    return None


def corsair_candidates(hid_list):
    """Par récepteur Corsair : les interfaces à essayer, Bragi (page 0xFF42, interface 3 d'abord) puis Void (page 0xFFC5).
    Le HS80 et d'autres n'exposent pas Bragi sur l'interface 3 : on les essaie toutes."""
    by_pid = {}
    for d in hid_list:
        name = (d['product_string'] or '').strip()
        if d['vendor_id'] != CORSAIR or not (HEADSET_WORDS.search(name) or WIRELESS_WORDS.search(name)):   # pas les ventilateurs / Commander
            continue
        if d['usage_page'] == 0xFF42:
            by_pid.setdefault(d['product_id'], (name, []))[1].append((0 if d['interface_number'] == 3 else 1, 'bragi', d['path']))
        elif d['usage_page'] == 0xFFC5:
            by_pid.setdefault(d['product_id'], (name, []))[1].append((2, 'void', d['path']))
    return {pid: (name, [(kind, path) for _, kind, path in sorted(c)]) for pid, (name, c) in by_pid.items()}


def read_corsair():
    out = []
    for pid, (name, tries) in corsair_candidates(hid.enumerate(CORSAIR)).items():
        b, answered = None, False
        kind_ = 'headset' if HEADSET_WORDS.search(name) else 'keyboard' if re.search(r'keyboard|k\d{2}', name, re.I) else 'mouse'
        for kind, path in tries:
            h = hid.device()
            try:
                h.open_path(path)
                b = corsair_battery(h, kind_ == 'headset') if kind == 'bragi' else corsair_void_battery(h)
                answered = True
            except OSError:
                note(f'corsair {pid:04x} {kind}: {sys.exc_info()[1]!r}')
            finally:
                h.close()
            if b:
                break
            note(f'corsair {pid:04x} {kind}: no battery, last reply {_bragi_last[0] if kind == "bragi" else "-"}')
            _bragi_last[0] = None
        if not answered:
            continue
        out.append(dev(f'corsair:{pid:04x}', kind_, RECEIVER_SUFFIX.sub('', name) or 'Corsair', '@wireless',
                       b[0] if b else None, b[1] if b else False, on=b is not None, usb=(CORSAIR, pid)))
    return corsair_merge(out)


def corsair_merge(devs):
    """Récepteur et câble du même appareil (« K65 PLUS Wireless » et « CORSAIR K65 PLUS WIRELESS Keyboard ») : une seule ligne,
    celle qui a la batterie. Clé tirée du nom, la même quel que soit le côté qui répond : sinon, un scan où le câble
    ne s'ouvre pas laisse le récepteur en ligne « déconnecté » à côté (Onyx garde les appareils déjà vus)."""
    out = {}
    for d in devs:
        key = re.sub(r'corsair|keyboard|mouse|receiver|dongle|gaming|\W', '', d['name'].lower())
        o = out.get(key)
        if o is None or o['pct'] is None and d['pct'] is not None:
            out[key] = dict(d, k=f'corsair:{key}', legacy=d['k'], chg=d['chg'] or bool(o and o['chg']))
        else:
            o['chg'] = o['chg'] or d['chg']
    return list(out.values())

# ---------------------------------------------------------------- tout appareil HID qui annonce sa batterie (usages standard)
# Generic Device Controls / Battery Strength (0x06:0x20), Battery System / AbsoluteStateOfCharge (0x85:0x65) : lus dans le
# descripteur de rapports de l'appareil, puis dans le rapport feature ou input qui les contient.
BATTERY_USAGES = {(0x06, 0x20), (0x85, 0x65)}


def battery_fields(desc):
    """Champs batterie d'un descripteur HID : [(type 'input'|'feature', report id, bit de début, taille en bits, min, max)]."""
    out, g, stack, usages, umin, offsets, i = [], dict(page=0, size=0, count=0, rid=0, lmin=0, lmax=0), [], [], None, {}, 0
    desc = bytes(desc)
    while i < len(desc):
        b = desc[i]
        if b == 0xFE:                                  # élément long : ignoré
            i += 3 + (desc[i + 1] if i + 1 < len(desc) else 0)
            continue
        n = (0, 1, 2, 4)[b & 3]
        data = desc[i + 1:i + 1 + n]
        v = int.from_bytes(data, 'little')
        sv = int.from_bytes(data, 'little', signed=True) if n else 0
        kind, tag = (b >> 2) & 3, b >> 4
        i += 1 + n
        if kind == 1:                                  # global
            if tag == 0: g['page'] = v
            elif tag == 1: g['lmin'] = sv
            elif tag == 2: g['lmax'] = sv if sv >= g['lmin'] else v
            elif tag == 7: g['size'] = v
            elif tag == 8: g['rid'] = v
            elif tag == 9: g['count'] = v
            elif tag == 10: stack.append(dict(g))
            elif tag == 11 and stack: g = stack.pop()
        elif kind == 2:                                # local
            full = lambda u: (u >> 16, u & 0xFFFF) if n == 4 else (g['page'], u)
            if tag == 0: usages.append(full(v))
            elif tag == 1: umin = full(v)
            elif tag == 2 and umin: usages += [(umin[0], u) for u in range(umin[1], (full(v)[1]) + 1)][:64]
        elif kind == 0:                                # main
            if tag in (8, 11):                         # Input, Feature
                t = 'input' if tag == 8 else 'feature'
                key = (t, g['rid'])
                start = offsets.get(key, 0)
                for k in range(g['count']):
                    u = usages[min(k, len(usages) - 1)] if usages else None
                    if u in BATTERY_USAGES and not v & 1:  # pas un champ constant (bourrage)
                        out.append((t, g['rid'], start + k * g['size'], g['size'], g['lmin'], g['lmax']))
                offsets[key] = start + g['size'] * g['count']
            if tag in (8, 9, 10, 11):
                usages, umin = [], None
    return out


def battery_value(report, field):
    """Pourcentage lu dans un rapport (octet 0 = report id) pour un champ de battery_fields ; None si illisible."""
    t, rid, bit, size, lmin, lmax = field
    payload = bytes(report[1:])                        # hidapi met toujours le report id (0 si non numéroté) en tête
    if not report or report[0] != rid or (bit + size + 7) // 8 > len(payload):
        return None
    v = (int.from_bytes(payload, 'little') >> bit) & ((1 << size) - 1)
    if lmax <= lmin or not lmin <= v <= lmax:
        return None
    return round(100 * (v - lmin) / (lmax - lmin))


_fields = {}   # chemin HID -> champs batterie (lu une fois par appareil branché)


_generic_at = [None]   # appareil que read_generic est en train de lire


def generic_ok(d, claimed=()):
    """La lecture standard ne doit pas ouvrir un appareil qu'un lecteur dédié interroge : certains dongles (Razer BlackShark)
    ne répondent jamais à une requête standard, et Windows fait alors attendre le lecteur dédié derrière elle."""
    if d['vendor_id'] in (SONY, NINTENDO, CORSAIR, STEELSERIES, LOGI, RAZER, 0x03F0, 0x0951, 0x045E):   # + HyperX, Microsoft
        return False
    if d['usage_page'] >= 0xFF00:                    # canal propriétaire : jamais de batterie standard
        return False
    return (d['vendor_id'], d['product_id']) not in claimed   # appareil lu par vendors.py (sur un autre de ses canaux)


def read_generic(known):
    """Batterie standard de tout appareil HID qu'aucune autre source ne lit."""
    out, done, devs = [], set(known), hid.enumerate()
    claimed = {(x['vendor_id'], x['product_id']) for x in devs if any(f[2](x) for f in vendors.FAMILIES)}
    for d in devs:
        vp = (d['vendor_id'], d['product_id'])
        if vp in done or _fields.get(d['path']) == [] or not generic_ok(d, claimed):   # déjà lu ailleurs, ou sans champ batterie
            continue
        _generic_at[0] = d['path']
        h = hid.device()
        try:
            h.open_path(d['path'])
            if d['path'] not in _fields:
                _fields[d['path']] = battery_fields(h.get_report_descriptor())
            for f in _fields[d['path']]:
                nbytes = (f[2] + f[3] + 7) // 8 + 1
                r = h.get_feature_report(f[1], nbytes) if f[0] == 'feature' else h.get_input_report(f[1], nbytes)
                pct = battery_value(r, f) if r else None
                if pct:                                # 0 : souvent « pas de batterie » (filaire)
                    name = (d['product_string'] or '').strip() or f'{vp[0]:04x}:{vp[1]:04x}'
                    kind = 'mouse' if (d['usage_page'], d['usage']) == (1, 2) else 'keyboard' if (d['usage_page'], d['usage']) == (1, 6) \
                        else 'headset' if HEADSET_WORDS.search(name) else 'other'
                    out.append(dev(f'hid:{vp[0]:04x}:{vp[1]:04x}', kind, RECEIVER_SUFFIX.sub('', name) or name, '@wireless', pct, False, usb=vp))
                    done.add(vp)
                    break
        except (OSError, ValueError):
            _fields.setdefault(d['path'], [])          # clavier / souris réservés par Windows : on ne réessaie pas
        finally:
            h.close()
    return out


# ---------------------------------------------------------------- souris SteelSeries sans fil (commandes de rivalcfg)
STEELSERIES = 0x1038
SS_RIVAL = {0x1830: 3, 0x1872: 3, 0x1726: 0, 0x172B: 0}      # Rival 3 Wireless (+ Gen 2), Rival 650 (sans fil, filaire) : pid -> interface
SS_AEROX_WIRED = {0x183A, 0x187A, 0x1854, 0x185E, 0x1862, 0x185A, 0x1876, 0x1842, 0x184A}   # Aerox 3/5/9, Prime (+ Mini) en câble
SS_AEROX_WIRELESS = {0x1838, 0x1878, 0x1852, 0x185C, 0x1860, 0x1858, 0x1874, 0x1840, 0x1848}  # les mêmes en 2,4 GHz


def parse_ss(data, aerox):
    """(pct, en charge) d'une réponse batterie SteelSeries ; None si hors bornes (souris éteinte, réponse parasite)."""
    if aerox:          # [commande, niveau] : niveau = (x - 1) * 5, bit 7 = en charge
        if len(data) < 2:
            return None
        pct, chg = ((data[1] & 0x7F) - 1) * 5, bool(data[1] & 0x80)
    else:              # [niveau %, ?, en charge]
        if len(data) < 3:
            return None
        pct, chg = data[0], bool(data[2])
    return (pct, chg) if 0 <= pct <= 100 else None


def read_steelseries():
    out, done = [], set()
    for d in hid.enumerate(STEELSERIES):
        pid = d['product_id']
        aerox = pid in SS_AEROX_WIRED or pid in SS_AEROX_WIRELESS
        if pid in done or not (aerox or pid in SS_RIVAL) or d['interface_number'] != (3 if aerox else SS_RIVAL[pid]):
            continue
        done.add(pid)
        cmd = [0xD2] if pid in SS_AEROX_WIRELESS else [0x92] if aerox else [0xAA, 0x01]
        h = hid.device()
        try:
            h.open_path(d['path'])
            h.write(bytes([0x00] + cmd))                 # rapport de sortie, report id 0
            b = parse_ss(h.read(64, 200), aerox)
        except OSError:
            LOG.append(traceback.format_exc())
            b = None
        finally:
            h.close()
        if b:
            name = re.sub(r'\s*\(.*?\)', '', (d['product_string'] or 'SteelSeries').strip())
            wired = pid in SS_AEROX_WIRED or pid == 0x172B
            out.append(dev(f'ss:{name.lower()}', 'mouse', name, 'USB' if wired else '@wireless', b[0], b[1], usb=(STEELSERIES, pid)))
    return out


# ---------------------------------------------------------------- Razer BlackShark V2 HyperSpeed (dongle MediaTek, protocole propre)
BLACKSHARK = {0x056E: 0x00, 0x0565: 0x80, 0x0566: 0x80}   # câble (préféré : le dongle se tait quand le câble est branché), dongles
_bs_seq = [0]
BS_TRACE = []   # derniers échanges, pour le rapport de diagnostic


def bs_frame(seq, cmd, domain):
    """Requête GET de 64 octets : report id 2, compteur 0x60|seq, longueur 4, domaine, commande, XOR (amorcé par 2) en octet 62."""
    p = bytearray(63)
    p[1], p[5], p[8], p[9] = seq, 0x04, domain, cmd
    x = 0x02
    for b in p[:61]:
        x ^= b
    p[61] = x
    return bytes([0x02]) + bytes(p)


def parse_bs(r, seq, cmd):
    """Valeur de la réponse (octet 12) si c'est bien l'accusé de cette requête, sinon None."""
    d = list(r or [])
    if d and d[0] == 0x02:
        d = d[1:]
    if len(d) >= 13 and d[1] == seq and d[9] == cmd and d[10] == 0x01 and d[11] >= 1:
        return d[12]
    return None


def _bs_query(h, cmd, domain):
    seq = 0x60 | (_bs_seq[0] & 0x1F)
    _bs_seq[0] += 1
    for _ in range(32):                              # vide les rapports en attente
        if not h.read(64, 1):                        # 1 ms : read(…, 0) attendrait indéfiniment
            break
    h.write(bs_frame(seq, cmd, domain))
    end, got = time.time() + .5, []
    while time.time() < end:
        r = h.read(64, 100)
        if r:
            got.append(bytes(r[:14]).hex())
        v = parse_bs(r, seq, cmd)
        if v is not None:
            BS_TRACE.append(f'{cmd:02x}/{domain:02x} -> {v}')
            return v
    BS_TRACE.append(f'{cmd:02x}/{domain:02x} -> no answer; got {got[:3] or "nothing"}')
    return None                                      # casque éteint : pas de réponse


def blackshark_battery(h, domain):
    pct = _bs_query(h, 0x21, domain)
    if pct is None or pct > 100:
        return None
    return pct, (_bs_query(h, 0x2A, domain) or 0) > 0


def read_blackshark():
    paths = {}
    for d in hid.enumerate(RAZER):
        if d['product_id'] in BLACKSHARK and d['usage_page'] in (0xFF14, 0xFF00):
            if d['product_id'] not in paths or d['usage_page'] == 0xFF14:   # page 0xFF14 d'abord, 0xFF00 en secours
                paths[d['product_id']] = d['path']
    seen_off = None
    for pid in sorted(paths, key=lambda x: BLACKSHARK[x]):   # câble d'abord
        h = hid.device()
        try:
            h.open_path(paths[pid])
            b = blackshark_battery(h, BLACKSHARK[pid])
        except OSError:
            LOG.append(traceback.format_exc())
            b = None
        finally:
            h.close()
        link = 'USB' if BLACKSHARK[pid] == 0x00 else '@24ghz'
        if b:
            return [dev('razer:blackshark', 'headset', 'Razer BlackShark V2 HyperSpeed', link, b[0], b[1], usb=(RAZER, pid))]
        seen_off = seen_off or pid
    if seen_off:                                     # dongle branché, casque éteint
        return [dev('razer:blackshark', 'headset', 'Razer BlackShark V2 HyperSpeed', '@24ghz', None, False, on=False, usb=(RAZER, seen_off))]
    return []


# ---------------------------------------------------------------- Razer Nari Ultimate, Barracuda X (ancien dongle) : rapport feature 0xFF de 64 octets
NARI = {0x051A: 'Razer Nari Ultimate', 0x0536: 'Razer Barracuda X'}
NARI_QUERY = bytes([0xFF, 0x0A, 0x00, 0xFD, 0x04, 0x12, 0xF1, 0x02, 0x05])
NARI_HEAD = [0x0F, 0x05, 0xFE, 0x12, 0x04, 0x1F, 0x08, 0x05]


def parse_nari(r):
    """(%, en charge) ; OFF si le dongle n'a rien de neuf (casque éteint) ; None si ce n'est pas la réponse.
    Réponse : ff + en-tête, [9] état (03 sur batterie, 05 en charge, 06 pleine), [12..13] mV, [14] %."""
    d = list(r or [])
    if len(d) < 15 or d[0] != 0xFF:
        return None
    if d[1:3] == [0x01, 0x00]:                        # cache vide : pas de réponse du casque
        return vendors.OFF
    if d[1:9] != NARI_HEAD:
        return None
    return (d[14], d[9] in (0x05, 0x06)) if 0 < d[14] <= 100 else vendors.OFF


def nari_battery(h):
    """SET (arme la requête) puis GET ~100 ms après : le GET renvoie le dernier état connu du dongle."""
    for n in (64, 65):                                # taille du rapport selon le pilote : avec ou sans octet en plus
        try:
            if h.send_feature_report(NARI_QUERY.ljust(n, b'\0')) < 0:
                continue
            for _ in range(5):
                time.sleep(.1)
                r = h.get_feature_report(0xFF, n)
                v = parse_nari(r)
                BS_TRACE.append(f'nari {n} -> {bytes(r[:16]).hex() if r else "nothing"}')
                if v is not None:
                    return v
        except OSError:
            BS_TRACE.append(f'nari {n} -> {sys.exc_info()[1]!r}')
    return None


def read_nari():
    out = []
    for d in hid.enumerate(RAZER):
        if d['product_id'] not in NARI or d['usage_page'] != 0xFF00:
            continue
        h = hid.device()
        try:
            h.open_path(d['path'])
            b = nari_battery(h)
        except OSError:
            LOG.append(traceback.format_exc())
            b = None
        finally:
            h.close()
        ok = isinstance(b, tuple)                    # pas de réponse reconnue : affiché « batterie non lisible », pas « déconnecté »
        out.append(dev(f'razer:{d["product_id"]:04x}', 'headset', NARI[d['product_id']], '@24ghz', b[0] if ok else None,
                       b[1] if ok else False, on=b != vendors.OFF, usb=(RAZER, d['product_id'])))
    return out

# ---------------------------------------------------------------- Xbox (XInput)
class XINPUT_BATTERY_INFORMATION(ctypes.Structure):
    _fields_ = [('BatteryType', ctypes.c_ubyte), ('BatteryLevel', ctypes.c_ubyte)]


try:
    _xinput = ctypes.WinDLL('xinput1_4')
except OSError:
    _xinput = None


try:   # Windows.Gaming.Input : vrai pourcentage (mWh restants / pleine charge) et état de charge
    from winrt.windows.gaming.input import Gamepad, RawGameController
    from winrt.windows.system.power import BatteryStatus
    Gamepad.add_gamepad_added(lambda *a: None)       # s'abonner fait remplir la liste par Windows en arrière-plan
    RawGameController.add_raw_game_controller_added(lambda *a: None)
except Exception:
    Gamepad = None


def parse_battery_report(remaining, full, status):
    """(pct, en charge) depuis un BatteryReport ; None si pas de batterie (manette filaire) ou valeurs absentes."""
    if status == 0 or remaining is None or not full:   # BatteryStatus.NOT_PRESENT
        return None
    return min(100, round(100 * remaining / full)), status == 3   # BatteryStatus.CHARGING


def pad_name(vid, display):
    """Nom affiché d'une manette Windows.Gaming.Input : traduit pour Microsoft, sinon le nom que donne Windows (8BitDo, GameSir…)."""
    return '@xbox' if vid == 0x045E or not (display or '').strip() else display.strip()


def read_xbox_precise():
    """[(pct, en charge, vid, pid, nom)] de toutes les manettes à batterie connues de Windows, sauf Sony / Nintendo."""
    out = []
    for raw in RawGameController.raw_game_controllers if Gamepad else ():
        if raw.hardware_vendor_id in (SONY, NINTENDO):   # déjà lues par leurs propres sources
            continue
        r = raw.try_get_battery_report()
        p = r and parse_battery_report(r.remaining_capacity_in_milliwatt_hours, r.full_charge_capacity_in_milliwatt_hours, int(r.status))
        if p:
            out.append((*p, raw.hardware_vendor_id, raw.hardware_product_id, pad_name(raw.hardware_vendor_id, raw.display_name)))
    return out


def read_xbox():
    """Windows.Gaming.Input si disponible ; sinon XInput, qui ne donne que 4 niveaux (vide/faible/moyen/plein)."""
    try:
        precise = read_xbox_precise()
    except Exception:
        LOG.append(traceback.format_exc())
        precise = []
    if precise:
        return [dev(f'xbox:{i}', 'xbox', name, '@wireless', pct, chg, hours=30, usb=(vid, pid))
                for i, (pct, chg, vid, pid, name) in enumerate(precise)]
    out = []
    for i in range(4) if _xinput else ():
        info = XINPUT_BATTERY_INFORMATION()
        if _xinput.XInputGetBatteryInformation(i, 0, ctypes.byref(info)) != 0:
            continue
        if info.BatteryType in (2, 3):                 # piles alcalines / batterie NiMH (filaire ou inconnu : pas de batterie lisible)
            out.append(dev(f'xbox:{i}', 'xbox', '@xbox', '@wireless', {0: 5, 1: 25, 2: 60, 3: 100}[info.BatteryLevel & 3], False, hours=30))
    return out


# ---------------------------------------------------------------- Bluetooth (batterie connue de Windows)
class GUID(ctypes.Structure):
    _fields_ = [('Data1', wintypes.DWORD), ('Data2', wintypes.WORD), ('Data3', wintypes.WORD), ('Data4', ctypes.c_ubyte * 8)]


class DEVPROPKEY(ctypes.Structure):
    _fields_ = [('fmtid', GUID), ('pid', wintypes.ULONG)]


class SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('ClassGuid', GUID), ('DevInst', wintypes.DWORD), ('Reserved', ctypes.c_void_p)]


def _key(g, pid):
    return DEVPROPKEY(GUID.from_buffer_copy(uuid.UUID(g).bytes_le), pid)


KEY_BATTERY = _key('104EA319-6EE2-4701-BD47-8DDBF425BBE5', 2)      # DEVPKEY_Bluetooth_Battery (octet, %)
KEY_NAME = _key('a45c254e-df1c-4efd-8020-67d146a850e0', 14)        # DEVPKEY_Device_FriendlyName
KEY_CONTAINER = _key('8c7ed206-3f8a-4827-b3ab-ae9e1faefc6c', 2)    # DEVPKEY_Device_ContainerId
KEY_COD = _key('2bd67d8b-8beb-48d5-87e0-6cda3428040a', 10)         # DEVPKEY_Bluetooth_ClassOfDevice
KEY_CONNECTED = _key('83DA6326-97A6-4088-9453-A1923F573B29', 15)  # DEVPKEY_Device_IsConnected (booléen)

_sa = ctypes.WinDLL('setupapi')
_sa.SetupDiGetClassDevsW.restype = ctypes.c_void_p
_sa.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
_sa.SetupDiEnumDeviceInfo.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(SP_DEVINFO_DATA)]
_sa.SetupDiGetDevicePropertyW.argtypes = [ctypes.c_void_p, ctypes.POINTER(SP_DEVINFO_DATA), ctypes.POINTER(DEVPROPKEY),
                                          ctypes.POINTER(wintypes.ULONG), ctypes.c_void_p, wintypes.DWORD,
                                          ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
_sa.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]


def _prop(h, info, key):
    t, buf, need = wintypes.ULONG(), ctypes.create_string_buffer(512), wintypes.DWORD()
    if not _sa.SetupDiGetDevicePropertyW(h, ctypes.byref(info), ctypes.byref(key), ctypes.byref(t), buf, 512, ctypes.byref(need), 0):
        return None
    if t.value == 0x03:                                  # BYTE
        return buf.raw[0]
    if t.value == 0x11:                                  # BOOLEAN (0xFF = vrai)
        return buf.raw[0] != 0
    if t.value == 0x07:                                  # UINT32
        return int.from_bytes(buf.raw[:4], 'little')
    if t.value == 0x12:                                  # STRING
        return ctypes.wstring_at(buf)
    if t.value == 0x0D:                                  # GUID
        return bytes(buf.raw[:16])
    return None


TYPE_WORDS = [  # premier mot trouvé dans le nom -> type
    ('xbox', 'xbox'), ('dualsense', 'ps5'), ('dualshock', 'ps4'), ('wireless controller', 'ps4'), ('pro controller', 'switch'),
    ('joy-con', 'switch'), ('8bitdo', 'switch'), ('controller', 'other'), ('manette', 'other'), ('gamepad', 'other'),
    ('buds', 'earbuds'), ('airpods', 'earbuds'), ('wf-', 'earbuds'), ('ecouteur', 'earbuds'), ('écouteur', 'earbuds'), ('earbud', 'earbuds'),
    ('mouse', 'mouse'), ('souris', 'mouse'), ('mx master', 'mouse'), ('mx anywhere', 'mouse'),
    ('keyboard', 'keyboard'), ('clavier', 'keyboard'), ('keys', 'keyboard'),
    ('headset', 'headset'), ('headphone', 'headset'), ('casque', 'headset'), ('wh-', 'headset'), ('arctis', 'headset'),
    ('hyperx', 'headset'), ('bose', 'headset'), ('jbl', 'headset'), ('beats', 'headset'),
]
SUFFIXES = re.compile(r'\s+(hands-?free( ag)?|avrcp transport|stereo|a2dp.*|le|audio)$', re.I)


def bt_type(name, cod):
    low = name.lower()
    for w, t in TYPE_WORDS:
        if w in low:
            return t
    if cod:   # classe Bluetooth : 0x04 audio, 0x05 périphérique (clavier / pointeur)
        major, minor = (cod >> 8) & 0x1F, (cod >> 2) & 0x3F
        if major == 0x04:
            return 'headset'
        if major == 0x05:
            return 'keyboard' if minor & 0x10 else 'mouse' if minor & 0x20 else 'other'
    return 'other'


def bt_merge(nodes):
    """Nœuds Windows d'appareils Bluetooth -> un appareil par conteneur.
    Windows garde le dernier % connu après déconnexion : un appareil est connecté si l'un de ses nœuds le dit
    (le drapeau est souvent sur le nœud principal, pas sur celui qui porte la batterie). Aucun drapeau : connecté."""
    found, conn = {}, {}
    for n in nodes:
        if n['conn'] is not None:
            conn[n['cid']] = conn.get(n['cid'], False) or n['conn']
        if n['pct'] is None:
            continue
        prev = found.get(n['cid'])
        if not prev or len(n['name']) < len(prev['name']):   # plusieurs profils pour un même appareil : nom le plus court
            found[n['cid']] = dev(f"bt:{n['cid'].hex()}", bt_type(n['name'], n['cod']), n['name'], 'Bluetooth', n['pct'], False)
    for cid, d in found.items():
        d['on'] = conn.get(cid, True)
    return list(found.values())


def read_bluetooth():
    nodes = []
    for enum in ('BTHENUM', 'BTHLE'):
        h = _sa.SetupDiGetClassDevsW(None, enum, None, 0x2 | 0x4)   # DIGCF_PRESENT | DIGCF_ALLCLASSES
        if not h or h == ctypes.c_void_p(-1).value:
            continue
        try:
            i, info = 0, SP_DEVINFO_DATA(ctypes.sizeof(SP_DEVINFO_DATA))
            while _sa.SetupDiEnumDeviceInfo(h, i, ctypes.byref(info)):
                i += 1
                pct, conn = _prop(h, info, KEY_BATTERY), _prop(h, info, KEY_CONNECTED)
                if pct is None and conn is None:
                    continue
                name = SUFFIXES.sub('', (_prop(h, info, KEY_NAME) or '@bt_device').strip())
                nodes.append(dict(cid=_prop(h, info, KEY_CONTAINER) or name.encode(), name=name, pct=pct, conn=conn,
                                  cod=_prop(h, info, KEY_COD) if pct is not None else None))
        finally:
            _sa.SetupDiDestroyDeviceInfoList(h)
    return bt_merge(nodes)


# ---------------------------------------------------------------- Logitech sans fil (HID++ 2.0)
LOGI = 0x046D
_swid = [0]
_logi_cache = {}   # (path, index) -> (nom, type, features), ou heure du dernier essai sans réponse
LOGI_RETRY_S = 30  # index muet (aucun appareil, ou souris en veille) : réessayé toutes les 30 s


def _hidpp(h, idx, feat, fn, *params, timeout=.5):
    """Requête HID++ longue (0x11) ; renvoie les paramètres de la réponse, b'' si l'appareil la refuse, None s'il se tait.
    L'identifiant logiciel change à chaque requête : une souris qui se réveille répond en retard, et sa réponse serait
    prise pour celle de la question suivante (0.3.6 : longueur du nom lue comme batterie, « logi_device 14 % »)."""
    _swid[0] = _swid[0] % 15 + 1                     # 1 à 15 : 0 est réservé aux notifications
    call = (fn << 4) | _swid[0]
    h.write(bytes([0x11, idx, feat, call, *params]).ljust(20, b'\0'))
    end = time.time() + timeout
    while time.time() < end:
        r = h.read(20, 50)
        if not r or len(r) < 5 or r[1] != idx:
            continue
        if r[2] == 0x8F and r[3] == feat and r[4] == call:   # HID++ 1.0 : appareil absent / éteint
            return None
        if r[0] == 0x11 and r[2] == 0xFF and r[3] == feat and r[4] == call:   # erreur HID++ 2.0
            return b''
        if r[0] == 0x11 and r[2] == feat and r[3] == call:
            return bytes(r[4:])
    return None


def _logi_identify(h, idx):
    """(nom, type, features) ; None si rien à cet index ou si une seule réponse manque : jamais d'identité à moitié lue."""
    ping = _hidpp(h, idx, 0, 1, 0, 0, 0x5A, timeout=.25)   # un seul essai court par index vide, au lieu de cinq
    if not ping or ping[2] != 0x5A:
        return None
    feats = {}
    for f in (0x0005, 0x1004, 0x1000, 0x1001, 0x1F20):
        p = _hidpp(h, idx, 0, 0, f >> 8, f & 0xFF)
        if p is None:
            return None
        feats[f] = p[0] if p else 0                  # 0 : l'appareil n'a pas cette fonction
    name, kind = '@logi_device', 'other'
    if feats[0x0005]:
        n, t, chars = _hidpp(h, idx, feats[0x0005], 0), _hidpp(h, idx, feats[0x0005], 2), b''
        if not n or not t:
            return None
        while len(chars) < n[0]:
            part = _hidpp(h, idx, feats[0x0005], 1, len(chars))
            if not part:
                return None
            chars += part[:n[0] - len(chars)]
        name = chars.decode('utf-8', 'replace').strip('\0 ') or name
        kind = {0: 'keyboard', 2: 'keyboard', 3: 'mouse', 4: 'mouse', 5: 'mouse', 8: 'headset'}.get(t[0], 'other')
    return name, kind, feats


LIPO_CURVE = [(4186, 100), (4067, 90), (3989, 80), (3922, 70), (3859, 60), (3811, 50), (3778, 40), (3751, 30),
              (3717, 20), (3671, 10), (3646, 5), (3579, 2), (3500, 0)]   # tension (mV) -> %, courbe de Solaar


def volt_pct(mv):
    if mv >= LIPO_CURVE[0][0]:
        return 100
    for (vh, ph), (vl, pl) in zip(LIPO_CURVE, LIPO_CURVE[1:]):
        if vl <= mv <= vh:
            return round(pl + (ph - pl) * (mv - vl) / (vh - vl))
    return 0


def parse_logi_battery(feats, reply_1004=None, reply_1000=None, reply_1001=None, reply_1f20=None):
    """Réponses des fonctions batterie -> (pct, en_charge) ou None."""
    if reply_1004:      # UNIFIED_BATTERY.get_status : [%, niveau, état charge, alim externe]
        pct = reply_1004[0] or {8: 90, 4: 50, 2: 20, 1: 5}.get(reply_1004[1])   # 0 : modèle qui ne donne qu'un niveau (plein, bon, bas, critique)
        return pct, reply_1004[2] in (1, 2, 3)
    if reply_1000:      # BATTERY_STATUS : [%, prochain niveau, état]
        return reply_1000[0] or None, reply_1000[2] in (1, 2, 3, 4)   # 0 : inconnu (souvent en charge), pas « vide »
    if reply_1001:      # BATTERY_VOLTAGE : tension mV (gros-boutiste) ; LiPo ~3,5 V vide -> 4,1 V plein
        return volt_pct((reply_1001[0] << 8) | reply_1001[1]), bool(reply_1001[2] & 0x80)
    if reply_1f20:      # ADC_MEASUREMENT (casques) : tension mV + drapeaux ; bit 0 = casque actif, bit 1 = en charge
        if not reply_1f20[2] & 0x01:
            return None
        return volt_pct((reply_1f20[0] << 8) | reply_1f20[1]), bool(reply_1f20[2] & 0x02)
    return None


def read_logitech():
    out = []
    for d in hid.enumerate(LOGI):
        if (d['usage_page'], d['usage']) not in ((0xFF00, 0x0002), (0xFF43, 0x0202)):   # HID++ longue : récepteurs, dongles casques
            continue
        h = hid.device()
        try:
            h.open_path(d['path'])
            for idx in (0xFF, 1, 2, 3, 4, 5, 6):
                key = (d['path'], idx)
                info = _logi_cache.get(key, 0)
                if not isinstance(info, tuple):
                    if time.time() - info < LOGI_RETRY_S:
                        continue
                    info = _logi_cache[key] = _logi_identify(h, idx) or time.time()
                    if not isinstance(info, tuple):
                        continue
                name, kind, f = info
                b = parse_logi_battery(f,
                                       _hidpp(h, idx, f[0x1004], 1) if f[0x1004] else None,
                                       _hidpp(h, idx, f[0x1000], 0) if f[0x1000] and not f[0x1004] else None,
                                       _hidpp(h, idx, f[0x1001], 0) if f[0x1001] and not (f[0x1004] or f[0x1000]) else None,
                                       _hidpp(h, idx, f[0x1F20], 0) if f[0x1F20] and not (f[0x1004] or f[0x1000] or f[0x1001]) else None)
                if b:
                    out.append(dev(f'logi:{name}:{idx}', kind, name, '@wireless', b[0], b[1], usb=(LOGI, d['product_id'])))
        except OSError:
            pass
        finally:
            h.close()
    return out


# ---------------------------------------------------------------- Razer sans fil (protocole des pilotes openrazer)
RAZER = 0x1532
_razer_cache = {}   # chemin -> id de transaction qui répond, ou None (pas de batterie) + heure du dernier essai


def razer_report(cls, cmd, size, tid, args=b''):
    """Rapport feature Razer de 90 octets : statut, transaction, 0, 0, 0, taille, classe, commande, args[80], crc, 0."""
    r = bytearray(90)
    r[1], r[5], r[6], r[7] = tid, size, cls, cmd
    r[8:8 + len(args)] = args
    crc = 0
    for b in r[2:88]:
        crc ^= b
    r[88] = crc
    return bytes(r)


def parse_razer(resp):
    """Réponse (sans l'id de rapport) -> argument 1 (0-255) ou None si la commande n'a pas réussi (statut 0x02)."""
    return resp[9] if resp and len(resp) >= 10 and resp[0] == 0x02 else None


def _razer_query(h, cls, cmd, tid):
    h.send_feature_report(b'\x00' + razer_report(cls, cmd, 0x02, tid))
    time.sleep(.06)
    r = h.get_feature_report(0, 91)
    return parse_razer(bytes(r[1:]) if r and len(r) == 91 else bytes(r or b''))


def read_razer():
    out, done = [], set()
    for d in hid.enumerate(RAZER):
        if d['interface_number'] not in (0, -1) or d['product_id'] in done or (RAZER, d['product_id']) in vendors.rules.DEVICES:   # BlackShark V3… : rules.json
            continue
        path = d['path']
        tid, last = _razer_cache.get(path, (0, 0))
        if tid is None and time.time() - last < 300:     # pas de batterie : on ne réessaie que toutes les 5 min
            continue
        h = hid.device()
        try:
            h.open_path(path)
            for t in ([tid] if tid else (0x1F, 0x3F, 0xFF)):
                lvl = _razer_query(h, 0x07, 0x80, t)
                if lvl is not None:
                    chg = _razer_query(h, 0x07, 0x84, t)
                    _razer_cache[path] = (t, time.time())
                    name = (d['product_string'] or 'Razer').strip()
                    kind = 'keyboard' if re.search(r'keyboard|blackwidow|huntsman|deathstalker|ornata', name, re.I) else \
                           'headset' if re.search(r'headset|kraken|barracuda|nari|blackshark', name, re.I) else 'mouse'
                    out.append(dev(f'razer:{d["product_id"]:04x}', kind, name, '@wireless', round(lvl * 100 / 255), bool(chg),
                                   usb=(RAZER, d['product_id'])))
                    done.add(d['product_id'])
                    break
            else:
                if not tid:                              # déjà lue une fois : elle dort, on réessaie au prochain tour
                    _razer_cache[path] = (None, time.time())
        except OSError:
            if not tid:
                _razer_cache[path] = (None, time.time())
        finally:
            h.close()
    return out


# ---------------------------------------------------------------- marques de niche (vendors.py)
def read_vendors():
    return [dev(f'v:{vid:04x}:{pid:04x}' + (f':{sub}' if sub else ''), kind, name, 'USB' if vendors.rules.wired(vid, pid) else '@24ghz', pct, chg, on=on, usb=(vid, pid))
            for vid, pid, name, kind, pct, chg, on, sub in vendors.scan(hid, note)]


# ---------------------------------------------------------------- tout
SOURCES = [read_playstation, read_switch, read_hyperx, read_headsetcontrol, read_corsair, read_steelseries, read_blackshark, read_nari, read_xbox, read_logitech, read_razer, read_vendors, read_bluetooth]
EVERY = {read_bluetooth: 30, read_headsetcontrol: 5, read_corsair: 5, read_steelseries: 5, read_blackshark: 5, read_nari: 5, read_vendors: 5}   # Windows met la valeur Bluetooth à jour lentement ; HeadsetControl = un processus
_slow = {}
_jobs, _dead = {}, set()   # lectures en cours (fils), sources abandonnées car bloquées
WAIT_S, STUCK_S = 4, 20    # attente max d'un tour de scan ; au-delà de STUCK_S une lecture est jugée bloquée


def _start(key, fn):
    """Lance fn dans son propre fil : une requête HID sans réponse (Windows n'a pas de délai) ne bloque que ce fil."""
    def run():
        try:
            res = fn()
        except Exception:
            LOG.append(traceback.format_exc())
            res = []
        _slow[key] = (time.time(), res)
        _dead.discard(key)                           # bloquée mais finalement revenue : la source reprend du service
    t = threading.Thread(target=run, daemon=True, name=getattr(key, '__name__', str(key)))
    t.started = time.time()
    _jobs[key] = t
    t.start()


def _due(key, every):
    job = _jobs.get(key)
    if key in _dead or job and job.is_alive():
        return False
    return time.time() - _slow.get(key, (0, []))[0] > every


def _watch(keys):
    deadline = time.time() + WAIT_S
    for k in keys:
        if k in _jobs:
            _jobs[k].join(max(0, deadline - time.time()))
    for k, job in list(_jobs.items()):
        if job.is_alive() and time.time() - job.started > STUCK_S:
            del _jobs[k]
            if k is read_generic and _generic_at[0]:   # l'appareil muet est écarté, la lecture standard repart sans lui
                _fields[_generic_at[0]] = []
                LOG.append(f'stuck: read_generic on {_generic_at[0]!r}, skipped from now on')
            else:
                _dead.add(k)
                _slow.pop(k, None)                   # sinon son dernier % resterait affiché comme s'il était à jour
                LOG.append(f'stuck: {job.name}, paused until it answers')


def scan():
    for src in SOURCES:
        if _due(src, EVERY.get(src, 0)):
            _start(src, src)
    _watch(SOURCES)
    out = []
    for src in SOURCES:
        out += _slow.get(src, (0, []))[1]
    known = {d['usb'] for d in out if d.get('usb')}
    if _due(read_generic, 30):                       # ouvre chaque appareil inconnu : pas plus d'une fois toutes les 30 s
        _start(read_generic, lambda: read_generic(known))
    _watch([read_generic])
    out += _slow.get(read_generic, (0, []))[1]
    try:
        out += unknown_headsets(hid.enumerate(), {d['usb'] for d in out if d.get('usb')}, audio=audio_names(), brands=
                                {d['usb'][0] for d in out if d.get('usb') and d['type'] == 'headset' and d['pct'] is not None})
    except Exception:
        LOG.append(traceback.format_exc())
    del LOG[:-20]
    hc_usb = {d['usb'] for d in out if d['k'].startswith('hc:')}   # casque Corsair déjà lu par HeadsetControl : pas de doublon
    out = [d for d in out if not (d['k'].startswith(('corsair:', 'logi:', 'v:')) and d.get('usb') in hc_usb)]   # Logitech G : idem
    v_usb = {d['usb'] for d in out if d['k'].startswith('v:') and d['pct'] is not None}
    out = [d for d in out if not (d['k'].startswith('xbox:') and d.get('usb') in v_usb)]   # GameSir, Flydigi : leur dongle est plus précis que Windows
    if any(d['type'] == 'xbox' for d in out):            # manette Xbox vue en XInput : pas de doublon Bluetooth
        out = [d for d in out if not (d['k'].startswith('bt:') and d['type'] == 'xbox')]
    return out


def status():
    """Une ligne par lecteur : en cours depuis combien de temps, dernier résultat, abandonné…"""
    now, out = time.time(), []
    for key in SOURCES + [read_generic]:
        t, res = _slow.get(key, (0, []))
        job = _jobs.get(key)
        st = 'disabled (stuck)' if key in _dead else f'running for {now - job.started:.0f} s' if job and job.is_alive() else 'idle'
        out.append(f"{key.__name__}: {st}, " + (f"{len(res)} device(s) {now - t:.0f} s ago" if t else 'never finished'))
    if _generic_at[0]:
        out.append(f'read_generic last opened {_generic_at[0]!r}')
    out += [f'logitech index {i}: {v[0]}, {v[1]}, ' + ' '.join(f'{f:04x}={n}' for f, n in v[2].items())
            for (_, i), v in list(_logi_cache.items()) if isinstance(v, tuple)]
    return out + [f'blackshark {x}' for x in BS_TRACE[-6:]]


def hid_summary():
    """Liste lisible de tous les appareils HID, pour le rapport de diagnostic."""
    seen, lines = set(), []
    for d in hid.enumerate():
        k = (d['vendor_id'], d['product_id'], d['interface_number'], d['usage_page'])   # chaque canal : utile pour ajouter un appareil
        if k in seen:
            continue
        seen.add(k)
        audio = audio_names().get(k[:2])             # nom Windows de la partie audio : identifie les casques au nom HID générique
        lines.append(f"{d['vendor_id']:04x}:{d['product_id']:04x}  if{d['interface_number']}  page {d['usage_page']:04x}  "
                     f"{d['manufacturer_string'] or ''} {d['product_string'] or ''}".rstrip() + (f'  (audio: {audio})' if audio else ''))
    return lines


def logi_test():
    """Souris Logitech derrière un récepteur, réveillée à différents moments : le bon nom et le bon %, ou rien. Jamais autre chose."""
    global time
    name, now = b'PRO X Wireless', [1000.0]
    def sleep(s): now[0] += s
    class FakeLogi:
        def __init__(s): s.q = []
        def open_path(s, p): pass
        def close(s): pass
        def write(s, b):
            _, i, feat, fn = b[:4]
            if i != 1:                                   # les autres index sont vides
                return
            if feat == 0:
                r = [{0x0005: 3, 0x1004: 4}.get(b[4] << 8 | b[5], 0)] if fn >> 4 == 0 else [4, 2, b[6]]
            elif feat == 3:
                r = {0: [len(name)], 1: list(name[b[4]:b[4] + 16]), 2: [3]}[fn >> 4]
            else:
                r = [93, 8, 0]
            s.q.append((max(time.time(), wake), bytes([0x11, i, feat, fn] + r).ljust(20, b'\0')))
        def read(s, n, t):
            assert t, 'read(…, 0) bloque sur un vrai appareil sans rapport en attente'
            if s.q and s.q[0][0] <= time.time() + t / 1000:
                time.sleep(max(0, s.q[0][0] - now[0]))
                return list(s.q.pop(0)[1])
            time.sleep(t / 1000)
            return []
    real, _logi_cache_saved = (hid.device, hid.enumerate), dict(_logi_cache)
    real_time, time = time, types.SimpleNamespace(time=lambda: now[0], sleep=sleep)   # horloge simulée : le test n'attend pas
    hid.device, hid.enumerate = FakeLogi, lambda *a: [dict(path=b'p', usage_page=0xFF00, usage=2, product_id=0xC547)]
    good = [('logi:PRO X Wireless:1', 'mouse', 93)]
    try:
        for late in [i / 20 for i in range(60)]:
            _logi_cache.clear()
            t0 = time.time()
            wake = t0 + late
            got = [(d['k'], d['type'], d['pct']) for d in read_logitech()]
            assert got == good if not late else got in ([], good), (late, got)
            assert time.time() - t0 < 3.5, 'plus long que WAIT_S : la souris manque au premier tour'
        now[0] = wake + 1
        _logi_cache[b'p', 1] = 0                         # le délai de 30 s est passé, elle est réveillée
        assert [(d['k'], d['type'], d['pct']) for d in read_logitech()] == good
    finally:
        time, (hid.device, hid.enumerate) = real_time, real
        _logi_cache.clear()
        _logi_cache.update(_logi_cache_saved)


def self_test():
    # sans HID_LOCK, ce test fait planter le processus (0xc0000374) : enumerate sans résultat écrit l'erreur globale
    ts = [threading.Thread(target=lambda: [hid.enumerate(0x1B1C, 0x1234) for _ in range(800)]) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    IDLE.clear()
    bt = [0x31] + [128] * 4 + [0] * 73
    still = pad_input(bt, True)
    assert touched('i', still, 100) == 100
    bt[2] = 131                                      # tremblement du stick : pas touchée
    assert touched('i', pad_input(bt, True), 105) == 100
    bt[9] = 0x28                                     # bouton ✕ (octet 8 + 1 en Bluetooth)
    assert touched('i', pad_input(bt, True), 110) == 110
    assert touched('i', pad_input(bt, True), 200) == 200   # revenue après 90 s d'absence : compte remis à zéro
    ds4 = [0x11] + [0] * 77
    ds4[9] = 0xFC                                    # compteur DS4 (6 bits hauts de l'octet 7 + 2) : ignoré
    assert pad_input(ds4, False) == pad_input([0x11] + [0] * 77, False)
    usb = [0x01] + [0] * 63
    usb[53] = 0x29
    assert parse_dualsense(usb) == (100, True, 'USB')
    usb[53] = 0x13
    assert parse_dualsense(usb) == (35, True, 'USB')
    bt = [0x31] + [0] * 77
    bt[54] = 0x05
    assert parse_dualsense(bt) == (55, False, 'Bluetooth')
    assert parse_dualsense([0x01] + [0] * 9) is None
    r = [0x01] + [0] * 63
    r[30] = 0x1B
    assert parse_ds4(r) == (100, True, 'USB')            # câble + plein
    r[30] = 0x14
    assert parse_ds4(r) == (40, True, 'USB')
    b = [0x11] + [0] * 77
    b[32] = 0x07
    assert parse_ds4(b) == (75, False, 'Bluetooth')
    assert parse_logi_battery({}, reply_1004=bytes([64, 4, 1, 1])) == (64, True)
    assert parse_logi_battery({}, reply_1000=bytes([30, 20, 0])) == (30, False)
    assert parse_logi_battery({}, reply_1000=bytes([0, 0, 1])) == (None, True) and parse_logi_battery({}, reply_1004=bytes([0, 4, 0, 0])) == (50, False)
    assert parse_logi_battery({}, reply_1001=bytes([0x0F, 0xA0, 0x00])) == (81, False)   # 4000 mV
    assert parse_logi_battery({}, reply_1f20=bytes([0x0F, 0x1F, 0x03])) == (62, True)    # 3871 mV, actif, en charge
    assert parse_logi_battery({}, reply_1f20=bytes([0x0F, 0x1F, 0x00])) is None          # casque inactif
    logi_test()
    assert volt_pct(4300) == 100 and volt_pct(3400) == 0 and volt_pct(3811) == 50
    assert bt_type('WH-1000XM4 Hands-Free', None) == 'headset'
    assert bt_type('MX Master 3', None) == 'mouse'
    assert bt_type('Pro Controller', None) == 'switch'
    assert bt_type('Truc', 0x240404) == 'headset'          # classe audio
    assert bt_type('Truc', 0x000580) == 'mouse'            # périphérique pointeur
    assert SUFFIXES.sub('', 'WH-1000XM4 Hands-Free AG') == 'WH-1000XM4'
    assert dev('a', 'headset', 'n', 'l', None, False)['pct'] is None
    assert _clean_mac('A0:AB:51:01:02:03') == 'a0ab51010203' and _clean_mac('') is None and _clean_mac('000000000000') is None
    # sortie DualSense : tailles, drapeaux, couleur, CRC Bluetooth
    u = dualsense_report(False, light=(1, 2, 3), player=1, mic=True)
    assert len(u) == 63 and u[0] == 0x02 and u[2] == 0x01 | 0x04 | 0x10 and u[9] == 1 and u[45:48] == bytes([1, 2, 3]) and u[44] == 0b00100 | 0x20
    bt = dualsense_report(True, light=(9, 8, 7), seq=3)
    assert len(bt) == 78 and bt[0] == 0x31 and bt[1] == 0x30 and bt[2] == 0x10 and bt[47:50] == bytes([9, 8, 7])
    assert int.from_bytes(bt[74:], 'little') == zlib.crc32(b'\xa2' + bt[:74])
    assert dualsense_report(False, rumble=200)[1] == 0x03 and dualsense_report(False, rumble=200)[3:5] == bytes([200, 200])
    d4 = ds4_report(False, light=(5, 6, 7), rumble=0)
    assert len(d4) == 32 and d4[0] == 0x05 and d4[1] == 0x03 and d4[6:9] == bytes([5, 6, 7])
    d4b = ds4_report(True, light=(5, 6, 7))
    assert len(d4b) == 78 and d4b[:2] == bytes([0x11, 0xC0]) and d4b[3] == 0x02 and d4b[8:11] == bytes([5, 6, 7])
    assert int.from_bytes(d4b[74:], 'little') == zlib.crc32(b'\xa2' + d4b[:74])
    # Xbox : rapport de batterie Windows.Gaming.Input
    assert parse_battery_report(1200, 2400, 1) == (50, False) and parse_battery_report(2400, 2400, 3) == (100, True)
    assert parse_battery_report(2500, 2400, 2) == (100, False)          # usure : jamais plus de 100 %
    assert parse_battery_report(None, None, 0) is None and parse_battery_report(10, 0, 1) is None
    assert not Gamepad or (int(BatteryStatus.CHARGING), int(BatteryStatus.NOT_PRESENT)) == (3, 0)
    assert isinstance(read_xbox(), list)
    # Corsair Bragi : réponses, cible, refus, faux appareil complet (notification parasite, casque à 76,4 % en charge)
    ok = [0x01, 0x01, 0x02, 0x00] + list((764).to_bytes(4, 'little')) + [0] * 56
    assert parse_bragi(ok, 0x09) == 764 and parse_bragi(ok, 0x08) is None and parse_bragi([], 0x09) is None
    assert parse_bragi([0x01, 0x01, 0x02, 0x05] + [0] * 60, 0x09) is False
    class FakeBragi:
        def __init__(s, replies): s.replies, s.queue, s.sent = replies, [], []
        def write(s, b): s.sent.append(bytes(b)); s.queue += [[0x01, 0x01, 0x12, 0, 1, 0, 0, 0], s.replies.get((b[1], b[3]), [])]
        def read(s, n, t):
            assert t, 'read(…, 0) bloque sur un vrai appareil sans rapport en attente'
            return s.queue.pop(0) if s.queue else []
    reply = lambda t, v: [0x01, 0x00 if t == 8 else 0x01, 0x02, 0x00] + list(v.to_bytes(4, 'little')) + [0] * 56
    f = FakeBragi({(0x09, 0x0F): reply(9, 764), (0x09, 0x10): reply(9, 1)})
    assert corsair_battery(f) == (76, True) and f.sent[0][:5] == bytes([0x02, 0x09, 0x02, 0x0F, 0x00]) and len(f.sent[0]) == 64
    assert corsair_battery(FakeBragi({(0x08, 0x0F): reply(8, 1000), (0x08, 0x10): reply(8, 2)})) == (100, False)   # filaire
    assert corsair_battery(FakeBragi({})) is None                       # récepteur seul, casque éteint
    # K65 PLUS : sans numéro de rapport ; réponses d'erreur du cousin (00 02 03) à la forme casque, puis 87 % en charge
    class FakeK65(FakeBragi):
        def write(s, b):
            s.sent.append(bytes(b))
            v = {0x0F: 870, 0x10: 1}[b[3]] if b[1] == 0x09 else None
            s.queue.append([0x00, 0x02, 0x03] + [0] * 61 if b[0] == 0x02 else [0x01, 0x02, 0x00] + list(v.to_bytes(4, 'little')) + [0] * 57 if v else [])
    f = FakeK65({})
    assert corsair_battery(f) == (87, True) and f.sent[-1][:4] == bytes([0, 9, 2, 0x10]) and len(f.sent[-1]) == 65
    f = FakeK65({})
    assert corsair_battery(f, numbered_first=False) == (87, True) and all(x[0] == 0 for x in f.sent)   # clavier : forme 00 d'abord
    k65 = [dev('corsair:2b07', 'keyboard', 'K65 PLUS Wireless', '@wireless', None, False, on=False),
           dev('corsair:2b11', 'keyboard', 'CORSAIR K65 PLUS WIRELESS Keyboard', '@wireless', 80, True)]
    m = corsair_merge(k65)
    assert len(m) == 1 and m[0]['pct'] == 80 and m[0]['chg'] and m[0]['k'] == 'corsair:k65pluswireless' and m[0]['legacy'] == 'corsair:2b11'
    assert corsair_merge(k65[:1])[0]['k'] == m[0]['k']     # câble pas ouvert à ce scan : même ligne, pas un doublon
    assert cal_expect(True, 'begin', 'center') == {0x83: bytes.fromhex('83010101')}
    assert cal_expect(True, 'end', 'range') == {0x83: bytes.fromhex('83010202')}
    assert cal_expect(False, 'sample', 'center') == {0x91: bytes.fromhex('91010101'), 0x92: bytes.fromhex('920101ff')}
    assert cal_expect(False, 'end', 'center') == {0x91: bytes.fromhex('91010102'), 0x92: bytes.fromhex('92010101')}
    assert cal_expect(False, 'end', 'range') == {0x91: bytes.fromhex('91010202'), 0x92: bytes.fromhex('92010201')}

    class FakeDS5:
        def __init__(self, refuse=False): self.sent, self.last, self.refuse, self.locked = [], None, refuse, True
        def open_path(self, p): pass
        def close(self): pass
        def send_feature_report(self, b):
            self.sent.append(bytes(b)); self.last = bytes(b)
            if b[:3] == bytes([0x80, 3, 2]): self.locked = False
            if b[:3] == bytes([0x80, 3, 1]): self.locked = True
        def get_feature_report(self, rid, n):
            if rid == 0x83:
                a, b = self.last[1], self.last[3]
                return list(bytes([0x83, 1, b, 2 if a == 2 else 1 if not self.refuse else 9]))
            return [0x81] + list((0x03030201 if self.locked else 0x03030200).to_bytes(4, 'big'))
    real, PADS['t'], PAD_PID['t'] = hid.device, ('p', True, False), 0x0CE6
    try:
        f = FakeDS5(); hid.device = lambda: f
        assert pad_calibrate('t', 'center') == (True, 'temporary')
        assert [x[:4] for x in f.sent[:6]] == [bytes([0x82, 1, 1, 1])] + [bytes([0x82, 3, 1, 1])] * 4 + [bytes([0x82, 2, 1, 1])]
        assert pad_calibrate('t', 'save') == (True, 'temporary') and bytes([0x80, 3, 2, 101, 50, 64, 12]) in f.sent
        f = FakeDS5(refuse=True); hid.device = lambda: f
        assert pad_calibrate('t', 'range_begin')[0] is False                     # réponse inattendue : arrêt, pas de suite
        PADS['t'] = ('p', True, True)
        assert pad_calibrate('t', 'center') == (False, 'usb')                    # Bluetooth : refusé avant tout envoi
        PADS['t'], PAD_PID['t'] = ('p', True, False), 0x0DF2
        assert not calib_ok('t')                                                 # DualSense Edge : refusée
    finally:
        hid.device = real; PADS.pop('t'); PAD_PID.pop('t')
    assert parse_void([0x64, 0, 0x80 | 57, 0xB1, 1]) == (57, False) and parse_void([0x64, 0, 90, 0xB1, 5]) == (90, True)
    assert parse_void([0x64, 0, 50, 0xB1, 0]) is None and parse_void([0x01, 0, 50, 0xB1, 1]) is None and parse_void([]) is None
    hs80 = [dict(vendor_id=CORSAIR, product_id=0x0A6B, product_string='CORSAIR HS80 RGB Wireless Gaming Receiver', usage_page=up,
                 interface_number=i, path=f'{up:x}-{i}'.encode()) for up, i in ((0xFFC5, 3), (0xFF42, 4), (0xFF42, 3), (0x000C, 3))]
    fan = dict(vendor_id=CORSAIR, product_id=0x0C1C, product_string='Commander Core', usage_page=0xFF42, interface_number=0, path=b'x')
    assert corsair_candidates(hs80 + [fan]) == {0x0A6B: ('CORSAIR HS80 RGB Wireless Gaming Receiver',
                                                         [('bragi', b'ff42-3'), ('bragi', b'ff42-4'), ('void', b'ffc5-3')])}
    assert pad_name(0x045E, 'Xbox Wireless Controller') == '@xbox' and pad_name(0x2DC8, ' 8BitDo Ultimate ') == '8BitDo Ultimate'
    assert pad_name(0x2DC8, '') == '@xbox'
    assert RECEIVER_SUFFIX.sub('', 'CORSAIR HS80 RGB Wireless Gaming Receiver') == 'CORSAIR HS80 RGB Wireless'
    assert isinstance(read_corsair(), list)
    # batterie HID standard : un octet de bourrage puis Battery Strength (0-255) dans le rapport feature 5
    desc = bytes([0x05, 0x06, 0x85, 0x05, 0x15, 0x00, 0x26, 0xFF, 0x00, 0x75, 0x08, 0x95, 0x01, 0xB1, 0x03,
                  0x09, 0x20, 0xB1, 0x02])
    assert battery_fields(desc) == [('feature', 5, 8, 8, 0, 255)]
    assert battery_value([5, 0xAA, 128], battery_fields(desc)[0]) == 50 and battery_value([6, 0, 128], battery_fields(desc)[0]) is None
    desc = bytes([0x05, 0x85, 0x09, 0x65, 0x15, 0x00, 0x25, 0x64, 0x75, 0x08, 0x95, 0x01, 0x81, 0x02])   # AbsoluteStateOfCharge
    assert battery_fields(desc) == [('input', 0, 0, 8, 0, 100)] and battery_value([0, 77], battery_fields(desc)[0]) == 77
    assert battery_value([0, 150], battery_fields(desc)[0]) is None                # hors bornes
    assert battery_fields(bytes([0x05, 0x01, 0x09, 0x02, 0xA1, 0x01, 0x75, 0x08, 0x95, 0x03, 0x81, 0x06, 0xC0])) == []   # souris sans batterie
    assert isinstance(read_generic(set()), list)
    vendors.self_test()
    assert isinstance(read_vendors(), list)
    # SteelSeries
    assert parse_ss([0xD2, 0x80 | 15], True) == (70, True) and parse_ss([0x92, 21], True) == (100, False)
    assert parse_ss([0xD2, 0], True) is None and parse_ss([], True) is None          # souris éteinte
    assert parse_ss([55, 0, 1], False) == (55, True) and parse_ss([200, 0, 0], False) is None
    assert isinstance(read_steelseries(), list)
    # Razer BlackShark V2 HyperSpeed : trame de référence du projet blackshark-battery (XOR = 0xC7)
    f = bs_frame(0x60, 0x21, 0x80)
    assert len(f) == 64 and f[0] == 0x02 and (f[2], f[6], f[9], f[10]) == (0x60, 0x04, 0x80, 0x21) and f[62] == 0xC7 and f[63] == 0
    assert bs_frame(0x61, 0x2A, 0x80)[62] == 0xCD
    ack = lambda seq, cmd, v: [0x02, 0x00, seq] + [0] * 6 + [0x80, cmd, 0x01, 0x01, v] + [0] * 50
    assert parse_bs(ack(0x60, 0x21, 57), 0x60, 0x21) == 57 and parse_bs(ack(0x60, 0x21, 57)[1:], 0x60, 0x21) == 57   # avec / sans report id
    assert parse_bs(ack(0x61, 0x21, 57), 0x60, 0x21) is None and parse_bs(ack(0x60, 0x2A, 1), 0x60, 0x21) is None
    class FakeBS:
        def __init__(s, vals): s.vals, s.queue = vals, []
        def write(s, b):
            if b[10] in s.vals:
                s.queue += [[0x02, 0, 0x7F] + [0] * 61, ack(b[2], b[10], s.vals[b[10]])]   # une notification parasite d'abord
        def read(s, n, t):
            assert t, 'read(…, 0) bloque sur un vrai appareil sans rapport en attente'
            return s.queue.pop(0) if s.queue else []
    assert blackshark_battery(FakeBS({0x21: 64, 0x2A: 1}), 0x80) == (64, True)
    assert blackshark_battery(FakeBS({0x21: 90}), 0x80) == (90, False)          # pas de réponse à 0x2A : pas en charge
    assert blackshark_battery(FakeBS({}), 0x80) is None                         # casque éteint
    assert isinstance(read_blackshark(), list)
    # Bluetooth : AirPods déconnectés (Windows garde le dernier %) ; drapeau sur le nœud principal seulement
    n = lambda cid, name, pct=None, conn=None: dict(cid=cid, name=name, pct=pct, conn=conn, cod=None)
    m = bt_merge([n(b'a', 'AirPods', conn=False), n(b'a', 'AirPods Hands-Free', 70, conn=False),
                  n(b'b', 'Stealth 500X', conn=True), n(b'b', 'Stealth 500X Hands-Free', 100, conn=False),
                  n(b'c', 'Vieille souris', 40)])
    assert [(d['name'], d['pct'], d['on']) for d in m] == [('AirPods Hands-Free', 70, False), ('Stealth 500X Hands-Free', 100, True),
                                                          ('Vieille souris', 40, True)]
    # scan : une source qui ne répond jamais ne bloque pas les autres, puis est abandonnée
    global WAIT_S, STUCK_S
    saved = SOURCES[:], EVERY.copy(), WAIT_S, STUCK_S
    gate = threading.Event()
    hang = lambda: gate.wait() and []
    ok_src = lambda: [dev('t:ok', 'mouse', 'Ok', 'USB', 50, False)]
    SOURCES[:], WAIT_S, STUCK_S = [hang, ok_src], .3, .5
    EVERY.clear()
    t0 = time.time()
    assert [d['k'] for d in scan() if d['k'].startswith('t:')] == ['t:ok'] and time.time() - t0 < 5
    time.sleep(.6)
    scan()
    assert hang in _dead and any('stuck' in m for m in LOG)
    gate.set()
    end = time.time() + 2
    while hang in _dead and time.time() < end:
        time.sleep(.01)
    assert hang not in _dead                         # elle a fini par répondre : plus abandonnée
    SOURCES[:], WAIT_S, STUCK_S = saved[0], saved[2], saved[3]
    EVERY.update(saved[1])
    _jobs.pop(hang, None); _jobs.pop(ok_src, None); _slow.pop(hang, None); _slow.pop(ok_src, None)
    del LOG[:]
    # la lecture standard laisse les appareils des lecteurs dédiés et les canaux propriétaires
    e = lambda v, p, up: dict(vendor_id=v, product_id=p, usage_page=up, usage=1)
    assert not generic_ok(e(RAZER, 0x0565, 0x000C)) and not generic_ok(e(0x1234, 1, 0xFF00)) and not generic_ok(e(0x258A, 0x2022, 0x0001), {(0x258A, 0x2022)})
    assert generic_ok(e(0x1234, 1, 0x000C)) and generic_ok(e(0x00FF, 0xBACC, 0x000D))
    assert isinstance(status(), list) and all(isinstance(x, str) for x in status())
    # Switch
    assert parse_switch([0x30, 0, 0x91]) == (100, True)    # 8 plein + en charge
    assert parse_switch([0x21, 0, 0x40]) == (40, False)
    assert parse_switch([0x3F, 0, 0]) is None
    # Razer
    rr = razer_report(0x07, 0x80, 0x02, 0x1F)
    assert len(rr) == 90 and rr[1] == 0x1F and rr[6:8] == bytes([0x07, 0x80]) and rr[88] == 0x02 ^ 0x07 ^ 0x80
    ok = bytearray(90); ok[0], ok[9] = 0x02, 255
    assert parse_razer(bytes(ok)) == 255 and parse_razer(bytes(90)) is None
    # HeadsetControl
    hc = parse_hc({'devices': [
        {'device': 'Arctis Nova 7', 'id_vendor': '0x1038', 'id_product': '0x2202', 'capabilities_str': ['sidetone', 'battery'],
         'battery': {'status': 'BATTERY_AVAILABLE', 'level': 42, 'time_to_empty_min': 600}},
        {'device': 'G535', 'id_vendor': '0x046d', 'id_product': '0x0ac4', 'battery': {'status': 'BATTERY_CHARGING', 'level': -1}},
        {'device': 'Off', 'id_vendor': '0x1b1c', 'id_product': '0x0a51', 'battery': {'status': 'BATTERY_UNAVAILABLE', 'level': -1}},
        {'device': 'HyperX', 'id_vendor': '0x03f0', 'id_product': '0x06be', 'battery': {'status': 'BATTERY_AVAILABLE', 'level': 5}}]})
    assert [(d['name'], d['pct'], d['chg'], d['on']) for d in hc] == [('Arctis Nova 7', 42, False, True), ('G535', None, True, True), ('Off', None, False, False)]
    assert hc[0]['hours'] == 10 and hc[0]['k'] == 'hc:1038:2202' and hc[0]['hc'] == '1038:2202' and 'sidetone' in hc[0]['caps']
    if os.path.exists(HC):                                 # le vrai binaire, avec son appareil de test intégré
        mock = parse_hc(json.loads(hc_run('--test-device', '-b', '-o', 'json').stdout))
        assert mock and mock[0]['pct'] == 42 and mock[0]['on'], mock
    # casques inconnus
    fake = [dict(vendor_id=0x1038, product_id=0x12AD, product_string='Arctis 7 Wireless'),
            dict(vendor_id=0x1038, product_id=0x12AD, product_string='Arctis 7 Wireless'),
            dict(vendor_id=0x1111, product_id=1, product_string='USB Headset'),            # filaire : ignoré
            dict(vendor_id=0x2222, product_id=2, product_string='Cloud Alpha Wireless')]
    assert [d['name'] for d in unknown_headsets(fake, set(), {0x1038})] == ['Cloud Alpha Wireless']   # SteelSeries déjà lu : pas de doublon
    u = unknown_headsets(fake, {(0x2222, 2)})
    assert [d['name'] for d in u] == ['Arctis 7 Wireless'] and u[0]['pct'] is None
    # nom HID générique (« Razer Hid Interface ») : le nom audio de Windows suffit ; un micro USB reste ignoré
    nari = [dict(vendor_id=RAZER, product_id=0x051A, product_string='Razer Hid Interface'),
            dict(vendor_id=0x145F, product_id=0x0254, product_string='Trust GXT 232 Microphone')]
    audio = {(RAZER, 0x051A): 'Razer Nari Ultimate', (0x145F, 0x0254): 'Trust GXT 232 Microphone'}
    assert [(d['name'], d['pct'], d['on']) for d in unknown_headsets(nari, set(), audio=audio)] == [('Razer Nari Ultimate', None, True)]
    assert unknown_headsets(nari, set()) == []
    names = audio_names()
    assert isinstance(names, dict) and all(isinstance(v, str) for v in names.values())
    # Nari Ultimate : trame réelle (3552 mV, 30 %, sur batterie), cache vide = éteint, autre trame = pas la réponse
    frame = bytes.fromhex('ff0f05fe12041f0805030502' + '0de01e') + bytes(49)
    assert parse_nari(frame) == (30, False) and parse_nari(frame[:9] + b'\x05' + frame[10:]) == (30, True)
    assert parse_nari(frame[:14] + bytes(50)) == vendors.OFF and parse_nari(bytes.fromhex('ff0100fe12041f0805') + bytes(55)) == vendors.OFF and parse_nari(b'\x02' + frame[1:]) is None
    assert isinstance(scan(), list)                        # aucune source ne fait planter le scan
    print('devices ok')


if __name__ == '__main__':
    self_test()
    for d in scan():
        print(d)
    print('\n'.join(LOG))
