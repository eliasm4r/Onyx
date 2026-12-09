"""Lecture des batteries. Chaque source renvoie des dicts :
{k: id stable, type: ps5|ps4|xbox|headset|mouse|keyboard|earbuds|other, name, link, pct, chg, on, hours}
Une source qui plante ne casse jamais les autres (voir scan())."""
import ctypes, re, time, traceback, uuid
from ctypes import wintypes
import hid

LOG = []   # dernières erreurs, pour le débogage chez quelqu'un d'autre


def dev(k, type, name, link, pct, chg, hours=None, on=True):
    return dict(k=k, type=type, name=name, link=link, pct=max(0, min(100, int(pct))), chg=bool(chg), on=on, hours=hours)


# ---------------------------------------------------------------- PlayStation (HID Sony)
SONY = 0x054C
PS5_PIDS = {0x0CE6: 'Manette DualSense', 0x0DF2: 'Manette DualSense Edge'}
PS4_PIDS = {0x05C4: 'Manette DualShock 4', 0x09CC: 'Manette DualShock 4', 0x0BA0: 'Manette DualShock 4'}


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
        except OSError:
            p = None
        finally:
            h.close()
        if p:
            t = 'ps5' if ps5 else 'ps4'
            n = sum(x['type'] == t for x in out)          # index plutôt que n° de série : même clé en USB et en Bluetooth
            out.append(dev(f'{t}:{n}', t, (PS5_PIDS if ps5 else PS4_PIDS)[pid], p[2], p[0], p[1], hours=7 if ps5 else 6))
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
            return [dev('hyperx', 'headset', 'HyperX Cloud III S', '2,4 GHz', pct or 0, chg, hours=120, on=pct is not None)]
    return []


# ---------------------------------------------------------------- Xbox (XInput)
class XINPUT_BATTERY_INFORMATION(ctypes.Structure):
    _fields_ = [('BatteryType', ctypes.c_ubyte), ('BatteryLevel', ctypes.c_ubyte)]


try:
    _xinput = ctypes.WinDLL('xinput1_4')
except OSError:
    _xinput = None


def read_xbox():
    """XInput ne donne que 4 niveaux (vide/faible/moyen/plein) : pourcentages approximatifs."""
    out = []
    for i in range(4) if _xinput else ():
        info = XINPUT_BATTERY_INFORMATION()
        if _xinput.XInputGetBatteryInformation(i, 0, ctypes.byref(info)) != 0:
            continue
        if info.BatteryType in (2, 3):                 # piles alcalines / batterie NiMH (filaire ou inconnu : pas de batterie lisible)
            out.append(dev(f'xbox:{i}', 'xbox', 'Manette Xbox', 'Sans fil', {0: 5, 1: 25, 2: 60, 3: 100}[info.BatteryLevel & 3], False, hours=30))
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
    if t.value == 0x07:                                  # UINT32
        return int.from_bytes(buf.raw[:4], 'little')
    if t.value == 0x12:                                  # STRING
        return ctypes.wstring_at(buf)
    if t.value == 0x0D:                                  # GUID
        return bytes(buf.raw[:16])
    return None


