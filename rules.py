"""Appareils décrits par des données (rules.json) plutôt que par du code : quoi envoyer, quelle réponse accepter, où est la batterie.
Une condition est [réponse n°, octet, min, max, masque]. Tout doit correspondre exactement, sinon on n'affiche rien.
Protocoles repris de BatteryHub (GPL-3.0, voir NOTICE.txt)."""
import ctypes, json, os, sys, time
from ctypes import wintypes

OFF = 'off'
with open(os.path.join(getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__))), 'rules.json'), encoding='utf-8') as _f:
    _data = json.load(_f)
DEVICES = {tuple(int(x, 16) for x in k.split(':')): v for k, v in _data['devices'].items()}   # (vid, pid) -> variantes à essayer
PROTOCOLS = _data['protocols']
_sizes, _seq = {}, [0]


def report_sizes(path):
    """Taille des rapports (entrée, sortie, feature) d'un canal HID : distingue le bon canal de ses voisins. Rien n'est envoyé."""
    if path not in _sizes:
        k32, hd = ctypes.WinDLL('kernel32'), ctypes.WinDLL('hid')
        k32.CreateFileW.restype = ctypes.c_void_p
        k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        hd.HidD_GetPreparsedData.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        hd.HidP_GetCaps.argtypes, hd.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p, ctypes.c_void_p], [ctypes.c_void_p]
        h = k32.CreateFileW(path.decode(), 0, 3, None, 3, 0, None)   # accès 0 : ni lecture ni écriture
        if h is None or h == ctypes.c_void_p(-1).value:
            return None
        try:
            pre, caps = ctypes.c_void_p(), (ctypes.c_ushort * 64)()   # HIDP_CAPS : usage, page, entrée, sortie, feature…
            if not hd.HidD_GetPreparsedData(h, ctypes.byref(pre)):
                return None
            ok = hd.HidP_GetCaps(pre, caps) == 0x110000               # HIDP_STATUS_SUCCESS
            hd.HidD_FreePreparsedData(pre)
        finally:
            k32.CloseHandle(h)
        if not ok:
            return None
        _sizes[path] = tuple(caps[2:5])
    return _sizes[path]


def variants(d):
    """Variantes de rules.json qui correspondent à ce canal (entrée de hid.enumerate)."""
    out = []
    for v in DEVICES.get((d['vendor_id'], d['product_id']), ()):
        if (v.get('page', d['usage_page']) != d['usage_page'] or d['usage_page'] < v.get('minPage', 0)
                or v.get('usages') and d['usage'] not in v['usages'] or v.get('interface', d['interface_number']) != d['interface_number']):
            continue
        sizes = report_sizes(d['path']) if v.get('sizes') else None
        if v.get('sizes') and (not sizes or not all(lo <= sizes[i] <= hi for i, lo, hi in v['sizes'])):
            continue
        out.append(v)
    return out


def _all(replies, tests):
    return all(s < len(replies) and i < len(replies[s]) and lo <= replies[s][i] & m <= hi for s, i, lo, hi, m in tests)


def _value(f, rs):
    """Une ligne « fields » -> (pct, en charge), OFF, ou None si elle ne s'applique pas."""
    if not _all(rs, f.get('when', [])) or f.get('unless') and _all(rs, f['unless']):
        return None
    s, i = f['from']
    if s >= len(rs) or i >= len(rs[s]):
        return None
    pct = int(((rs[s][i] & f.get('mask', 255)) * f.get('scale', 1) + f.get('add', 0)) / f.get('divide', 1))
    chg = bool(f.get('chargeAlways') or f.get('charging') and _all(rs, f['charging']) or f.get('full') and _all(rs, f['full']))
    if f.get('voltage'):
        s, hi, lo = f['voltage']
        if s >= len(rs) or max(hi, lo) >= len(rs[s]):
            return None
        mul, div = f.get('mvScale', (1, 1))
        mv = (rs[s][hi] << 8 | rs[s][lo]) * mul // div
        a, b = f.get('voltageRange', (0, 65535))
        if a <= mv <= b:
            if f.get('mvSteps'):
                pct = next((p for v, p in reversed(f['mvSteps']) if mv >= v), None)
                if pct is None:
                    return None
            if f.get('mvCharge'):
                chg = mv >= f['mvCharge']
        elif f.get('requireMv'):
            return None
    if f.get('offline'):
        return OFF
    if f.get('unknown'):
        return None, chg
    return (pct, chg) if 0 <= pct <= 100 else None


