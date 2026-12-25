"""Souris, claviers et casques « de niche » lus directement sur leur dongle.
Chaque famille : match(d) sur hid.enumerate(), query(h, pid) -> (pct, en charge) | OFF (appareil éteint / en veille) | None.
Une réponse n'est acceptée que si elle correspond exactement à la requête (écho, somme de contrôle)."""
import time
import rules

OFF = rules.OFF


def _drain(h):
    for _ in range(32):
        if not h.read(128, 1):                               # 1 ms : read(…, 0) attend indéfiniment avec hidapi
            break


def _views(r):
    """Réponse telle quelle, et sans l'octet 0 de tête (rapports non numérotés selon l'API qui lit)."""
    r = list(r or [])
    return [r, r[1:]] if r and r[0] == 0 else [r]


def _xfer(h, out, check, tries=8, timeout=100):
    """Écrit un rapport de sortie et renvoie la première réponse r telle que check(r) ; None sinon."""
    _drain(h)
    h.write(bytes(out))
    for _ in range(tries):
        for r in _views(h.read(128, timeout)):
            if len(r) > 1 and check(r):
                return r
    return None


def _feat(h, out, length, delay=.12):
    h.send_feature_report(bytes(out))
    time.sleep(delay)
    return list(h.get_feature_report(out[0], length) or [])


# ---------------------------------------------------------------- Glorious, Lamzu, WLMouse, Hitscan (rapport feature 0x83)
G83_VIDS = {0x258A: {0x2022, 0x2023, 0x2024, 0x2025, 0x2033, 0x2034, 0x2036, 0x201A, 0x2011, 0x2012, 0x2013, 0x2014},
            0x373E: None, 0x37B0: None, 0x36A7: None, 0x3770: {0x0136, 0x0194}}   # None : tous les modèles de la marque
G83_CABLE = {0x2011, 0x2012, 0x2013, 0x2014, 0x201A, 0xA879, 0xA884, 0xA861, 0xA869, 0xA871, 0x0136, 0x0194}


def parse_83(r):
    if len(r) >= 9 and r[4] == 0x02 and r[6] == 0x83:
        st, chg, pct = r[1], r[7], r[8]
    elif len(r) >= 8 and r[3] == 0x02 and r[5] == 0x83:      # variante Lamzu, sans octet de report id
        st, chg, pct = r[0], r[6], r[7]
    else:
        return None
    if st == 0xA0:
        return 'wake'
    if st in (0xA1, 0xA2) and 0 < pct <= 100:
        return pct, chg == 1
    return OFF if st & 0xF0 == 0xA0 else None                # A4 = en veille ; pourcentage 0 = souris pas reliée


def q_83(h, pid):
    req = [0] * 65
    req[3], req[4], req[6] = 0x02, 0x02, 0x83
    for _ in range(2):
        b = parse_83(_feat(h, req, 65))
        if b != 'wake':
            break
        time.sleep(.4)
    if b == 'wake':
        return None
    return (b[0], True) if isinstance(b, tuple) and pid in G83_CABLE else b


# ---------------------------------------------------------------- souris HyperX Pulsefire
HX_HASTE, HX_DART = {0x028E, 0x048E}, {0x16E1}
HX_HASTE2 = {0x0F98, 0x0D97, 0x0AB5, 0x0DA0}


def parse_hx(r, pid):
    if pid in HX_HASTE2:                                     # réponse 51 02 <pct> <charge>
        if r[0] == 0x51 and r[1] == 0x02 and len(r) > 3:
            return (r[2], r[3] in (1, 2)) if 0 < r[2] <= 100 else OFF
        return None
    if r[0] != 0x51 or len(r) < 6:
        return None
    if pid in HX_DART:                                       # 51 00 00 03 <pct> <1 = en charge>, sinon en veille
        return (r[4], r[5] == 1) if r[1:4] == [0, 0, 3] and 0 < r[4] <= 100 else OFF
    return (r[4], r[5] in (1, 2)) if 0 < r[4] <= 100 else OFF


def q_hx(h, pid):
    out = [0x50, 0x02] if pid in HX_HASTE2 else [0x00, 0x51]
    r = _xfer(h, out, lambda r: parse_hx(r, pid) is not None)
    return parse_hx(r, pid) if r else None


# ---------------------------------------------------------------- Kysona / Compx 17 octets (Redragon, VXE R1, Attack Shark, Hitscan, Pulsar XS-1, G-Wolves, HECATE)
KYS_CABLE = {0xF55E, 0xF58C, 0xF58F, 0xF506, 0xFB43, 0x1272, 0x103F}
# VXE MAD R / MAD R+ (8K 1040, 1K 104D, câble 103F) et R1 SE (10C9) : même trame,
# mais pas de question « souris reliée » (commande 03) ; endormie = tension (octets 8-9) à zéro
VGN_DA = {0x1005, 0x101D, 0x102D, 0x1032, 0x1034, 0x1035, 0x1036, 0x1038, 0x1039,   # récepteurs VGN / VXE (391D), même trame
          0x1A05, 0x1A1A, 0x1A2F, 0x1A30, 0x1A31, 0x1A32, 0x1A33}
VXE = {0x1040: 'VXE MAD R', 0x104D: 'VXE MAD R', 0x103F: 'VXE MAD R', 0x10C9: 'VXE R1 SE'}


def kys_frame(cmd):
    f = [0] * 17
    f[0], f[1] = 0x08, cmd
    f[16] = (0x55 - sum(f[:16])) & 0xFF
    return f


def kys_ok(r, cmd):
    return len(r) >= 17 and r[0] == 0x08 and r[1] == cmd and r[16] == (0x55 - sum(r[:16])) & 0xFF


def q_kys(h, pid):
    online = None if pid in VXE else _xfer(h, kys_frame(0x03), lambda r: kys_ok(r, 0x03))
    if online is not None and online[6] == 0:
        return OFF                                           # dongle seul, souris pas reliée
    r = _xfer(h, kys_frame(0x04), lambda r: kys_ok(r, 0x04))
    if r is None:
        return OFF if online is not None else None           # reliée mais muette : en veille
    if pid in VXE and r[8] == r[9] == 0:
        return OFF                                           # endormie : pas de tension
    if r[6] > 100:
        return None
    return r[6], r[7] == 1 or pid in KYS_CABLE


# ---------------------------------------------------------------- ATK / VXE NearLink (373B:1216, câble 124C)
def nl_frame(cmd):
    f = [0] * 64
    f[0], f[2], f[3], f[5], f[6], f[7] = 0x08, 0x72, 0x02, 0x01, cmd, 0x01
    f[1] = sum(f[2:]) & 0xFF
    return f


def q_nearlink(h, pid):
    ok = lambda cmd: (lambda r: len(r) > 7 and r[0] == 0x08 and r[5] == cmd and r[2] != 0xFF)
    r = _xfer(h, nl_frame(0x07), ok(0x07))
    if r is None:
        return OFF                                           # récepteur muet : souris éteinte
    if not 0 < r[7] <= 100:
        return None
    c = _xfer(h, nl_frame(0x0F), ok(0x0F))
    return r[7], bool(c and c[7]) or pid == 0x124C


# ---------------------------------------------------------------- souris Keychron (Ultra-Link 8K, M5, M6, G6 HE, Nape Pro)
def q_keychron(h, pid):
    r = _xfer(h, [0xB3, 0x06], lambda r: len(r) > 20 and r[0] == 0xB4 and r[1] == 0x06)
    if r is None:
        return None
    return (r[20] & 0x7F, bool(r[20] & 0x80)) if r[20] & 0x7F <= 100 else None