TYPE_WORDS = [  # premier mot trouvé dans le nom -> type
    ('xbox', 'xbox'), ('dualsense', 'ps5'), ('dualshock', 'ps4'), ('controller', 'other'), ('manette', 'other'),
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


def read_bluetooth():
    found = {}
    for enum in ('BTHENUM', 'BTHLE'):
        h = _sa.SetupDiGetClassDevsW(None, enum, None, 0x2 | 0x4)   # DIGCF_PRESENT | DIGCF_ALLCLASSES
        if not h or h == ctypes.c_void_p(-1).value:
            continue
        try:
            i, info = 0, SP_DEVINFO_DATA(ctypes.sizeof(SP_DEVINFO_DATA))
            while _sa.SetupDiEnumDeviceInfo(h, i, ctypes.byref(info)):
                i += 1
                pct = _prop(h, info, KEY_BATTERY)
                if pct is None:
                    continue
                name = SUFFIXES.sub('', (_prop(h, info, KEY_NAME) or 'Appareil Bluetooth').strip())
                cid = _prop(h, info, KEY_CONTAINER) or name.encode()
                prev = found.get(cid)
                if not prev or len(name) < len(prev['name']):   # plusieurs profils pour un même appareil : nom le plus court
                    found[cid] = dev(f'bt:{cid.hex()}', bt_type(name, _prop(h, info, KEY_COD)), name, 'Bluetooth', pct, False)
        finally:
            _sa.SetupDiDestroyDeviceInfoList(h)
    return list(found.values())


# ---------------------------------------------------------------- Logitech sans fil (HID++ 2.0)
LOGI = 0x046D
SWID = 0x0B
_logi_cache = {}   # (path, index) -> (nom, type, features) ou None si rien à cet index


def _hidpp(h, idx, feat, fn, *params):
    """Requête HID++ longue (0x11) ; renvoie les paramètres de la réponse ou None."""
    h.write(bytes([0x11, idx, feat, (fn << 4) | SWID, *params]).ljust(20, b'\0'))
    end = time.time() + .25
    while time.time() < end:
        r = h.read(20, 100)
        if not r or r[1] != idx:
            continue
        if r[0] == 0x10 and r[2] == 0x8F:                # HID++ 1.0 : appareil absent / éteint
            return None
        if r[0] == 0x11 and r[2] == 0xFF and r[3] == feat:   # erreur HID++ 2.0
            return None
        if r[0] == 0x11 and r[2] == feat and r[3] == (fn << 4) | SWID:
            return bytes(r[4:])
    return None


def _feature(h, idx, fid):
    p = _hidpp(h, idx, 0, 0, fid >> 8, fid & 0xFF)
    return p[0] if p and p[0] else None


def _logi_identify(h, idx):
    feats = {f: _feature(h, idx, f) for f in (0x0005, 0x1004, 0x1000, 0x1001)}
    if not any(feats[f] for f in (0x1004, 0x1000, 0x1001)):
        return None
    name, kind = 'Appareil Logitech', 'other'
    if feats[0x0005]:
        n = _hidpp(h, idx, feats[0x0005], 0)
        chars = b''
        while n and len(chars) < n[0]:
            part = _hidpp(h, idx, feats[0x0005], 1, len(chars))
            if not part:
                break
            chars += part[:n[0] - len(chars)]
        name = chars.decode('utf-8', 'replace').strip('\0 ') or name
        t = _hidpp(h, idx, feats[0x0005], 2)
        if t:
            kind = {0: 'keyboard', 2: 'keyboard', 3: 'mouse', 4: 'mouse', 5: 'mouse', 8: 'headset'}.get(t[0], 'other')
    return name, kind, feats


def parse_logi_battery(feats, reply_1004=None, reply_1000=None, reply_1001=None):
    """Réponses des fonctions batterie -> (pct, en_charge) ou None."""
    if reply_1004:      # UNIFIED_BATTERY.get_status : [%, niveau, état charge, alim externe]
        return reply_1004[0], reply_1004[2] in (1, 2, 3)
    if reply_1000:      # BATTERY_STATUS : [%, prochain niveau, état]
        return reply_1000[0], reply_1000[2] in (1, 2, 3, 4)
    if reply_1001:      # BATTERY_VOLTAGE : tension mV (gros-boutiste) ; LiPo ~3,5 V vide -> 4,1 V plein
        mv = (reply_1001[0] << 8) | reply_1001[1]
        return round(min(max((mv - 3500) / 6, 0), 100)), bool(reply_1001[2] & 0x80)
    return None


def read_logitech():
    out = []
    for d in hid.enumerate(LOGI):
        if d['usage_page'] != 0xFF00 or d['usage'] != 0x0002:   # interface HID++ longue
            continue
        h = hid.device()
        try:
            h.open_path(d['path'])
            for idx in (0xFF, 1, 2, 3, 4, 5, 6):
                key = (d['path'], idx)
                if key not in _logi_cache or (_logi_cache[key] is None and time.time() % 60 < 5):   # réessaie les index vides ~1 fois/min
                    _logi_cache[key] = _logi_identify(h, idx)
                info = _logi_cache[key]
                if not info:
                    continue
                name, kind, f = info
                b = parse_logi_battery(f,
                                       _hidpp(h, idx, f[0x1004], 1) if f[0x1004] else None,
                                       _hidpp(h, idx, f[0x1000], 0) if f[0x1000] and not f[0x1004] else None,
                                       _hidpp(h, idx, f[0x1001], 0) if f[0x1001] and not (f[0x1004] or f[0x1000]) else None)
                if b:
                    out.append(dev(f'logi:{name}:{idx}', kind, name, 'Sans fil', b[0], b[1]))
        except OSError:
            pass
        finally:
            h.close()
    return out


# ---------------------------------------------------------------- tout
SOURCES = [read_playstation, read_hyperx, read_xbox, read_logitech, read_bluetooth]
_slow = {'t': 0, 'bt': []}


def scan():
    out = []
    for src in SOURCES:
        if src is read_bluetooth:                       # Windows met cette valeur à jour lentement : 1 lecture / 30 s suffit
            if time.time() - _slow['t'] > 30:
                _slow['t'] = time.time()
                try:
                    _slow['bt'] = src()
                except Exception:
                    LOG.append(traceback.format_exc())
            res = _slow['bt']
        else:
            try:
                res = src()
            except Exception:
                LOG.append(traceback.format_exc())
                res = []
        out += res
    del LOG[:-20]
    if any(d['type'] == 'xbox' for d in out):            # manette Xbox vue en XInput : pas de doublon Bluetooth
        out = [d for d in out if not (d['k'].startswith('bt:') and d['type'] == 'xbox')]
    return out


def self_test():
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
    assert parse_logi_battery({}, reply_1001=bytes([0x0F, 0xA0, 0x00])) == (83, False)   # 4000 mV
    assert bt_type('WH-1000XM4 Hands-Free', None) == 'headset'
    assert bt_type('MX Master 3', None) == 'mouse'
    assert bt_type('Truc', 0x240404) == 'headset'          # classe audio
    assert bt_type('Truc', 0x000580) == 'mouse'            # périphérique pointeur
    assert SUFFIXES.sub('', 'WH-1000XM4 Hands-Free AG') == 'WH-1000XM4'
    assert isinstance(scan(), list)                        # aucune source ne fait planter le scan
    print('devices ok')


if __name__ == '__main__':
    self_test()
    for d in scan():
        print(d)
    print('\n'.join(LOG))