def _accepts(st, q, r):
    if len(r) < st.get('min', 0) or st.get('exact') and len(r) != st['min']:
        return False
    if any(r[b:b + n] != q[a:a + n] for a, b, n in st.get('echo', [])):
        return False
    if not _all([r], st.get('accept', [])) or st.get('reject') and _all([r], st['reject']) or any(_all([r], t) for t in st.get('rejectAny', [])):
        return False
    if st.get('sum'):
        a, b, to = st['sum']                             # somme (ou XOR) des octets a..b : à l'octet `to`, ou constante si >= 1024
        x = 0
        for v in r[a:b]:
            x = x ^ v if st.get('xor') else (x + v) & 0xFF
        return len(r) >= b and (to >= 1024 or to < len(r)) and x == (to - 1024 if to >= 1024 else r[to])
    return True


def _build(st):
    q = list(st['request'])
    if 'sequence' in st:
        pos, base, mask = st['sequence']
        _seq[0] = (_seq[0] + 1) & 0xFFFF
        v = base | _seq[0] & mask
        q[pos:pos + (2 if base | mask > 255 else 1)] = v.to_bytes(2 if base | mask > 255 else 1, 'little')
    if 'requestXor' in st:
        a, b, to = st['requestXor']
        x = 0
        for v in q[a:b]:
            x ^= v
        q[to] = x
    return q


def _exchange(h, st, q, attempt, feature_len, ok):
    op = st['op']
    if op in ('output', 'send'):
        h.write(bytes(q))
    elif op == 'feature' and not (attempt and st.get('sendOnce')):
        h.send_feature_report(bytes(q))
    if st.get('delay'):
        time.sleep(st['delay'] / 1000)
    if op == 'send':
        return []
    if op == 'get' or st.get('size') or st.get('descriptorSize'):
        n = st.get('size') if st.get('size') and not (op == 'get' and attempt) else feature_len
        r = list(h.get_feature_report(q[0], n) or []) if n else []
        return r if ok(r) else None
    end = time.time() + st.get('timeout', 700) / 1000
    while True:
        r = list(h.read(1024, max(1, int((end - time.time()) * 1000))) or [])
        if not r or ok(r):
            return r or None
        if time.time() >= end:
            return None


def run(h, v, feature_len=0):
    """Déroule une variante sur un appareil ouvert -> (pct ou None, en charge), OFF, ou None si ce n'est pas lui."""
    proto = PROTOCOLS[v['proto']]
    rs, steps = [], proto['steps']
    for n, st in enumerate(steps):
        if not _all(rs, st.get('onlyIf', [])) or st.get('skipIf') and _all(rs, st['skipIf']):
            rs.append([])
            continue
        q, last = _build(st), n == len(steps) - 1
        stop = lambda r: bool(st.get('stop')) and _all([r], st['stop'])
        ok = lambda r: stop(r) or _accepts(st, q, r) and (not last or any(_value(f, rs + [r]) is not None for f in proto['fields']))
        r = None
        for a in range(st.get('attempts', 1)):
            r = _exchange(h, st, q, a, feature_len, ok)
            if r is not None:
                break
        if r is None and not st.get('optional'):
            return None
        r = r or []
        if stop(r) or st.get('abort') and _all([r], st['abort']):
            return None
        rs.append(r)
    vals = [(f, x) for f in proto['fields'] if (x := _value(f, rs)) is not None]
    if not vals:
        return None
    b = vals[0][1]
    if vals[0][0].get('label') and b != OFF:                  # écouteurs gauche et droit : le plus bas des deux
        b = min(x for f, x in vals if f.get('label') and x != OFF)
    return (None, True) if b != OFF and v.get('hideCharging') and b[1] else b