# ---------------------------------------------------------------- claviers AULA F75 & co (récepteur Compx 3554:FA09)
AULA_QUERY = [0x13, 0x4A, 0x01, 0x00] + [0] * 15 + [0x5E]


def parse_aula(r):
    if r[:4] == [0x13, 0x4A, 0x01, 0x00] and len(r) > 5 and 0 < r[5] <= 100:
        return r[5], False
    if r[:6] == [0x13, 0x0A, 0x01, 0x00, 0x04, 0x05] and len(r) > 6 and 0 < r[6] <= 100:   # niveau poussé par le clavier
        return r[6], False
    return None


def q_aula(h, pid):
    r = _xfer(h, AULA_QUERY, lambda r: parse_aula(r) is not None)
    return parse_aula(r) if r else None


# ---------------------------------------------------------------- Finalmouse UltralightX / Starlight X
def q_finalmouse(h, pid):
    for rid in (0x04, 0x05):                                 # 0x05 : firmware 0x0303
        ok = lambda cmd, n: (lambda r: len(r) > 4 and r[0] == 0x05 and r[2] & 0x7F == cmd and r[3] == n and r[1] == n + 2)
        link = _xfer(h, [rid, 0x02, 0xA4], ok(0xA4, 1), tries=4)
        if link is None:
            continue
        if link[4] == 0:
            return OFF
        p = _xfer(h, [rid, 0x02, 0xA6], ok(0xA6, 3), tries=4)
        if p is None or p[4] > 100:
            return None
        c = _xfer(h, [rid, 0x02, 0xA5], ok(0xA5, 1), tries=4)
        return p[4], bool(c and c[4] == 1)
    return None


# ---------------------------------------------------------------- Darmoshark M3S Pro, WAIZOWL OGM (trame Nordic, somme = 0xA1)
def dm_frame():
    f = [0] * 65
    f[1], f[3], f[4] = 0x41, 0x81, 0x01
    f[64] = (0xA1 - sum(f[1:64])) & 0xFF
    return f


def q_darmoshark(h, pid):
    r = _xfer(h, dm_frame(), lambda r: len(r) > 6 and r[0] == 0x41 and r[2] == 0x8C and r[3] == 0x01)
    if r is None:
        return None
    return (r[6], False) if 0 < r[6] <= 100 else OFF


# ---------------------------------------------------------------- MCHOSE (souris V3 / K7, rapport 0x4D)
def mc_frame():
    f = [0] * 64
    f[0], f[1], f[2], f[4], f[5] = 0x4D, 0x01, 0x01, 0x00, 0x09
    x = 0
    for b in f[2:8]:
        x ^= b
    f[8] = x
    return f


def parse_mc(r):
    if len(r) < 9 or r[0] != 0x4D or r[4] != 0x00 or r[5] != 0x09:
        return None
    n, data = r[3], r[8:]
    if n < 14 or len(data) < 13 or data[10] == 0:
        return OFF                                           # pas de souris reliée au récepteur
    return (data[12], data[11] == 1) if data[12] <= 100 else None


def q_mchose(h, pid):
    r = _xfer(h, mc_frame(), lambda r: parse_mc(r) is not None)
    return parse_mc(r) if r else None


# ---------------------------------------------------------------- Pulsar X2 V3 / X3 / Feinmann (Sonix, feature 64 octets)
PULSAR_CABLE = {0x3402, 0x3406}


def ps_frame():
    f = [0] * 65
    f[2], f[3], f[4] = 0x08, 0x81, 0x01
    s = sum(f[1:63])
    f[63], f[64] = s & 0xFF, s >> 8
    return f


def q_pulsar(h, pid):
    h.send_feature_report(bytes(ps_frame()))
    for _ in range(10):
        time.sleep(.08)
        r = list(h.get_feature_report(0, 65) or [])
        if len(r) < 8 or r[2:5] != [0x08, 0x81, 0x01]:
            continue
        if r[1] == 0x02:                                     # réponse pas encore prête
            continue
        if r[1] == 0x05:
            return OFF
        if r[1] == 0x01 and r[7] <= 100:
            return r[7], pid in PULSAR_CABLE
        return None
    return None


# ---------------------------------------------------------------- ASUS ROG : souris et claviers (requête 12 01 clavier / 12 07 souris)
# pid : (nom, type, interface du canal sans numéro de rapport ou None = Omni seulement, -1 = toutes, octet batterie, multiplicateur)
# Sur le récepteur Omni / SpeedNova : collection col02 (clavier, rapport 02) ou col03 (souris, rapport 03) de l'interface 2.
_K, _M = 'keyboard', 'mouse'
ROG = {0x1A85: ('ROG Azoth', _K, 1, 6, 1), 0x1A83: ('ROG Azoth', _K, 1, 6, 1), 0x1C10: ('ROG Azoth 96 HE', _K, 1, 6, 1),
       0x1B42: ('ROG Azoth Extreme', _K, None, 6, 1), 0x1B3F: ('ROG Azoth Extreme', _K, 1, 6, 1),
       0x1CF1: ('ROG Azoth Extreme SE', _K, None, 6, 1), 0x1CEF: ('ROG Azoth Extreme SE', _K, 1, 6, 1),
       0x1C25: ('ROG Azoth X', _K, 1, 6, 1), 0x1C24: ('ROG Azoth X', _K, 1, 6, 1),
       0x193E: ('ROG Falchion', _K, 1, 11, 1), 0x193C: ('ROG Falchion', _K, 1, 11, 1), 0x1B04: ('ROG Falchion RX', _K, -1, 11, 1),
       0x1B06: ('ROG Falchion RX Low Profile', _K, None, 11, 1),
       0x1AB0: ('ROG Strix Scope II 96', _K, None, 6, 1), 0x1AAE: ('ROG Strix Scope II 96', _K, 1, 6, 1),
       0x1B7A: ('ROG Strix Scope II 96 RX', _K, None, 6, 1), 0x1B78: ('ROG Strix Scope II 96 RX', _K, 1, 6, 1),
       0x1A07: ('ROG Strix Scope RX TKL', _K, -1, 6, 1),
       0x18E5: ('ROG Chakram', _M, 0, 5, 25), 0x18E3: ('ROG Chakram', _M, 0, 5, 25), 0x1A1A: ('ROG Chakram X', _M, 0, 5, 1),
       0x1A18: ('ROG Chakram X', _M, 0, 5, 1), 0x18A0: ('ROG Gladius II Wireless', _M, 2, 5, 25),
       0x197F: ('ROG Gladius III Wireless', _M, 0, 5, 1), 0x197D: ('ROG Gladius III Wireless', _M, 0, 5, 1),
       0x1A72: ('ROG Gladius III Aimpoint', _M, 0, 5, 1), 0x1A70: ('ROG Gladius III Aimpoint', _M, 0, 5, 1),
       0x1B0C: ('ROG Gladius III Aimpoint EVA-02', _M, 0, 5, 1), 0x1B0A: ('ROG Gladius III Aimpoint EVA-02', _M, 0, 5, 1),
       0x1A94: ('ROG Harpe Ace Aim Lab Edition', _M, 0, 5, 1), 0x1A92: ('ROG Harpe Ace Aim Lab Edition', _M, 0, 5, 1),
       0x1B68: ('ROG Harpe Ace Extreme', _M, None, 5, 1), 0x1B69: ('ROG Harpe Ace Extreme', _M, None, 5, 1),
       0x1B67: ('ROG Harpe Ace Extreme', _M, 0, 5, 1), 0x1B65: ('ROG Harpe Ace Mini', _M, None, 5, 1),
       0x1B63: ('ROG Harpe Ace Mini', _M, 0, 5, 1), 0x1AD0: ('ROG Harpe II Ace', _M, None, 5, 1), 0x1C69: ('ROG Harpe II Ace', _M, 0, 5, 1),
       0x1960: ('ROG Keris Wireless', _M, 0, 5, 25), 0x195E: ('ROG Keris Wireless', _M, 0, 5, 25),
       0x1A59: ('ROG Keris Wireless EVA Edition', _M, 0, 5, 25), 0x1A57: ('ROG Keris Wireless EVA Edition', _M, 0, 5, 25),
       0x1A68: ('ROG Keris Wireless Aimpoint', _M, 0, 5, 1), 0x1A6A: ('ROG Keris Wireless Aimpoint', _M, None, 5, 1),
       0x1A66: ('ROG Keris Wireless Aimpoint', _M, 0, 5, 1), 0x1B1A: ('ROG Keris II Ace', _M, None, 5, 1),
       0x1B18: ('ROG Keris II Ace', _M, None, 5, 1), 0x1B16: ('ROG Keris II Ace', _M, 0, 5, 1),
       0x1C0E: ('ROG Keris II Origin', _M, None, 5, 1), 0x1C0C: ('ROG Keris II Origin', _M, 0, 5, 1),
       0x1D4E: ('ROG Keris II Origin', _M, None, 5, 1), 0x1D4C: ('ROG Keris II Origin', _M, 0, 5, 1),
       0x1908: ('ROG Pugio II', _M, 0, 5, 25), 0x1906: ('ROG Pugio II', _M, 0, 5, 25), 0x1979: ('ROG Spatha X', _M, 0, 5, 1),
       0x1977: ('ROG Spatha X', _M, 0, 5, 1), 0x18B4: ('ROG Strix Carry', _M, 1, 7, 25),
       0x1949: ('ROG Strix Impact II Wireless', _M, 0, 5, 25), 0x1947: ('ROG Strix Impact II Wireless', _M, 0, 5, 25),
       0x1AD7: ('ROG Strix Impact III Wireless', _M, None, 5, 1)}
