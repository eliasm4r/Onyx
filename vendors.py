"""Souris, claviers et casques « de niche » lus directement sur leur dongle.
Protocoles repris de projets open source qui les ont rétro-conçus (voir README, Credits) :
krisgfx9/Wireless-Device-Battery-Monitor, deepfry666/jige-battery, Gabrielfch/taskbar-battery-widget.
Chaque famille : match(d) sur hid.enumerate(), query(h, pid) -> (pct, en charge) | OFF (appareil éteint / en veille) | None.
Une réponse n'est acceptée que si elle correspond exactement à la requête (écho, somme de contrôle)."""
import time

OFF = 'off'


def _drain(h):
    for _ in range(32):
        if not h.read(128, 0):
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
# VXE MAD R / MAD R+ (8K 1040, 1K 104D, câble 103F) et R1 SE (10C9), d'après madr (dkbednarczyk/madr) : même trame,
# mais pas de question « souris reliée » (commande 03) ; endormie = tension (octets 8-9) à zéro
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


# ---------------------------------------------------------------- table : (famille, type, test sur l'entrée hid.enumerate, requête)
vp = lambda d: (d['vendor_id'], d['product_id'])
vendor = lambda d: d['usage_page'] >= 0xFF00
FAMILIES = [
    ('glorious', 'mouse', lambda d: d['vendor_id'] in G83_VIDS and (G83_VIDS[d['vendor_id']] is None or d['product_id'] in G83_VIDS[d['vendor_id']])
                                    and vendor(d), q_83),
    ('hyperx', 'mouse', lambda d: (d['vendor_id'] == 0x03F0 and d['product_id'] in HX_HASTE | HX_HASTE2
                                   or vp(d) == (0x0951, 0x16E1)) and d['usage_page'] == 0xFF00, q_hx),
    ('kysona', 'mouse', lambda d: ((d['vendor_id'] in (0x3554, 0x35BB, 0x33E4) and d['product_id'] != 0xFA09)
                                   or vp(d) in {(0x3710, 0x5406), (0x3770, 0x0200), (0x373B, 0x1085), (0x373B, 0x1272)}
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
]


def scan(hid, log):
    """[(vid, pid, nom, type, pct|None, en charge, connecté)] pour chaque appareil reconnu d'une des familles."""
    groups = {}
    for d in hid.enumerate():
        for fam in FAMILIES:
            if fam[2](d):
                groups.setdefault(vp(d), (d, fam, []))[2].append(d['path'])
                break
    out = []
    for (vid, pid), (d, (fam, kind, _, query), paths) in groups.items():
        res = None
        for path in paths:                                   # plusieurs collections possibles : la première qui répond
            h = hid.device()
            try:
                h.open_path(path)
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
        name = (VXE.get(pid) if vid == 0x373B else None) or (d['product_string'] or '').strip() or f'{fam.title()} {vid:04x}:{pid:04x}'
        on = res != OFF
        out.append((vid, pid, name, kind, res[0] if on else None, res[1] if on else False, on))
    return out


class Fake:
    """Faux appareil HID pour les tests : reply(données envoyées) -> liste de réponses."""
    def __init__(self, reply):
        self.reply, self.queue, self.feature = reply, [], []

    def write(self, b):
        self.queue += self.reply(list(b))

    def read(self, n, t):
        return self.queue.pop(0) if self.queue else []

    def send_feature_report(self, b):
        self.feature = self.reply(list(b))

    def get_feature_report(self, rid, n):
        return self.feature.pop(0) if self.feature else []


def self_test():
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
    print('vendors ok')
