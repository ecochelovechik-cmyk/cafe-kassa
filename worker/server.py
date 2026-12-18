#!/usr/bin/env python3
"""Сервер приёма заказов от гостей кафе «Центр плова» — версия для своего сервера.

Перенос worker/index.js (Cloudflare) один в один: те же адреса, те же ответы.
Причина переноса: workers.dev в Китае заблокирован (проверено 27.08 и 15.12.2026).
Живёт на sled-02 за Caddy, адрес https://plov.sledopyt.uz. Слушает только 127.0.0.1.

Чего сервер НЕ делает намеренно:
 - не принимает цены от гостя — цены знает только касса;
 - не хранит заказы дольше часа — подтверждённый заказ живёт в кассе;
 - не решает, верный ли заказ — это решает официант кнопкой «Принять».

Ключ кассы — переменная окружения KASSA_KEY (файл /etc/plov-kassa.env, права 600).
В коде и в репозитории его нет: репозиторий публичный.

Запуск: KASSA_KEY=... python3 server.py [--port 8790] [--db /var/lib/plov-kassa/kassa.db]
"""
import argparse
import base64
import re
import hmac
import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOUR_MS = 60 * 60 * 1000

LIMITS = {
    'items': 30,        # позиций в одном заказе
    'nameLen': 60,      # длина названия блюда
    'noteLen': 200,     # длина пожелания
    'descLen': 400,     # длина состава блюда
    'qty': 99,          # порций одного блюда
    'table': 99,        # номер стола
    'pendingPerTable': 5,
    'bodyBytes': 16384,
    'syncBytes': 2 * 1024 * 1024,   # общая база: первая выгрузка истории идёт пачками, но пачка бывает крупной
    'syncPage': 400,                # записей в одном ответе на «что нового»
}
SYNC_KINDS = ('o', 'c', 'w', 's', 'd')   # чеки, операции кассы, списания, смены, учёт заготовок за день

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
  id     TEXT PRIMARY KEY,
  tbl    INTEGER NOT NULL,
  items  TEXT    NOT NULL,
  status TEXT    NOT NULL DEFAULT 'new',
  ts     INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_orders_new ON orders(status, ts);