_rog_awake = set()


def q_rog(h, pid):
    name, kind, iface, off, scale = ROG[pid]
    d, kb = h.d, kind == _K
    rid = 2 if kb else 3
    if not (d['interface_number'] == 2 and (b'col02' if kb else b'col03') in bytes(d['path']).lower()):
        if iface is None or iface >= 0 and d['interface_number'] != iface:
            return None
        rid = 0
    sub = 1 if kb else 7
    norm = lambda x: list(x) if rid else [0] + list(x)       # les octets comptent le numéro de rapport
    ok = lambda x: len(x) >= 12 and x[1:3] in ([0xFF, 0xAA], [0x12, sub])
    x = _xfer(h, [rid, 0x12, sub], lambda y: ok(norm(y)))
    if x is None:
        return None
    x = norm(x)
    if x[1:3] == [0xFF, 0xAA]:                               # endormi ; un canal de récepteur répond pareil quand rien n'est appairé
        return OFF if not rid or pid in _rog_awake else None
    if rid:
        _rog_awake.add(pid)
    if kb:
        return (x[off], x[9] == 1) if x[off] <= 100 else None
    v = x[off] * scale
    return (v, x[10] != 0) if 0 < v <= 100 else OFF


# ASUS ROG Pelta / Delta II (casques) et Cetra Open (écouteurs) : rapport CC, interface 3
ROG_HS = {0x1B84: ('ROG Pelta', 'headset'), 0x1AFA: ('ROG Delta II', 'headset'), 0x1CAC: ('ROG Cetra Open Wireless', 'earbuds')}


def _rog_hs_ask(h, cmd):
    asleep = lambda x: x[1:3] == [0xFF, 0xAA] or x[5:7] == [0xFF, 0xAA]
    x = _xfer(h, [0xCC, 0x12, cmd], lambda x: len(x) >= 8 and x[0] == 0xCC and (asleep(x) or x[1] == 0x12 and x[2] == cmd), tries=12)
    return OFF if x and asleep(x) else x


def q_rog_hs(h, pid):
    x = _rog_hs_ask(h, 0x12 if pid == 0x1CAC else 0x07)
    if x in (None, OFF):
        return x
    if pid == 0x1CAC:                                        # gauche, droite : le plus bas des deux
        lv = [v for v in x[5:7] if 0 < v <= 100]
        return (min(lv), False) if lv else OFF
    if x[6] > 100:
        return OFF                                           # FE : niveau pas encore connu
    c = _rog_hs_ask(h, 0x08)
    return x[6], isinstance(c, list) and c[5] == 1


# ---------------------------------------------------------------- MSI : VERSA 300 ELITE, Clutch GM31 (0F 20, octet 14 = % + bit 7 en charge)
MSI = {0x9E22: (0xFF0D, 0xB0), 0x0D3C: (0xFF00, 1), 0x0D3B: (0xFF00, 1)}


def q_msi(h, pid):
    x = _xfer(h, [0, 0x0F, 0x20], lambda x: len(x) >= 15 and x[:2] == [0x0F, 0x20], tries=10)
    if x is None or x[14] & 0x7F > 100:
        return None
    pct, chg = x[14] & 0x7F, bool(x[14] & 0x80)
    return OFF if pct == 0 and not chg else (pct, chg or pid == 0x0D3B)


# ---------------------------------------------------------------- BenQ ZOWIE EC-CW (A5 03 -> tension, %)
def zowie_pct(mv):
    pts = [(4200, 100), (4000, 75), (3890, 50), (3760, 25), (3680, 10), (3500, 0)]
    if mv >= pts[0][0]:
        return 100
    for (v1, p1), (v2, p2) in zip(pts, pts[1:]):
        if mv >= v2:
            return round(p2 + (p1 - p2) * (mv - v2) / (v1 - v2))
    return 0


def q_zowie(h, pid):
    mv = lambda x: x[0] | x[1] << 8
    x = _xfer(h, [0, 0xA5, 0x03], lambda x: len(x) >= 3 and (mv(x) == 0 or 3000 <= mv(x) <= 4500), tries=10)
    if x is None:
        return None
    if mv(x) == 0:
        return OFF                                           # souris pas reliée
    return (x[2] if 0 < x[2] <= 100 else zowie_pct(mv(x))), pid == 0x8005


# ---------------------------------------------------------------- VAXEE (rapport feature 0E : A5 <commande> 01 01 ; batterie 0-20)
def _vaxee_get(h, cmd):
    for _ in range(2):
        x = _feat(h, [0x0E, 0xA5, cmd, 1, 1] + [0] * 59, 64, .1)
        if len(x) >= 6 and x[:3] == [0x0E, 0xA5, cmd] and x[4] == 1:
            return x[5]
    return None


def q_vaxee(h, pid):
    b = _vaxee_get(h, 0x0B)
    if b is None or b > 20:
        return None
    return b * 5, bool(_vaxee_get(h, 0x10))


# ---------------------------------------------------------------- Ninjutso Sora V2 (feature 05 15) et Ten / Ten Air (feature 06)
def q_sora(h, pid):
    res = None
    for i in range(4):
        if i:
            time.sleep(.09)
        x = _feat(h, [5, 0x15, 0, 0, 1] + [0] * 27, 64, .015)
        if len(x) < 13 or x[:2] != [5, 0x15] or x[9] > 100:
            continue
        if pid == 0xAE11 or x[12]:                           # câble, ou souris reliée au récepteur
            return x[9] or 100, x[10] != 0                   # 0 = pleine
        res = OFF
    return res