def query(h, _pid):
    """Pour la table FAMILIES de vendors.py : h.d est l'entrée hid.enumerate du canal ouvert."""
    for _ in range(32):                                      # vide les rapports en attente
        if not h.read(1024, 1):                              # 1 ms : read(…, 0) attendrait indéfiniment
            break
    for v in variants(h.d):
        b = run(h, v, (report_sizes(h.d['path']) or (0, 0, 0))[2])
        if b is not None:
            name = (h.d.get('product_string') or '').strip() if v.get('productName') else ''
            return [('', name or v['name'], v['kind'], b)]
    return None


def wired(vid, pid):
    return any(v.get('wired') for v in DEVICES.get((vid, pid), ()))


def self_test():
    import random

    class Fake:
        """Rend les réponses prévues, une par requête."""
        def __init__(s, *replies): s.replies, s.queue, s.sent = list(replies), [], []
        def _next(s): return [s.replies.pop(0)] if s.replies else []
        def write(s, b): s.sent.append(list(b)); s.queue += s._next()
        def read(s, n, t):
            assert t > 0, 'read(n, 0) waits forever with hidapi'
            return s.queue.pop(0) if s.queue else []
        def send_feature_report(s, b): s.sent.append(list(b)); s.queue = s._next()
        def get_feature_report(s, rid, n): return s.queue.pop(0) if s.queue else (s._next() or [[]])[0]
    play = lambda vid, pid, *replies: run(Fake(*replies), DEVICES[vid, pid][0], 64)
    # trames de référence : JBL Quantum 520, Cherry MX 3.0S, Aerox 3 Gen 2, BlackShark V3, GameBuds
    jbl = [134, 0, 221, 1, 0, 1, 0, 0, 0, 0, 0, 13, 0, 1, 0, 184]
    assert play(0x0ECB, 0x218D, jbl) == (56, True) and play(0x0ECB, 0x218D, jbl[:10] + [128] + jbl[11:]) is None   # 128 = erreur
    assert play(0x046A, 0x00E3, [4, 0, 0, 26, 0, 0, 0, 0, 33, 0]) == (33, False)
    assert play(0x1038, 0x1890, [210, 2, 100]) == (100, True) and play(0x1038, 0x1890, [146, 139, 0]) is None
    assert play(0x1038, 0x1890, [64, 255], [210, 2, 100]) is None                  # « stop » : la souris est absente
    buds = lambda l, r: [176, 0, 0, 3 if l else 0, 3 if r else 0, l, r]
    assert play(0x1038, 0x2317, buds(84, 30)) == (30, False) and play(0x1038, 0x2317, buds(84, 0)) == (84, False) and play(0x1038, 0x2317, buds(0, 0)) == OFF
    bs = [q for st in PROTOCOLS[DEVICES[0x1532, 0x0576][0]['proto']]['steps'] if (q := _build(st))[10] == 33]
    assert bs and all(q[62] == 199 for q in bs)                                    # même somme que bs_frame() de devices.py
    assert play(0x3537, 0x100F, [1] + [0] * 17 + [255]) == (None, True)            # GameSir : en charge, niveau inconnu
    # aucune réponse, réponses vides ou au hasard : jamais d'exception ni de valeur hors bornes
    rnd = random.Random(1)
    global time
    real, time = time, type('T', (), dict(time=lambda: 0, sleep=lambda s: None))
    try:
        for vs in DEVICES.values():
            for v in vs:
                assert v['kind'] in ('mouse', 'keyboard', 'headset', 'xbox') and v['name'] and run(Fake(), v, 64) is None, v
                for _ in range(20):
                    b = run(Fake(*[[rnd.choice((0, 1, 2, 4, 6, 8, 255, rnd.randrange(256))) for _ in range(rnd.choice((0, 3, 17, 64)))] for _ in range(12)]), v, 64)
                    assert b in (None, OFF) or b[0] is None or 0 <= b[0] <= 100, (v, b)
    finally:
        time = real
    print('rules ok')


if __name__ == '__main__':
    self_test()