CREATE INDEX IF NOT EXISTS idx_orders_tbl ON orders(tbl, status);
CREATE TABLE IF NOT EXISTS push_subs (
  endpoint TEXT PRIMARY KEY,
  p256dh   TEXT    NOT NULL,
  auth     TEXT    NOT NULL,
  ts       INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_state (
  id   INTEGER PRIMARY KEY CHECK (id = 1),
  data TEXT    NOT NULL,
  ver  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_rec (
  uid  TEXT    PRIMARY KEY,
  kind TEXT    NOT NULL,
  data TEXT,
  u    INTEGER NOT NULL,
  del  INTEGER NOT NULL DEFAULT 0,
  seq  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sync_rec_seq ON sync_rec(seq);
CREATE TABLE IF NOT EXISTS menu (
  id   INTEGER PRIMARY KEY CHECK (id = 1),
  data TEXT    NOT NULL,
  ts   INTEGER NOT NULL
);
"""

KASSA_KEY = os.environ.get('KASSA_KEY', '')
DB_LOCK = threading.Lock()   # sqlite и так последовательный; замок — чтобы проверка+вставка шли одним куском
DB = None
LAST_POLL = [0]   # когда касса последний раз спрашивала «что нового», мс
ONLINE_MS = 60 * 1000   # касса опрашивает раз в 6 с; минута тишины — касса не на связи


def now_ms():
    return int(time.time() * 1000)


class BadRequest(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


def clamp_str(v, mx):
    return ('' if v is None else str(v))[:mx].strip()


def clean_qty(v):
    """Количество кратно половине порции — так же, как в кассе."""
    try:
        q = round(float(v) * 2) / 2
    except (TypeError, ValueError):
        return 0
    if not q > 0:
        return 0
    q = min(q, LIMITS['qty'])
    return int(q) if q == int(q) else q


def clean_items(lst):
    if not isinstance(lst, list):
        return []
    out = []
    for it in lst[:LIMITS['items']]:
        it = it if isinstance(it, dict) else {}
        n = clamp_str(it.get('n'), LIMITS['nameLen'])
        q = clean_qty(it.get('q'))
        if not n or not q:
            continue
        one = {'n': n, 'q': q}
        note = clamp_str(it.get('note'), LIMITS['noteLen'])
        if note:
            one['note'] = note
        out.append(one)
    return out


def sweep(c):
    c.execute('DELETE FROM orders WHERE ts < ?', (now_ms() - HOUR_MS,))


# ---------- Оповещения на телефон кассы (Web Push: RFC 8291 шифрование + RFC 8292 VAPID) ----------
# 17.12.2026, Рашид: «принимать самостоятельно…, нужно разрешение на телефоне дать, чтобы оповещения приходили».
# Касса в кафе — iPhone; оповещения идут через web.push.apple.com — из Китая без VPN он открывается (проверено 17.12),
# а Google (fcm.googleapis.com) — нет. Сервер шлёт оповещение о каждом новом заказе гостя на все подписанные телефоны.
try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    PUSH_OK = True
except ImportError:   # без библиотеки сервер работает как раньше, только без оповещений
    PUSH_OK = False

VAPID = [None]                       # закрытый ключ сервера для подписи оповещений (файл vapid.pem рядом с базой)
VAPID_SUB = 'https://plov.sledopyt.uz'
PUSH_MAX_SUBS = 10
# только адреса служб оповещений: иначе сервер можно было бы заставить стучаться куда угодно
PUSH_HOSTS = re.compile(r'^([a-z0-9.-]+\.)?(push\.apple\.com|fcm\.googleapis\.com|push\.services\.mozilla\.com|notify\.windows\.com)$')


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b'=').decode()


def unb64u(v):
    v = str(v)
    return base64.urlsafe_b64decode(v + '=' * (-len(v) % 4))


def pub_raw(key):
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def vapid_load(path):
    if not PUSH_OK:
        return
    if os.path.exists(path):
        with open(path, 'rb') as f:
            VAPID[0] = serialization.load_pem_private_key(f.read(), None)
        return
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(pem)
    VAPID[0] = key


def _hkdf(salt, ikm, info, n):
    return HKDF(hashes.SHA256(), n, salt, info).derive(ikm)


def push_encrypt(payload, ua_pub_b64, auth_b64, as_key=None, salt=None):
    """Шифрование содержимого оповещения (aes128gcm, RFC 8291). as_key и salt задаются только в проверке."""
    ua_pub = unb64u(ua_pub_b64)
    auth = unb64u(auth_b64)
    as_key = as_key or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    as_pub = pub_raw(as_key)
    shared = as_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub))
    ikm = _hkdf(auth, shared, b'WebPush: info\x00' + ua_pub + as_pub, 32)
    cek = _hkdf(salt, ikm, b'Content-Encoding: aes128gcm\x00', 16)
    nonce = _hkdf(salt, ikm, b'Content-Encoding: nonce\x00', 12)
    ct = AESGCM(cek).encrypt(nonce, payload + b'\x02', None)
    return salt + (4096).to_bytes(4, 'big') + bytes([len(as_pub)]) + as_pub + ct


def vapid_auth(endpoint):
    u = urllib.parse.urlsplit(endpoint)
    head = b64u(json.dumps({'typ': 'JWT', 'alg': 'ES256'}, separators=(',', ':')).encode())
    claims = b64u(json.dumps({'aud': f'{u.scheme}://{u.netloc}', 'exp': int(time.time()) + 12 * 3600,
                              'sub': VAPID_SUB}, separators=(',', ':')).encode())
    r, s_ = decode_dss_signature(VAPID[0].sign(f'{head}.{claims}'.encode(), ec.ECDSA(hashes.SHA256())))
    sig = b64u(r.to_bytes(32, 'big') + s_.to_bytes(32, 'big'))
    return f'vapid t={head}.{claims}.{sig}, k={b64u(pub_raw(VAPID[0]))}'


def push_one(endpoint, p256dh, auth, payload):
    try:
        req = urllib.request.Request(endpoint, data=push_encrypt(payload, p256dh, auth), method='POST', headers={
            'Authorization': vapid_auth(endpoint), 'Content-Encoding': 'aes128gcm',
            'Content-Type': 'application/octet-stream', 'TTL': '3600', 'Urgency': 'high'})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:   # noqa: BLE001 — сеть, ключи подписки: оповещение не должно ронять заказ
        return 0


def push_all(title, body, tag):
    """Разослать оповещение на все телефоны кассы. Возвращает (сколько дошло до службы, сколько всего)."""
    if not (PUSH_OK and VAPID[0]):
        return 0, 0
    with DB_LOCK:
        subs = DB.execute('SELECT endpoint, p256dh, auth FROM push_subs').fetchall()
    payload = json.dumps({'title': title, 'body': body, 'tag': tag}, ensure_ascii=False).encode()
    ok = 0
    for ep, k, a in subs:
        st = push_one(ep, k, a, payload)
        if 200 <= st < 300:
            ok += 1
        elif st in (404, 410):   # телефон отписался или переустановил кассу — подписка мертва
            with DB_LOCK, DB:
                DB.execute('DELETE FROM push_subs WHERE endpoint = ?', (ep,))
        else:
            print(f'оповещение не ушло: {urllib.parse.urlsplit(ep).netloc} ответ {st}', flush=True)
    return ok, len(subs)


def push_order_async(tbl, items):
    names = ', '.join(f"{i['n']} ×{i['q']}" for i in items)
    threading.Thread(target=push_all, args=(f'🔔 Стол {tbl} — заказ гостя', names[:180], f'order-{tbl}'),
                     daemon=True).start()


def push_subscribe(body):
    if not (PUSH_OK and VAPID[0]):
        raise BadRequest('на сервере нет оповещений', 501)
    ep = clamp_str((body or {}).get('endpoint'), 1000)
    keys = (body or {}).get('keys') or {}
    k, a = clamp_str(keys.get('p256dh'), 200), clamp_str(keys.get('auth'), 100)
    u = urllib.parse.urlsplit(ep)
    if u.scheme != 'https' or not PUSH_HOSTS.match(u.hostname or ''):
        raise BadRequest('неизвестная служба оповещений')
    try:
        if len(unb64u(k)) != 65 or len(unb64u(a)) != 16:
            raise ValueError
    except ValueError:
        raise BadRequest('неверные ключи подписки')
    with DB_LOCK, DB:
        DB.execute('INSERT INTO push_subs (endpoint, p256dh, auth, ts) VALUES (?, ?, ?, ?) '
                   'ON CONFLICT(endpoint) DO UPDATE SET p256dh = excluded.p256dh, auth = excluded.auth, ts = excluded.ts',
                   (ep, k, a, now_ms()))
        DB.execute('DELETE FROM push_subs WHERE endpoint NOT IN '
                   '(SELECT endpoint FROM push_subs ORDER BY ts DESC LIMIT ?)', (PUSH_MAX_SUBS,))
        n = DB.execute('SELECT COUNT(*) FROM push_subs').fetchone()[0]
    return {'ok': True, 'phones': n}


# ---------- Общая база кассы для нескольких телефонов (этап 2, 17.12.2026) ----------
# Рашид: «чтобы на двух телефонах было у обоих продавцов общая база из всего, один айфон, другой андроид».
# Две части:
#  - «состояние» (меню с остатками, открытые столы, доставка, смена, общие настройки) — один документ с номером
#    версии. Записать можно, только зная последнюю версию; иначе сервер отдаёт свежий документ, телефон сам сводит
#    свои правки с чужими (трёхстороннее слияние на телефоне) и присылает заново;
#  - «записи» (чеки, касса, списания, смены) — по одной, у каждой свой номер uid и время правки u. Побеждает
#    более поздняя правка. Удаление — пометка del, чтобы второй телефон тоже удалил.
# Каждая запись при изменении получает новый порядковый seq — телефон спрашивает «что нового после seq N».
def sync_seq(c):
    row = c.execute('SELECT COALESCE(MAX(seq), 0) FROM sync_rec').fetchone()
    return row[0]


def sync_get(rs, sv):
    LAST_POLL[0] = now_ms()   # опрос общей базы — тоже признак, что касса на связи
    with DB_LOCK:
        st = DB.execute('SELECT data, ver FROM sync_state WHERE id = 1').fetchone()
        rows = DB.execute('SELECT uid, kind, data, u, del, seq FROM sync_rec WHERE seq > ? ORDER BY seq LIMIT ?',
                          (rs, LIMITS['syncPage'] + 1)).fetchall()
        top = sync_seq(DB)
    more = len(rows) > LIMITS['syncPage']
    rows = rows[:LIMITS['syncPage']]
    ver = st[1] if st else 0
    out = {'ok': True, 'sv': ver, 'rs': rows[-1][5] if more else top, 'more': more,
           'state': (json.loads(st[0]) if st and ver != sv else None),
           'recs': [{'uid': r[0], 'k': r[1], 'd': (json.loads(r[2]) if r[2] else None), 'u': r[3], 'del': r[4]}
                    for r in rows]}
    return out


def sync_post(body):
    body = body or {}
    recs = body.get('recs') or []
    if not isinstance(recs, list):
        raise BadRequest('записи — не список')
    applied = 0
    with DB_LOCK, DB:
        seq = sync_seq(DB)
        for r in recs[:2000]:
            r = r if isinstance(r, dict) else {}
            uid = clamp_str(r.get('uid'), 64)
            kind = clamp_str(r.get('k'), 2)
            if not uid or kind not in SYNC_KINDS:
                continue
            try:
                u = int(r.get('u') or 0)
            except (TypeError, ValueError):
                u = 0
            dl = 1 if r.get('del') else 0
            data = None if dl else json.dumps(r.get('d'), ensure_ascii=False)
            old = DB.execute('SELECT u FROM sync_rec WHERE uid = ?', (uid,)).fetchone()
            if old and old[0] >= u:
                continue   # у сервера правка не старше — оставляем её
            seq += 1
            DB.execute('INSERT INTO sync_rec (uid, kind, data, u, del, seq) VALUES (?, ?, ?, ?, ?, ?) '
                       'ON CONFLICT(uid) DO UPDATE SET kind = excluded.kind, data = excluded.data, u = excluded.u, '
                       'del = excluded.del, seq = excluded.seq', (uid, kind, data, u, dl, seq))
            applied += 1
        out = {'ok': True, 'applied': applied}
        st = DB.execute('SELECT data, ver FROM sync_state WHERE id = 1').fetchone()
        ver = st[1] if st else 0
        if body.get('state') is not None:
            try:
                base = int(body.get('sv') or 0)
            except (TypeError, ValueError):
                base = -1
            if base != ver:
                out.update({'conflict': True, 'sv': ver, 'state': json.loads(st[0]) if st else None})
                return out
            ver += 1
            DB.execute('INSERT INTO sync_state (id, data, ver) VALUES (1, ?, ?) '
                       'ON CONFLICT(id) DO UPDATE SET data = excluded.data, ver = excluded.ver',
                       (json.dumps(body['state'], ensure_ascii=False), ver))
        out['sv'] = ver
    return out


def backup_loop(db_path):
    """Копия базы раз в сутки рядом с ней (kassa-ГГГГММДД.db), хранится 14 последних."""
    folder = os.path.dirname(os.path.abspath(db_path))
    while True:
        try:
            name = os.path.join(folder, time.strftime('kassa-%Y%m%d.db'))
            if not os.path.exists(name):
                with DB_LOCK:
                    dst = sqlite3.connect(name)
                    DB.backup(dst)
                    dst.close()
                olds = sorted(f for f in os.listdir(folder) if re.fullmatch(r'kassa-\d{8}\.db', f))
                for f in olds[:-14]:
                    os.remove(os.path.join(folder, f))
        except Exception as e:   # noqa: BLE001 — копия не должна ронять сервер
            print(f'копия базы не сделана: {e}', flush=True)
        time.sleep(3600)


def kassa_online():
    return now_ms() - LAST_POLL[0] < ONLINE_MS


def post_order(body):
    # 17.12.2026: принимаем и при спящей кассе — телефон кассы гаснет, браузер в фоне не опрашивает.
    # Заказ ждёт до часа и всплывёт со звуком, когда кассу откроют. Гостю говорим, на связи ли касса,
    # и он, если что, показывает официанту QR-код.
    try:
        tbl = int(float((body or {}).get('t') or 0))
    except (TypeError, ValueError):
        tbl = 0
    if not 1 <= tbl <= LIMITS['table']:
        raise BadRequest('неизвестный стол')
    items = clean_items((body or {}).get('items'))
    if not items:
        raise BadRequest('пустой заказ')
    with DB_LOCK, DB:
        sweep(DB)
        c = DB.execute("SELECT COUNT(*) FROM orders WHERE tbl = ? AND status = 'new'", (tbl,)).fetchone()[0]
        if c >= LIMITS['pendingPerTable']:
            raise BadRequest('за этим столом уже несколько заказов ждут официанта', 429)
        # номер от гостя — тот же, что в его QR-коде: касса не примет один заказ дважды
        qid = str((body or {}).get('id') or '')
        oid = qid if re.fullmatch(r'[a-z0-9]{6,24}', qid) else str(uuid.uuid4())
        if DB.execute('SELECT 1 FROM orders WHERE id = ?', (oid,)).fetchone():
            return {'ok': True, 'id': oid, 'kassa': kassa_online()}   # повторная отправка того же заказа
        DB.execute("INSERT INTO orders (id, tbl, items, status, ts) VALUES (?, ?, ?, 'new', ?)",
                   (oid, tbl, json.dumps(items, ensure_ascii=False), now_ms()))
    push_order_async(tbl, items)
    return {'ok': True, 'id': oid, 'kassa': kassa_online()}


def get_pending():
    LAST_POLL[0] = now_ms()
    with DB_LOCK, DB:
        sweep(DB)
        rows = DB.execute("SELECT id, tbl, items, ts FROM orders WHERE status = 'new' ORDER BY ts").fetchall()
    out = []
    for oid, tbl, items, ts in rows:
        try:
            items = json.loads(items)
        except ValueError:
            items = []
        out.append({'id': oid, 't': tbl, 'items': items, 'ts': ts})
    return {'ok': True, 'orders': out}


def ack(body):
    oid = clamp_str((body or {}).get('id'), 64)
    action = clamp_str((body or {}).get('action'), 16)
    if not oid:
        raise BadRequest('нет номера заказа')
    if action not in ('accept', 'reject'):
        raise BadRequest('неизвестное действие')
    with DB_LOCK, DB:
        DB.execute('UPDATE orders SET status = ? WHERE id = ?', ('taken' if action == 'accept' else 'rejected', oid))
    return {'ok': True}


def put_menu(body):
    lst = (body or {}).get('items')
    if not isinstance(lst, list):
        raise BadRequest('нет меню')
    items = []
    for m in lst[:300]:
        m = m if isinstance(m, dict) else {}
        try:
            p = max(0.0, float(m.get('p') or 0))
        except (TypeError, ValueError):
            p = 0.0
        one = {'n': clamp_str(m.get('n'), LIMITS['nameLen']),
               'p': int(p) if p == int(p) else p,
               'c': clamp_str(m.get('c'), 40) or 'Прочее'}
        # left: сколько порций осталось. None — остаток не ведут, блюдо всегда доступно.
        one['left'] = None if m.get('left') is None else clean_qty(m.get('left'))
        if m.get('img'):
            one['img'] = clamp_str(m.get('img'), 200)
        desc = clamp_str(m.get('desc'), LIMITS['descLen'])
        if desc:
            one['desc'] = desc
        if one['n']:
            items.append(one)
    with DB_LOCK, DB:
        DB.execute('INSERT INTO menu (id, data, ts) VALUES (1, ?, ?) '
                   'ON CONFLICT(id) DO UPDATE SET data = excluded.data, ts = excluded.ts',
                   (json.dumps(items, ensure_ascii=False), now_ms()))
    return {'ok': True, 'count': len(items)}


def get_menu():
    with DB_LOCK:
        row = DB.execute('SELECT data, ts FROM menu WHERE id = 1').fetchone()
    if not row:
        return {'ok': True, 'updated': 0, 'items': [], 'kassa': kassa_online()}
    try:
        items = json.loads(row[0])
    except ValueError:
        items = []
    return {'ok': True, 'updated': row[1], 'items': items, 'kassa': kassa_online()}


def key_ok(got):
    # сравнение за постоянное время: время ответа не подсказывает, сколько символов угадано
    return bool(KASSA_KEY) and hmac.compare_digest((got or '').encode(), KASSA_KEY.encode())


KASSA_ROUTES = ('/api/pending', '/api/ack', '/api/menu', '/api/push/key', '/api/push/sub', '/api/push/test', '/api/sync')


class Handler(BaseHTTPRequestHandler):
    server_version = 'plov-kassa'
    sys_version = ''

    def log_message(self, fmt, *args):   # без IP и тел запросов: журнал systemd хранит только ошибки
        pass

    def send(self, data, status=200):
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET,POST,OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type,X-Kassa-Key')
        self.send_header('Access-Control-Max-Age', '86400')
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def bad(self, msg, status=400):
        self.send({'ok': False, 'error': msg}, status)

    def path_only(self):
        return self.path.split('?', 1)[0].rstrip('/') or '/'

    def read_json(self, limit=None):
        n = int(self.headers.get('Content-Length') or 0)
        if n > (limit or LIMITS['bodyBytes']):
            raise BadRequest('слишком большой запрос')
        raw = self.rfile.read(n) if n else b''
        try:
            return json.loads(raw.decode('utf-8') or 'null')
        except (ValueError, UnicodeDecodeError):
            raise BadRequest('это не JSON')

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET,POST,OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type,X-Kassa-Key')
        self.send_header('Access-Control-Max-Age', '86400')
        self.send_header('Content-Length', '0')
        self.end_headers()

    def route(self, method):
        path = self.path_only()
        try:
            if path == '/api/health':
                return self.send({'ok': True, 'ts': now_ms()})
            # --- гость, без ключа ---
            if path == '/api/menu' and method == 'GET':
                return self.send(get_menu())
            if path == '/api/order' and method == 'POST':
                return self.send(post_order(self.read_json()))
            # --- касса, с ключом ---
            if path in KASSA_ROUTES:
                if not key_ok(self.headers.get('X-Kassa-Key')):
                    return self.bad('нужен ключ кассы', 401)
                if path == '/api/pending':
                    return self.send(get_pending())
                if path == '/api/ack' and method == 'POST':
                    return self.send(ack(self.read_json()))
                if path == '/api/menu' and method == 'POST':
                    return self.send(put_menu(self.read_json()))
                if path == '/api/push/key':
                    if not (PUSH_OK and VAPID[0]):
                        return self.bad('на сервере нет оповещений', 501)
                    return self.send({'ok': True, 'key': b64u(pub_raw(VAPID[0]))})
                if path == '/api/push/sub' and method == 'POST':
                    return self.send(push_subscribe(self.read_json()))
                if path == '/api/sync' and method == 'GET':
                    q = urllib.parse.parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '')
                    def num(k):
                        try:
                            return int((q.get(k) or ['0'])[0])
                        except ValueError:
                            return 0
                    return self.send(sync_get(num('rs'), num('sv')))
                if path == '/api/sync' and method == 'POST':
                    return self.send(sync_post(self.read_json(LIMITS['syncBytes'])))
                if path == '/api/push/test' and method == 'POST':
                    ok, n = push_all('🔔 Проверка оповещений', 'Так будут приходить заказы гостей.', 'test')
                    return self.send({'ok': True, 'sent': ok, 'phones': n})
            return self.bad('нет такого адреса', 404)
        except BadRequest as e:
            return self.bad(str(e), e.status)
        except Exception as e:   # noqa: BLE001 — ответить, а не уронить поток
            return self.bad(str(e) or 'ошибка', 400)

    def do_GET(self):
        self.route('GET')

    def do_POST(self):
        self.route('POST')


def main():
    global DB
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8790)
    ap.add_argument('--db', default='/var/lib/plov-kassa/kassa.db')
    ap.add_argument('--vapid', default='', help='ключ подписи оповещений; по умолчанию vapid.pem рядом с базой')
    a = ap.parse_args()
    if not KASSA_KEY:
        raise SystemExit('нет KASSA_KEY в окружении')
    os.makedirs(os.path.dirname(os.path.abspath(a.db)), exist_ok=True)
    DB = sqlite3.connect(a.db, check_same_thread=False, isolation_level=None)
    DB.execute('PRAGMA journal_mode=WAL')
    DB.executescript(SCHEMA)
    DB.isolation_level = ''   # дальше — транзакции через «with DB»
    vapid_load(a.vapid or os.path.join(os.path.dirname(os.path.abspath(a.db)), 'vapid.pem'))
    if not PUSH_OK:
        print('нет библиотеки cryptography — оповещения выключены', flush=True)
    threading.Thread(target=backup_loop, args=(a.db,), daemon=True).start()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    print(f'plov-kassa слушает {a.host}:{a.port}', flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