def _ten_get(h, cmd):
    h.send_feature_report(bytes([6, cmd, 0, 0, 1] + [0] * 11))
    for _ in range(3):
        time.sleep(.03)
        x = list(h.get_feature_report(6, 16) or [])
        if len(x) >= 9 and x[:2] == [6, cmd]:
            return x[8]
    return None


def q_ten(h, pid):
    on = _ten_get(h, 0x13)
    if on is None:
        return None
    if on != 1:
        return OFF
    pct = _ten_get(h, 0x12)
    return (pct, bool(_ten_get(h, 0x11))) if pct is not None and pct <= 100 else None


# ---------------------------------------------------------------- Endgame Gear OP1w 4k / XM2w 4k (dongle 4K, feature A1)
EG_NAMES = {0x1972: 'Endgame Gear OP1w 4k', 0x1984: 'Endgame Gear OP1w 4k v2', 0x1968: 'Endgame Gear XM2w 4k', 0x1982: 'Endgame Gear XM2w 4k v2'}


def _eg(h, cmd, target):
    h.send_feature_report(bytes([0xA1, cmd, target] + [0] * 61))
    for i in range(3):
        time.sleep(.15 + i * .1)
        x = list(h.get_feature_report(0xA1, 64) or [])
        if len(x) < 20 or x[0] != 0xA1:
            return None, x
        if x[1] != 3:                                        # 03 = occupé, relire
            return x[1], x
    return 3, x


def q_endgame(h, pid):
    st, x = _eg(h, 0xB4, 0)
    if st != 1:                                              # après un échec le dongle attend une sonde 0F
        if _eg(h, 0x0F, 0x0F)[0] != 1:
            _eg(h, 0x0F, 1)
        st, x = _eg(h, 0xB4, 0)
    if st in (0x08, 0x11):
        return OFF
    if st != 1 or x[16] > 100:
        return None
    st, i = _eg(h, 0x0E, 0)
    name = EG_NAMES.get(i[18] | i[19] << 8) if st == 1 and i[16:18] == [0x67, 0x33] else None
    return [('', name or 'Endgame Gear 4k', 'mouse', (x[16], False))]


# ---------------------------------------------------------------- NZXT Lift Elite (4E 02 81 00 B0 -> 4E 02 97, % octets 17-18)
def q_nzxt(h, pid):
    x = _xfer(h, [0, 0x4E, 0x02, 0x81, 0x00, 0xB0], lambda x: len(x) >= 27 and x[:3] == [0x4E, 0x02, 0x97], tries=10, timeout=150)
    if x is None:
        return None                                          # souris éteinte, ou NZXT CAM garde le dongle
    pct = x[17] | x[18] << 8
    return (pct, bool(x[22] & 1)) if pct <= 100 else None


# ---------------------------------------------------------------- Cooler Master MM712 / MM731 (46 81 -> 47 81 <modèle> ... % octet 10)
def q_coolermaster(h, pid):
    x = _xfer(h, [0, 0x46, 0x81, 0], lambda x: len(x) >= 13 and x[:2] == [0x47, 0x81])
    if x is None:
        return None
    name = ('Cooler Master MM712' if pid == 0x0169 or pid == 0x01B7 and x[2] == 0x50 else
            'Cooler Master MM731' if pid == 0x0167 or pid == 0x01B7 and x[2] == 0x70 else 'Cooler Master wireless mouse')
    return [('', name, 'mouse', (x[10], x[11] != 0) if 0 < x[10] <= 100 else OFF)]


# ---------------------------------------------------------------- récepteurs Rongyuan (Attack Shark, Ajazz, MonsGeek, Akko...) : clavier + souris
RONGYUAN = {(k >> 16, k & 0xFFFF) for k in (
    0x0DB0197E, 0x0DB08E9A, 0x145F0376, 0x145F038D, 0x14A5C045, 0x25AA2008, 0x25AA4008, 0x25AA4018, 0x31514011,
    0x31514014, 0x31514017, 0x31514021, 0x31514027, 0x3151402D, 0x31514038, 0x31515006, 0x31515007, 0x31515008,
    0x31515020, 0x31515026, 0x3151502B, 0x31515031, 0x31515037, 0x31515038, 0x3151503D, 0x3151503F, 0x31515040,
    0x31515042, 0x31515045, 0x3151504B, 0x3151504E, 0x31515050, 0x31515052, 0x31515055, 0x3151505A, 0x342DE3E0,
    0x342DE3E1, 0x342DE3E2, 0x342DE3E6, 0x342DE3E7, 0x342DE3E8, 0x342DE3F5, 0x342DE3F6, 0x342DE3F7, 0x342DE3FB,
    0x342DE3FC, 0x342DE3FD, 0x347AA302, 0x347AA305, 0x374AA205, 0x374AA217, 0x374AA220, 0x374AA223, 0x374AA226,
    0x374AA229, 0x374AA234, 0x374AA237, 0x374AA251, 0x374AA263, 0x374AA268, 0x374AA311, 0x374AA314, 0x374AA319,
    0x374AA322, 0x374AA329, 0x374AA355, 0x379A1804, 0x379A1807, 0x38A90002, 0x38EE0000, 0x38EE0002, 0x38EE0039,
    0x391D1A04, 0x391D1A08, 0x391D1A0E, 0x391D1A13, 0x391D1A25, 0x391D1A2B, 0x391D1A34, 0x391D2017, 0x391D2A05)}
RY_WORDS = {'2.4G', '2.4GHZ', '8K', '4K', '2K', '1K', 'RECEIVER', 'WIRELESS', 'DONGLE', 'USB', 'KEYBOARD', 'MOUSE'}


def q_rongyuan(h, pid):
    """[00 F7] -> [00][ok][% clavier][% souris][clavier absent][souris absente]"""
    for i in range(3):
        if i:
            time.sleep(.1)
        x = _feat(h, [0, 0xF7] + [0] * 63, 65, .02)
        if len(x) >= 7 and any(x[2:7]):
            break
    else:
        return None
    vid, prod = h.d['vendor_id'], (h.d.get('product_string') or '').strip()
    brand = ' '.join(w for w in prod.split() if w.upper() not in RY_WORDS)
    generic = not prod or 'Receiver' in prod or '2.4G' in prod
    out = []
    for sub, kind, lvl, gone in (('kb', 'keyboard', x[2], x[4]), ('ms', 'mouse', x[3], x[5])):
        if gone:
            continue
        if vid == 0x3151 and pid == 0x402D and kind == 'mouse' and 'ATTACK SHARK' in (brand.upper() or 'ATTACK SHARK'):
            name = 'Attack Shark R3'
        elif vid == 0x3151 and pid == 0x5038 and kind == 'keyboard':
            name = 'MonsGeek keyboard'
        elif generic:
            name = f'{brand} wireless {kind}' if brand else f'Wireless {kind}'
        else:
            name = prod
        out.append((sub, name, kind, (lvl, False) if 0 < lvl <= 100 else OFF))
    return out


# ---------------------------------------------------------------- dongles « 55 65 01 » : MCHOSE V9 Turbo / V9 PRO (BLK), casque VGN OMNISOUND
B55 = {(0x3837, 0x600A), (0x3837, 0x6009), (0x3837, 0x600D), (0x291D, 0x385D), (0x372E, 0x10BB)}
B55_STATE = {2: False, 3: True, 4: True}                     # décharge, en charge, pleine ; 0x1A = éteint / en veille


def parse_55(r, pid):
    if r[:2] == [0x55, 0x0A] or r[:2] == [0x55, 0x65] and len(r) > 3 and r[3] == 0x1A and pid != 0x10BB:
        return OFF
    if pid == 0x10BB:                                        # OMNISOUND : pas d'octet d'état, réponse parfois sans numéro
        v = r[2] if r[:2] == [0x55, 0x65] and len(r) > 2 else r[1] if r[0] == 0x65 else None
        return (v, False) if v is not None and v <= 100 else None
    if r[:2] == [0x55, 0x65] and len(r) > 3 and r[3] in B55_STATE and r[2] <= 100:
        return r[2], B55_STATE[r[3]]
    return None


def q_55(h, pid):
    r = _xfer(h, [0x55, 0x65, 0x01], lambda r: parse_55(r, pid) is not None)   # hidapi complète le rapport à sa taille
    return parse_55(r, pid) if r else None


# ---------------------------------------------------------------- Flydigi Vader 5 Pro (2401, rapport 0) / Apex 5 (2501, rapport 3)
FLYDIGI = {0x2401: 0x00, 0x2501: 0x03}


def parse_fd(r):
    if r and r[0] in (0x03, 0x04) and r[1:3] == [0x5A, 0xA5]:
        r = r[1:]
    if r[:3] != [0x5A, 0xA5, 0x01] or len(r) < 12:
        return None
    lvl, st = r[11] & 0x0F, r[11] >> 4                       # niveau 0-5 ; état 0 décharge, 1 en charge, 2 pleine
    return (100 if st == 2 else lvl * 20, st > 0) if st <= 2 and lvl <= 5 else None


def q_flydigi(h, pid):
    r = _xfer(h, [FLYDIGI[pid], 0x5A, 0xA5, 0x01, 0x02, 0x00], lambda r: parse_fd(r) is not None)
    return parse_fd(r) if r else None


# ---------------------------------------------------------------- GameSir Super Nova / NovaPro, Tarantula Pro (rapport 07 -> 06)
def parse_gs(r):
    if len(r) > 13 and r[0] == 0x06 and r[2:4] == [0x0A, 0x01] and r[1] >= 14:
        return (None, True) if r[13] == 0xFF else (min(r[13], 100), False)   # 0xFF : en charge, niveau non donné
    return None


def q_gamesir(h, pid):
    r = _xfer(h, [0x07, 0x03, 0x0A, 0x01] + [0] * 28, lambda r: parse_gs(r) is not None)
    return parse_gs(r) if r else None


# ---------------------------------------------------------------- table : (famille, type, test sur l'entrée hid.enumerate, requête)
vp = lambda d: (d['vendor_id'], d['product_id'])
NAMES = {**{(0x373B, p): (n, 'mouse') for p, n in VXE.items()}, **{(0x0B05, p): v[:2] for p, v in ROG.items()},
         **{(0x0B05, p): v for p, v in ROG_HS.items()},
         (0x0DB0, 0x9E22): ('MSI VERSA 300 ELITE WIRELESS', 'mouse'), (0x0DB0, 0x0D3C): ('MSI Clutch GM31 Lightweight Wireless', 'mouse'),
         (0x0DB0, 0x0D3B): ('MSI Clutch GM31 Lightweight Wireless', 'mouse'), (0x04A5, 0x8005): ('ZOWIE EC-CW', 'mouse'),
         (0x04A5, 0x8006): ('ZOWIE EC-CW', 'mouse'), (0x3057, 0x1002): ('VAXEE wireless mouse', 'mouse'),
         (0x3057, 0x2002): ('VAXEE 8K Wireless', 'mouse'), (0x3057, 0x1011): ('ZYGEN NP-01S V2 Wireless', 'mouse'),
         (0x1915, 0xAE1C): ('Ninjutso Sora V2', 'mouse'), (0x1915, 0xAE11): ('Ninjutso Sora V2', 'mouse'),
         (0x1E71, 0x2101): ('NZXT Lift Elite', 'mouse'), (0x1E71, 0x2129): ('NZXT Lift Elite', 'mouse'),
         (0x3837, 0x600A): ('MCHOSE V9 Turbo+', 'mouse'), (0x3837, 0x6009): ('MCHOSE V9 Turbo', 'mouse'),
         (0x3837, 0x600D): ('MCHOSE V9 Turbo', 'mouse'), (0x291D, 0x385D): ('MCHOSE V9 PRO', 'mouse'),
         (0x372E, 0x10BB): ('VGN OMNISOUND', 'headset'), (0x37D7, 0x2401): ('Flydigi Vader 5 Pro', 'xbox'),
         (0x37D7, 0x2501): ('Flydigi Apex 5', 'xbox'), (0x3537, 0x103E): ('GameSir Super Nova', 'xbox'),
         (0x3537, 0x100E): ('GameSir Super Nova', 'xbox'), (0x3537, 0x1050): ('GameSir Tarantula Pro', 'xbox')}
vendor = lambda d: d['usage_page'] >= 0xFF00
FAMILIES = [
    ('glorious', 'mouse', lambda d: d['vendor_id'] in G83_VIDS and (G83_VIDS[d['vendor_id']] is None or d['product_id'] in G83_VIDS[d['vendor_id']])
                                    and vendor(d), q_83),
    ('hyperx', 'mouse', lambda d: (d['vendor_id'] == 0x03F0 and d['product_id'] in HX_HASTE | HX_HASTE2
                                   or vp(d) == (0x0951, 0x16E1)) and d['usage_page'] == 0xFF00, q_hx),
    ('kysona', 'mouse', lambda d: ((d['vendor_id'] in (0x3554, 0x35BB, 0x33E4) and d['product_id'] != 0xFA09)
                                   or vp(d) in {(0x3710, 0x5406), (0x3770, 0x0200), (0x373B, 0x1085), (0x373B, 0x1272)}
                                   or d['vendor_id'] == 0x391D and d['product_id'] in VGN_DA
                                   or d['vendor_id'] == 0x373B and d['product_id'] in VXE) and vendor(d), q_kys),
    ('nearlink', 'mouse', lambda d: vp(d) in {(0x373B, 0x1216), (0x373B, 0x124C)} and d['usage_page'] == 0xFF05, q_nearlink),
    ('keychron', 'mouse', lambda d: d['vendor_id'] == 0x3434 and d['product_id'] in {0xD028, 0xD05A, 0xD048, 0xD049, 0xD09D, 0xD026}
                                    and d['usage_page'] == 0xFFC1, q_keychron),
    ('aula', 'keyboard', lambda d: vp(d) == (0x3554, 0xFA09) and d['usage_page'] == 0xFF02, q_aula),
    ('finalmouse', 'mouse', lambda d: d['vendor_id'] == 0x361D and d['product_id'] in {0x0100, 0x0300, 0x0301} and d['usage_page'] == 0xFF00, q_finalmouse),
    ('darmoshark', 'mouse', lambda d: vp(d) in {(0x1915, 0x0723), (0x1915, 0x0727)} and d['usage_page'] == 0xFF0A, q_darmoshark),
    ('mchose', 'mouse', lambda d: d['vendor_id'] == 0x3837 and d['product_id'] in {0x1014, 0x1016, 0x1018, 0x102C, 0x102D, 0x4028}
                                  and d['usage_page'] in (0xFF01, 0xFF0B), q_mchose),
    ('pulsar', 'mouse', lambda d: d['vendor_id'] == 0x3710 and d['product_id'] in {0x3402, 0x3406, 0x5402, 0x5403, 0x5404} and vendor(d), q_pulsar),
    ('rog', 'mouse', lambda d: d['vendor_id'] == 0x0B05 and d['product_id'] in ROG and vendor(d), q_rog),
    ('rog', 'headset', lambda d: d['vendor_id'] == 0x0B05 and d['product_id'] in ROG_HS and d['interface_number'] == 3
                                 and (d['usage_page'], d['usage']) == (0xFF00, 1), q_rog_hs),
    ('msi', 'mouse', lambda d: d['vendor_id'] == 0x0DB0 and d['product_id'] in MSI and d['interface_number'] == 1
                               and (d['usage_page'], d['usage']) == MSI[d['product_id']], q_msi),
    ('zowie', 'mouse', lambda d: vp(d) in {(0x04A5, 0x8005), (0x04A5, 0x8006)} and (vendor(d) or d['usage_page'] == 0x00FF), q_zowie),
    ('vaxee', 'mouse', lambda d: vp(d) in {(0x3057, 0x1002), (0x3057, 0x2002), (0x3057, 0x1011)} and (d['usage_page'], d['usage']) == (0xFF05, 1), q_vaxee),
    ('ninjutso', 'mouse', lambda d: vp(d) in {(0x1915, 0xAE1C), (0x1915, 0xAE11)} and (d['usage_page'], d['usage']) == (0xFFA0, 1), q_sora),
    ('ninjutso', 'mouse', lambda d: vp(d) in {(0x093A, 0xEB01), (0x093A, 0xE020)} and (d['usage_page'], d['usage']) == (0xFF01, 1), q_ten),
    ('endgame', 'mouse', lambda d: vp(d) == (0x3367, 0x1970) and (d['usage_page'], d['usage']) == (0xFF01, 2), q_endgame),
    ('nzxt', 'mouse', lambda d: vp(d) in {(0x1E71, 0x2101), (0x1E71, 0x2129)} and (d['usage_page'], d['usage']) == (0xFFCA, 1), q_nzxt),
    ('coolermaster', 'mouse', lambda d: vp(d) in {(0x2516, 0x01B7), (0x2516, 0x0169), (0x2516, 0x0167)} and d['interface_number'] == 3
                                        and d['usage_page'] == 0xFF0A, q_coolermaster),
    ('b55', 'mouse', lambda d: vp(d) in B55 and (d['usage_page'], d['usage']) in {(0xFF90, 1), (0xFF82, 1), (0x000C, 1)}, q_55),
    ('flydigi', 'xbox', lambda d: d['vendor_id'] == 0x37D7 and d['product_id'] in FLYDIGI and (d['usage_page'], d['usage']) == (0xFFA0, 1), q_flydigi),
    ('gamesir', 'xbox', lambda d: vp(d) in {(0x3537, 0x103E), (0x3537, 0x100E), (0x3537, 0x1050)} and d['usage_page'] == 0xFFA0, q_gamesir),
    ('rongyuan', 'mouse', lambda d: vp(d) in RONGYUAN and d['interface_number'] == 2 and (d['usage_page'], d['usage']) == (0xFFFF, 2), q_rongyuan),
    ('rules', 'other', lambda d: vp(d) in rules.DEVICES and bool(rules.variants(d)), rules.query),   # rules.json, en dernier
]


def scan(hid, log):
    """[(vid, pid, nom, type, pct|None, en charge, connecté, sous-clé)] pour chaque appareil reconnu d'une des familles."""
    groups = {}
    for d in hid.enumerate():
        for fam in FAMILIES:
            if fam[2](d):
                groups.setdefault(vp(d), (d, fam, []))[2].append(d)
                break
    out = []
    for (vid, pid), (d, (fam, kind, _, query), ents) in groups.items():
        res = None
        for e in ents:                                       # plusieurs collections possibles : la première qui répond
            h = hid.device()
            try:
                h.open_path(e['path'])
                h.d = e
                res = query(h, pid)
            except (OSError, ValueError, IndexError):
                log(f'{fam} {vid:04x}:{pid:04x}')
                res = None
            finally:
                h.close()
            if res is not None:
                break
        if res is None:
            continue
        if not isinstance(res, list):                        # un seul appareil : nom et type du modèle connu, sinon du récepteur
            name, kd = NAMES.get((vid, pid), ((d['product_string'] or '').strip() or f'{fam.title()} {vid:04x}:{pid:04x}', kind))
            res = [('', name, kd, res)]
        for sub, name, kd, b in res:
            on = b != OFF
            item = (vid, pid, name, kd, b[0] if on else None, b[1] if on else False, on, sub)
            twin = next((i for i, o in enumerate(out) if o[0] == vid and o[2] == name and o[7] == sub), None)
            if twin is None:
                out.append(item)
            else:                                            # même modèle en câble et sur son dongle : une seule ligne
                o = out[twin]
                best = item if item[4] is not None and o[4] is None else o
                out[twin] = best[:5] + (o[5] or item[5], o[6] or item[6]) + best[7:]
    return out


class Fake:
    """Faux appareil HID pour les tests : reply(données envoyées) -> liste de réponses."""
    def __init__(self, reply):
        self.reply, self.queue, self.feature = reply, [], []

    def write(self, b):
        self.queue += self.reply(list(b))

    def read(self, n, t):
        assert t > 0, 'read(n, 0) waits forever with hidapi: it froze every vendor mouse (0.3.4)'
        return self.queue.pop(0) if self.queue else []

    def send_feature_report(self, b):
        self.feature = self.reply(list(b))

    def get_feature_report(self, rid, n):
        return self.feature.pop(0) if self.feature else []


def self_test():
    rules.self_test()
    assert not any(f[2](dict(vendor_id=v, product_id=p, usage_page=up, usage=u, interface_number=i, path=b''))
                   for v, p in rules.DEVICES for f in FAMILIES[:-1] for up in (0xFF00, 0xFF01, 0xFF02, 0xFF05, 0xFF0A, 0xFFA0, 0xFFFF) for u in (1, 2) for i in range(4))   # pas deux lecteurs pour un appareil
    # Glorious / Lamzu : réveil puis réponse ; veille ; câble
    r83 = lambda st, chg, pct: [0, st, 0, 0, 0x02, 0, 0x83, chg, pct] + [0] * 56
    seq = iter([[r83(0xA0, 0, 0)], [r83(0xA1, 1, 64)]])
    assert q_83(Fake(lambda b: next(seq)), 0x2022) == (64, True)
    assert q_83(Fake(lambda b: [r83(0xA4, 0, 0)]), 0x2022) == OFF and q_83(Fake(lambda b: [r83(0xA1, 0, 80)]), 0x2011) == (80, True)
    assert parse_83([0xA1, 0, 0, 0x02, 0, 0x83, 0, 55]) == (55, False) and parse_83([0] * 9) is None
    # HyperX : Haste 2 (réponse parasite FF d'abord), Haste, Dart en veille
    assert q_hx(Fake(lambda b: [[0xFF] * 8, [0x51, 0x02, 47, 1, 0, 0, 0, 0]] if b[:2] == [0x50, 0x02] else []), 0x0F98) == (47, True)
    assert q_hx(Fake(lambda b: [[0x51, 0, 0, 0, 90, 0]] if b[:2] == [0, 0x51] else []), 0x028E) == (90, False)
    assert q_hx(Fake(lambda b: [[0x51, 0, 2, 0xEC, 5, 0]]), 0x16E1) == OFF
    # Kysona : trame + somme 0x55, souris reliée 76 % en charge, dongle seul
    f = kys_frame(0x04)
    assert len(f) == 17 and f[:2] == [8, 4] and (sum(f[:16]) + f[16]) & 0xFF == 0x55
    def kys(online, pct=None):
        def reply(b):
            r = [8, b[1], 0, 0, 0, 0, online if b[1] == 3 else pct, 1, 0, 0, 0, 0, 0, 0, 0, 0]
            return [r + [(0x55 - sum(r)) & 0xFF]] if b[1] == 3 or pct is not None else []
        return Fake(reply)
    assert q_kys(kys(1, 76), 0xF55D) == (76, True) and q_kys(kys(0), 0xF55D) == OFF and q_kys(kys(1), 0xF55D) == OFF
    assert not kys_ok([8, 4] + [0] * 15, 4)                                      # mauvaise somme : refusée
    # VXE MAD R : réponse capturée sur un dongle VXE (90 %, 4,038 V) ; pas de commande 03 ; endormie = tension nulle
    vx = lambda pct, mv, chg=0: Fake(lambda b: [(lambda x: x + [(0x55 - sum(x)) & 0xFF])([8, 4, 0, 0, 0, 2, pct, chg, mv >> 8, mv & 0xFF, 0, 0, 0, 0, 0, 0])]
                                     if b[1] == 4 else [[8, 3] + [0] * 15])          # 03 répondrait « pas reliée » : ignoré
    assert q_kys(vx(90, 0x0FC6), 0x1040) == (90, False) and q_kys(vx(40, 0x0F00, 1), 0x1040) == (40, True)
    assert q_kys(vx(90, 0), 0x1040) == OFF and q_kys(vx(55, 0x0F00), 0x103F) == (55, True)   # câble = en charge
    # NearLink : somme en octet 1, niveau + charge
    f = nl_frame(0x07)
    assert len(f) == 64 and f[1] == (0x72 + 0x02 + 0x01 + 0x07 + 0x01) & 0xFF
    assert q_nearlink(Fake(lambda b: [[8, 0x72, 0, 0, 0, b[6], 0, 88 if b[6] == 7 else 1]]), 0x1216) == (88, True)
    assert q_nearlink(Fake(lambda b: []), 0x1216) == OFF
    # Keychron, AULA, Darmoshark, MCHOSE, Pulsar
    assert q_keychron(Fake(lambda b: [[0xB4, 0x06] + [0] * 18 + [0x80 | 61]]), 0xD028) == (61, True)
    assert q_aula(Fake(lambda b: [[0x13, 0x4A, 1, 0, 0, 72, 0] + [0] * 13]), 0xFA09) == (72, False)
    assert parse_aula([0x13, 0x0A, 1, 0, 4, 5, 33] + [0] * 13) == (33, False)
    f = dm_frame()
    assert (sum(f[1:65])) & 0xFF == 0xA1
    assert q_darmoshark(Fake(lambda b: [[0x41, 0, 0x8C, 1, 0, 0, 58]]), 0x0723) == (58, False)
    assert q_darmoshark(Fake(lambda b: [[0, 0x41, 0, 0x8C, 1, 0, 0, 58]]), 0x0723) == (58, False)   # octet 0 de tête toléré
    f = mc_frame()
    assert f[:9] == [0x4D, 1, 1, 0, 0, 9, 0, 0, 1 ^ 9]
    data = [0x37, 0x38] + [0] * 8 + [1, 1, 29, 0]
    assert q_mchose(Fake(lambda b: [[0x4D, 1, 1, 14, 0, 9, 0, 0] + data]), 0x1014) == (29, True)
    assert parse_mc([0x4D, 1, 1, 1, 0, 9, 0, 0, 0xFF]) == OFF
    f = ps_frame()
    assert f[2:5] == [8, 0x81, 1] and f[63] == 0x8A and f[64] == 0
    seq = iter([[0, 2, 8, 0x81, 1, 0, 0, 0], [0, 1, 8, 0x81, 1, 0, 0, 77]])
    fk = Fake(lambda b: [])
    fk.get_feature_report = lambda rid, n: next(seq)
    assert q_pulsar(fk, 0x5402) == (77, False)
    # table : chaque famille trouve ses appareils et pas ceux des autres
    ent = lambda v, p, up: dict(vendor_id=v, product_id=p, usage_page=up)
    match = lambda d: [f[0] for f in FAMILIES if f[2](d)]
    assert match(ent(0x258A, 0x2022, 0xFF00)) == ['glorious'] and match(ent(0x258A, 0x9999, 0xFF00)) == []   # Sinowealth inconnu : jamais
    assert match(ent(0x3554, 0xFA09, 0xFF02)) == ['aula'] and match(ent(0x3554, 0xF55D, 0xFF02)) == ['kysona']
    assert match(ent(0x373B, 0x1040, 0xFF02)) == ['kysona'] and match(ent(0x373B, 0x1040, 0x0001)) == []   # VXE MAD R 8K
    assert match(ent(0x03F0, 0x06BE, 0xFF00)) == []                                # HyperX Cloud III S : lu ailleurs
    assert match(ent(0x3554, 0xF55D, 0x0001)) == []                                # collection souris standard : jamais
    # ROG : souris sans numéro de rapport (octets décalés), clavier sur Omni col02, endormi, canal Omni jamais réveillé
    rog = lambda reply, path=b'x', iface=0: (lambda f: (setattr(f, 'd', dict(path=path, interface_number=iface)), f)[1])(Fake(reply))
    assert q_rog(rog(lambda b: [[0x12, 7, 0, 0, 80, 0, 0, 0, 0, 1, 0, 0]] if b == [0, 0x12, 7] else []), 0x1A1A) == (80, True)
    assert q_rog(rog(lambda b: [[0x12, 7, 0, 0, 3, 0, 0, 0, 0, 0, 0, 0]]), 0x18E5) == (75, False)                 # jauge 0-4 x 25
    assert q_rog(rog(lambda b: [[2, 0x12, 1, 0, 0, 0, 64, 0, 0, 1, 0, 0]] if b[:3] == [2, 0x12, 1] else [], b'hid#vid_0b05&mi_02&col02', 2), 0x1B42) == (64, True)
    assert q_rog(rog(lambda b: [[3, 0xFF, 0xAA] + [0] * 9], b'..&col03', 2), 0x1AD7) is None                        # pas encore vue réveillée
    assert q_rog(rog(lambda b: [[0xFF, 0xAA] + [0] * 10]), 0x1A1A) == OFF and q_rog(rog(lambda b: [], iface=1), 0x1A1A) is None
    hs = lambda pct, chg=0: Fake(lambda b: [[0xCC, 0x12, b[2], 0, 0, chg, pct, 20] + [0] * 56])
    assert q_rog_hs(hs(70, 1), 0x1B84) == (70, True) and q_rog_hs(hs(0xFE), 0x1B84) == OFF
    assert q_rog_hs(Fake(lambda b: [[0xCC, 0x12, 0x12, 0, 0, 99, 86, 50] + [0] * 56]), 0x1CAC) == (86, False)
    assert q_rog_hs(Fake(lambda b: [[0xCC, 0xFF, 0xAA] + [0] * 61]), 0x1B84) == OFF
    # MSI GM31 : trame poussée réelle (0x56 = 86 %) ; 0 hors charge = endormie
    gm = lambda b14: Fake(lambda b: [[0x0F, 0x20, 0, 0, 0x23, 5, 0x7A, 0x91, 0, 0, 0, 0, 5, 0x80, b14, 0]])
    assert q_msi(gm(0x56), 0x0D3C) == (86, False) and q_msi(gm(0xD0), 0x0D3C) == (80, True) and q_msi(gm(0), 0x0D3C) == OFF
    # ZOWIE EC-CW : 4,0 V 76 % ; pourcentage absent -> courbe de tension ; pas reliée
    zw = lambda mv, pct: Fake(lambda b: [[mv & 0xFF, mv >> 8, pct] + [0] * 61] if b == [0, 0xA5, 3] else [])
    assert q_zowie(zw(4000, 76), 0x8006) == (76, False) and q_zowie(zw(3890, 0), 0x8005) == (50, True) and q_zowie(zw(0, 0), 0x8006) == OFF
    # VAXEE (0-20 -> x5), Ninjutso Sora V2 (0 = pleine, souris pas reliée) et Ten
    vx2 = Fake(lambda b: [[0x0E, 0xA5, b[2], 0, 1, 15 if b[2] == 0x0B else 1] + [0] * 58])
    assert q_vaxee(vx2, 0x1002) == (75, True)
    so = lambda pct, online: Fake(lambda b: [[5, 0x15, 0, 0, 0, 0, 0, 0, 0, pct, 0, 0, online] + [0] * 19])
    assert q_sora(so(0, 1), 0xAE1C) == (100, False) and q_sora(so(60, 0), 0xAE1C) == OFF and q_sora(so(60, 0), 0xAE11) == (60, False)
    ten = Fake(lambda b: [[6, b[1], 0, 0, 0, 0, 0, 0, {0x13: 1, 0x12: 42, 0x11: 0}[b[1]]] + [0] * 7])
    assert q_ten(ten, 0xEB01) == (42, False)
    # Endgame Gear : occupé puis 58 %, modèle OP1w 4k v2 ; endormie
    eg = iter([[0xA1, 3] + [0] * 62, [0xA1, 1] + [0] * 14 + [58] + [0] * 47, [0xA1, 1] + [0] * 14 + [0x67, 0x33, 0x84, 0x19] + [0] * 44])
    fe = Fake(lambda b: [])
    fe.get_feature_report = lambda rid, n: next(eg)
    assert q_endgame(fe, 0x1970) == [('', 'Endgame Gear OP1w 4k v2', 'mouse', (58, False))]
    fe.get_feature_report = lambda rid, n: [0xA1, 0x08] + [0] * 62
    assert q_endgame(fe, 0x1970) == OFF
    # NZXT : accusé E5 ignoré, puis 0x47 = 71 % en charge ; Cooler Master MM712 sur le dongle commun
    nz = [0x4E, 0x02, 0x97] + [0] * 14 + [71, 0, 0, 0, 0, 1] + [0] * 41
    assert q_nzxt(Fake(lambda b: [[0x4E, 0xE5] + [0] * 62, nz]), 0x2101) == (71, True)
    cm = [0x47, 0x81, 0x50] + [0] * 7 + [88, 0, 1] + [0] * 19
    assert q_coolermaster(Fake(lambda b: [cm]), 0x01B7) == [('', 'Cooler Master MM712', 'mouse', (88, False))]
    # Rongyuan : clavier absent, souris 64 % ; nom tiré du récepteur
    ry = Fake(lambda b: [[0, 1, 0, 64, 1, 0, 0] + [0] * 58])
    ry.d = dict(vendor_id=0x3151, product_string='AJAZZ 2.4G 8K Receiver')
    assert q_rongyuan(ry, 0x5007) == [('ms', 'AJAZZ wireless mouse', 'mouse', (64, False))]
    ry.d = dict(vendor_id=0x3151, product_string='2.4G Receiver')
    ry.reply = lambda b: [[0, 1, 90, 30, 0, 0, 0] + [0] * 58]
    assert [o[1] for o in q_rongyuan(ry, 0x402D)] == ['Wireless keyboard', 'Attack Shark R3']
    # bout en bout : la liste HID du récepteur VXE MAD R+ 8K du cousin (rapport 0.3.1) ; seule la page FF02 accepte le rapport 08
    cousin = [dict(vendor_id=0x373B, product_id=0x1040, interface_number=i, usage_page=up, usage=1, path=b'%d-%04x' % (i, up),
                   product_string='Compx MAD 8K DONGLE')
              for i, up in [(0, 0x0001), (1, 0xFF02), (1, 0xFF03), (1, 0xFF04), (1, 0xFF05), (1, 0xFF06), (1, 0x0001), (1, 0x000C), (2, 0x0001)]]
    cousin.append(dict(cousin[1], product_id=0x103F, path=b'cable'))                                          # + la même souris en câble
    class FakeHid:
        @staticmethod
        def enumerate():
            return cousin
        class device(Fake):
            def __init__(self):
                super().__init__(lambda b: [])
            def open_path(self, path):
                self.path = path
            def close(self):
                pass
            def write(self, b):
                if self.path not in (b'1-ff02', b'cable'):
                    raise OSError('write error')            # collection sans rapport de sortie 08
                x = [8, 4, 0, 0, 0, 2, 90 if self.path == b'1-ff02' else 0, 0, 0x0F if self.path == b'1-ff02' else 0, 0xC6 if self.path == b'1-ff02' else 0, 0, 0, 0, 0, 0, 0]
                self.queue.append(x + [(0x55 - sum(x)) & 0xFF])
    logs = []
    assert scan(FakeHid, logs.append) == [(0x373B, 0x1040, 'VXE MAD R', 'mouse', 90, False, True, '')], scan(FakeHid, logs.append)
    assert logs.count('kysona 373b:1040') == 0                                    # FF02 répond avant les autres collections
    # 55 65 01 : MCHOSE (état 2/3/4, 0x1A éteint), OMNISOUND (pas d'état, réponse avec ou sans numéro)
    assert parse_55([0x55, 0x65, 0x28, 0x02] + [0] * 60, 0x385D) == (40, False)             # trame réelle : 40 %, décharge
    assert parse_55([0x55, 0x65, 0x28, 0x03], 0x600A) == (40, True) and parse_55([0x55, 0x65, 0, 0x1A], 0x600A) == OFF
    assert parse_55([0x55, 0x65, 0x28, 0x07], 0x600A) is None and parse_55([0x55, 0x0A], 0x385D) == OFF
    assert parse_55([0x55, 0x65, 77], 0x10BB) == (77, False) and parse_55([0x65, 77], 0x10BB) == (77, False)
    assert q_55(Fake(lambda b: [[0x55, 0x65, 0x50, 0x04]] if b[:3] == [0x55, 0x65, 0x01] else []), 0x600A) == (80, True)
    # Flydigi : niveau 0-5 dans l'octet 11 (bas), état (haut) ; rapport 03 en tête sur l'Apex 5
    fd = lambda b11: [0x5A, 0xA5, 0x01, 0, 0, 130, 1, 0, 0, 0, 0, b11]
    assert parse_fd(fd(0x03)) == (60, False) and parse_fd(fd(0x14)) == (80, True) and parse_fd(fd(0x20)) == (100, True)
    assert parse_fd([3] + fd(0x05)) == (100, False) and parse_fd(fd(0x07)) is None and parse_fd(fd(0x33)) is None
    assert q_flydigi(Fake(lambda b: [[3] + fd(0x02)] if b[:4] == [3, 0x5A, 0xA5, 0x01] else []), 0x2501) == (40, False)
    # GameSir : 96 % ; 0xFF = en charge sans niveau
    gs = lambda v: [0x06, 14, 0x0A, 0x01] + [0] * 9 + [v] + [0] * 50
    assert parse_gs(gs(96)) == (96, False) and parse_gs(gs(0xFF)) == (None, True) and parse_gs([0x06, 14, 0x0B, 1] + [0] * 60) is None
    print('vendors ok')
