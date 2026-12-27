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
import hashlib
import re
import hmac
import secrets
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
CREATE TABLE IF NOT EXISTS sync_log (
  ts   INTEGER NOT NULL,
  m    TEXT    NOT NULL,
  dev  TEXT,
  ver  TEXT,
  ua   TEXT,
  ip   TEXT,
  info TEXT
);
CREATE TABLE IF NOT EXISTS menu (
  id   INTEGER PRIMARY KEY CHECK (id = 1),
  data TEXT    NOT NULL,
  ts   INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS web_orders (
  id     TEXT PRIMARY KEY,          -- секрет: по нему гость видит свой заказ
  num    INTEGER NOT NULL,          -- короткий номер для разговора «заказ №7»
  data   TEXT    NOT NULL,          -- всё остальное: вид, когда, блюда, контакты, оплата, статус
  shot   BLOB,                      -- скриншот оплаты (jpeg/png, до 1 МБ)
  ts     INTEGER NOT NULL,
  upd    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_web_upd ON web_orders(upd);
CREATE TABLE IF NOT EXISTS guests (
  phone  TEXT PRIMARY KEY,
  data   TEXT    NOT NULL           -- имя, адреса, сколько заказов, «доверяю — можно наличными»
);
CREATE TABLE IF NOT EXISTS kv (
  k TEXT PRIMARY KEY,
  v TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS receipt_log (   -- распознавания фото чеков площадок: сколько стоили, удачно ли
  ts INTEGER NOT NULL, ms INTEGER, model TEXT, inp INTEGER, out INTEGER, usd REAL, ok INTEGER, info TEXT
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


# Журнал общей базы (20.12.2026): какая копия кассы (dev — номер устройства, ver — версия кассы) что прислала.
# Повод: правки «откатывались» — старая копия кассы перебивала новую. Храним последние 5000 строк.
# Касса старше MIN_SYNC_VER писать в общую базу не может (читать — может): старое не вернётся.
MIN_SYNC_VER = '2026-12-20.2'


def ver_tuple(v):
    # '2026-12-20.10' > '2026-12-20.2': сравниваем числа, а не текст; нет версии — самая старая
    return tuple(int(x) for x in re.findall(r'\d+', v or '')) or (0,)


def sync_log_add(m, dev, ver, ua, ip, info):
    try:
        with DB_LOCK, DB:
            DB.execute('INSERT INTO sync_log (ts, m, dev, ver, ua, ip, info) VALUES (?, ?, ?, ?, ?, ?, ?)',
                       (now_ms(), m, dev, ver, ua, ip, json.dumps(info, ensure_ascii=False)[:4000]))
            n = DB.execute('SELECT COUNT(*) FROM sync_log').fetchone()[0]
            if n > 5500:
                DB.execute('DELETE FROM sync_log WHERE rowid IN (SELECT rowid FROM sync_log ORDER BY ts LIMIT ?)', (n - 5000,))
    except Exception:
        pass


def sync_summary(body):
    body = body or {}
    recs = body.get('recs') or []
    st = body.get('state')
    out = {'recs': len(recs) if isinstance(recs, list) else 0,
           'uids': [str((r or {}).get('uid'))[:40] for r in (recs if isinstance(recs, list) else [])[:6]]}
    if isinstance(st, dict):
        menu = st.get('menu') or []
        out['state'] = {'sv': body.get('sv'),
                        'open': sorted((st.get('open') or {}).keys()),
                        'manty': [m.get('n') for m in menu if isinstance(m, dict) and 'Мант' in str(m.get('n'))],
                        'shiftStart': st.get('shiftStart')}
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
    """Копия базы раз в сутки рядом с ней (kassa-ГГГГММДД.db), хранится 30 последних."""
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
                for f in olds[:-30]:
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


# Фото блюд для гостей — прямо из общей базы кассы (Рашид 27.12.2026: «такими же, как в кассе»).
# Метка фото = начало sha1 содержимого; наружу отдаются только картинки блюд и только по метке.
PHOTOS = {'ver': None, 'names': {}, 'files': {}}


def dish_photos():
    with DB_LOCK:
        row = DB.execute('SELECT ver FROM sync_state WHERE id = 1').fetchone()
        if not row or row[0] == PHOTOS['ver']:
            return PHOTOS
        ver, data = DB.execute('SELECT ver, data FROM sync_state WHERE id = 1').fetchone()
    names, files = {}, {}
    try:
        menu = json.loads(data).get('menu') or []
    except (ValueError, AttributeError):
        menu = []
    for m in menu:
        img = m.get('img') if isinstance(m, dict) else None
        hit = re.fullmatch(r'data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/]+={0,2})', img) if isinstance(img, str) else None
        if not hit:
            continue
        try:
            raw = base64.b64decode(hit.group(2), validate=True)
        except ValueError:
            continue
        pid = hashlib.sha1(raw).hexdigest()[:12]
        names[clamp_str(m.get('n'), LIMITS['nameLen'])] = pid
        files[pid] = ('image/' + hit.group(1), raw)
    PHOTOS.update(names=names, files=files, ver=ver)
    return PHOTOS


def get_menu():
    with DB_LOCK:
        row = DB.execute('SELECT data, ts FROM menu WHERE id = 1').fetchone()
    if not row:
        return {'ok': True, 'updated': 0, 'items': [], 'kassa': kassa_online(), 'pays': web_pays_available()}
    try:
        items = json.loads(row[0])
    except ValueError:
        items = []
    ph = dish_photos()['names']
    for m in items:
        if m.get('n') in ph:
            m['ph'] = ph[m['n']]
    return {'ok': True, 'updated': row[1], 'items': items, 'kassa': kassa_online(), 'pays': web_pays_available()}


# ---------- Заказы из приложения: доставка и самовывоз (часть 2, план одобрен Рашидом 18.12.2026) ----------
# Гость: «доставка / самовывоз», на сегодня (как можно скорее или ко времени) или на завтра.
# Цены гость не присылает — сервер считает по меню, которое выложила касса.
# Порядок: new → касса «Принять» (для доставки — вписывает цену курьера, она в счёт гостя) → acc
#   → гость платит и шлёт скриншот → shot → касса «Оплачено» → paid → cook → courier / ready → done.
#   Наличные (самовывоз; доставка — только «доверенным»): acc → cook → … без скриншота.
#   cancel — отменил гость (пока не оплачен) или отклонила касса.
# Реквизиты оплаты (QR WeChat/Alipay, таджикская карта, курс сомони) лежат только здесь, в базе сервера;
# гость видит их только для своего принятого заказа.
WEB = {
    'keepMs': 30 * 24 * HOUR_MS,     # заказы и скриншоты храним 30 дней
    'shotBytes': 1024 * 1024,
    'activePerPhone': 3,
    'perHour': 60,                   # всего новых заказов в час — защита от засорения
    'bigCash': 200,                  # от этой суммы еды — только предоплата (кроме «доверенных»)
    'qrBytes': 400 * 1024,           # картинка QR оплаты
}
WEB_KINDS = ('del', 'pick')
WEB_PAYS = ('wechat', 'alipay', 'card', 'cash')
WEB_STATUS = ('new', 'acc', 'shot', 'paid', 'cook', 'courier', 'ready', 'done', 'cancel')
WEB_LANGS = ('ru', 'uz', 'tg', 'en', 'zh', 'es', 'fr', 'pt')


def kv_get(k, dflt=None):
    with DB_LOCK:
        row = DB.execute('SELECT v FROM kv WHERE k = ?', (k,)).fetchone()
    return json.loads(row[0]) if row else dflt


def kv_set(k, v):
    with DB_LOCK, DB:
        DB.execute('INSERT INTO kv (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v',
                   (k, json.dumps(v, ensure_ascii=False)))


def web_settings():
    return kv_get('web', {}) or {}


def web_pays_available(st=None):
    st = st if st is not None else web_settings()
    return {'wechat': bool(st.get('wechat')), 'alipay': bool(st.get('alipay')),
            'card': bool(st.get('card') and st.get('rate'))}


def clean_phone(v):
    v = re.sub(r'[^\d+]', '', str(v or ''))[:20]
    v = v[:1] + v[1:].replace('+', '')
    return v if 6 <= len(v.lstrip('+')) <= 16 else ''


def menu_prices():
    with DB_LOCK:
        row = DB.execute('SELECT data FROM menu WHERE id = 1').fetchone()
    try:
        items = json.loads(row[0]) if row else []
    except ValueError:
        items = []
    return {m.get('n'): m for m in items if m.get('n')}


def guest_get(phone):
    with DB_LOCK:
        row = DB.execute('SELECT data FROM guests WHERE phone = ?', (phone,)).fetchone()
    return json.loads(row[0]) if row else {}


def guest_put(phone, g):
    with DB_LOCK, DB:
        DB.execute('INSERT INTO guests (phone, data) VALUES (?, ?) ON CONFLICT(phone) DO UPDATE SET data = excluded.data',
                   (phone, json.dumps(g, ensure_ascii=False)))


def web_sweep(c):
    c.execute('DELETE FROM web_orders WHERE upd < ?', (now_ms() - WEB['keepMs'],))


def web_row(oid):
    with DB_LOCK:
        row = DB.execute('SELECT id, num, data, shot IS NOT NULL, ts, upd FROM web_orders WHERE id = ?', (oid,)).fetchone()
    if not row:
        raise BadRequest('заказ не найден', 404)
    d = json.loads(row[2])
    d.update({'id': row[0], 'num': row[1], 'hasShot': bool(row[3]), 'ts': row[4], 'upd': row[5]})
    return d


def web_save(d, shot=None):
    keep = {k: v for k, v in d.items() if k not in ('id', 'num', 'hasShot', 'ts', 'upd')}
    with DB_LOCK, DB:
        if shot is None:
            DB.execute('UPDATE web_orders SET data = ?, upd = ? WHERE id = ?',
                       (json.dumps(keep, ensure_ascii=False), now_ms(), d['id']))
        else:
            DB.execute('UPDATE web_orders SET data = ?, shot = ?, upd = ? WHERE id = ?',
                       (json.dumps(keep, ensure_ascii=False), shot, now_ms(), d['id']))


def web_total(d):
    return round((d.get('food') or 0) + (d.get('fee') or 0), 2)


def web_order_new(body):
    b = body or {}
    kind = clamp_str(b.get('kind'), 8)
    if kind not in WEB_KINDS:
        raise BadRequest('неизвестный вид заказа')
    day = clamp_str(b.get('day'), 10)
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day):
        raise BadRequest('неверная дата')
    try:
        dts = time.mktime(time.strptime(day, '%Y-%m-%d'))
    except ValueError:
        raise BadRequest('неверная дата')
    if not -2 * 86400 <= dts - time.time() <= 3 * 86400:
        raise BadRequest('заказ принимаем на сегодня и на завтра')
    tm = clamp_str(b.get('time'), 5)
    if tm != 'asap' and not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', tm):
        raise BadRequest('неверное время')
    phone = clean_phone(b.get('phone'))
    if not phone:
        raise BadRequest('нужен номер телефона', 422)
    name = clamp_str(b.get('name'), 60)
    addr = clamp_str(b.get('addr'), 300)
    if kind == 'del' and len(addr) < 5:
        raise BadRequest('нужен адрес доставки', 422)
    pay = clamp_str(b.get('pay'), 8)
    if pay not in WEB_PAYS:
        raise BadRequest('выберите оплату')
    avail = web_pays_available()
    if pay != 'cash' and not avail.get(pay):
        raise BadRequest('этот способ оплаты сейчас недоступен', 422)
    if pay == 'card' and kind != 'del':
        raise BadRequest('перевод на карту — только для доставки', 422)
    prices = menu_prices()
    items, food = [], 0.0
    for it in clean_items(b.get('items')):
        m = prices.get(it['n'])
        if not m:
            continue   # блюда нет в меню кассы — не берём
        p = float(m.get('p') or 0)
        it['p'] = int(p) if p == int(p) else p
        items.append(it)
        food += p * it['q']
    if not items:
        raise BadRequest('пустой заказ')
    food = round(food, 2)
    g = guest_get(phone)
    trusted = bool(g.get('trust'))
    if pay == 'cash' and not trusted:
        if kind == 'del':
            raise BadRequest('cash_del', 422)   # гость покажет понятный текст на своём языке
        if food >= WEB['bigCash']:
            raise BadRequest('cash_big', 422)
    geo = b.get('geo') if isinstance(b.get('geo'), dict) else None
    if geo:
        try:
            geo = {'lat': round(float(geo['lat']), 6), 'lng': round(float(geo['lng']), 6),
                   'acc': int(float(geo.get('acc') or 0))}
            if not (-90 <= geo['lat'] <= 90 and -180 <= geo['lng'] <= 180):
                geo = None
        except (KeyError, TypeError, ValueError):
            geo = None
    lang = clamp_str(b.get('lang'), 2)
    d = {'kind': kind, 'day': day, 'time': tm, 'items': items, 'food': food, 'fee': 0 if kind == 'pick' else None,
         'name': name, 'phone': phone, 'addr': addr if kind == 'del' else '', 'geo': geo,
         'comment': clamp_str(b.get('comment'), 300), 'lang': lang if lang in WEB_LANGS else 'ru',
         'pay': pay, 'status': 'new', 'msg': '', 'hist': [['new', now_ms()]]}
    t = now_ms()
    with DB_LOCK, DB:
        web_sweep(DB)
        if DB.execute('SELECT COUNT(*) FROM web_orders WHERE ts > ?', (t - HOUR_MS,)).fetchone()[0] >= WEB['perHour']:
            raise BadRequest('слишком много заказов, попробуйте позже', 429)
        act = 0
        for (raw,) in DB.execute('SELECT data FROM web_orders WHERE ts > ?', (t - 3 * 86400 * 1000,)):
            x = json.loads(raw)
            if x.get('phone') == phone and x.get('status') not in ('done', 'cancel'):
                act += 1
        if act >= WEB['activePerPhone']:
            raise BadRequest('too_many', 429)
        num = DB.execute('SELECT COALESCE(MAX(num), 0) FROM web_orders WHERE ts > ?', (t - 20 * HOUR_MS,)).fetchone()[0] + 1
        oid = secrets.token_urlsafe(12)
        DB.execute('INSERT INTO web_orders (id, num, data, ts, upd) VALUES (?, ?, ?, ?, ?)',
                   (oid, num, json.dumps(d, ensure_ascii=False), t, t))
    g.update({'name': name or g.get('name', ''), 'n': int(g.get('n') or 0) + 1, 'last': t})
    if addr and kind == 'del':
        adr = [a for a in (g.get('addrs') or []) if a != addr]
        g['addrs'] = ([addr] + adr)[:5]
    guest_put(phone, g)
    what = '🚚 Доставка' if kind == 'del' else '🏃 Самовывоз'
    # кафе в Китае (UTC+8), сервер — в Ташкенте: «сегодня» считаем по часам кафе
    when = ('сегодня' if day == time.strftime('%Y-%m-%d', time.gmtime(time.time() + 8 * 3600)) else day) + \
        (' как можно скорее' if tm == 'asap' else ' к ' + tm)
    threading.Thread(target=push_all, args=(f'{what} №{num} — {food:g} ¥', f'{when}. ' + ', '.join(
        f"{i['n']} ×{i['q']}" for i in items)[:150], f'web-{oid}'), daemon=True).start()
    return {'ok': True, 'id': oid, 'num': num}


def web_public(d, with_pay=True):
    """Что видит гость: без чужих данных, с реквизитами — только для принятого заказа с предоплатой."""
    out = {k: d.get(k) for k in ('num', 'kind', 'day', 'time', 'items', 'food', 'fee', 'pay', 'status', 'msg',
                                  'name', 'addr', 'ts', 'hasShot')}
    out['total'] = web_total(d) if d.get('fee') is not None else None
    if with_pay and d.get('status') in ('acc', 'shot') and d.get('pay') != 'cash':
        st = web_settings()
        if d['pay'] in ('wechat', 'alipay'):
            out['payQr'] = st.get(d['pay']) or ''
        elif d['pay'] == 'card':
            rate = float(st.get('rate') or 0)
            out['card'] = {'num': st.get('card') or '', 'holder': st.get('holder') or '', 'bank': st.get('bank') or '',
                           'somoni': round(web_total(d) * rate, 2) if rate else None, 'rate': rate}
    return out


def web_status(oid):
    return {'ok': True, 'order': web_public(web_row(oid))}


def web_shot(body):
    b = body or {}
    d = web_row(clamp_str(b.get('id'), 40))
    if d['status'] not in ('acc', 'shot') or d.get('pay') == 'cash':
        raise BadRequest('сейчас скриншот не нужен', 409)
    img = str(b.get('img') or '')
    m = re.fullmatch(r'data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=]+)', img)
    if not m:
        raise BadRequest('это не картинка')
    raw = base64.b64decode(m.group(2))
    if len(raw) > WEB['shotBytes']:
        raise BadRequest('картинка больше 1 МБ')
    d['status'] = 'shot'
    d['hist'].append(['shot', now_ms()])
    web_save(d, shot=('data:image/%s;base64,' % m.group(1)) + m.group(2))
    threading.Thread(target=push_all, args=(f'💳 Оплата заказа №{d["num"]}', f'Гость прислал скриншот: {web_total(d):g} ¥. '
                                            'Проверьте поступление и нажмите «Оплачено».', f'web-{d["id"]}'),
                     daemon=True).start()
    return {'ok': True, 'order': web_public(web_row(d['id']))}


def web_cancel(body):
    d = web_row(clamp_str((body or {}).get('id'), 40))
    if d['status'] not in ('new', 'acc'):
        raise BadRequest('заказ уже оплачен или готовится — позвоните в кафе', 409)
    d['status'] = 'cancel'
    d['msg'] = d.get('msg') or ''
    d['hist'].append(['cancel-guest', now_ms()])
    web_save(d)
    threading.Thread(target=push_all, args=(f'✕ Гость отменил заказ №{d["num"]}', '', f'web-{d["id"]}'), daemon=True).start()
    return {'ok': True, 'order': web_public(web_row(d['id']))}


# --- касса ---
def web_list():
    LAST_POLL[0] = now_ms()
    with DB_LOCK, DB:
        web_sweep(DB)
        rows = DB.execute('SELECT id, num, data, shot IS NOT NULL, ts, upd FROM web_orders '
                          'WHERE upd > ? ORDER BY ts', (now_ms() - 3 * 86400 * 1000,)).fetchall()
    out = []
    for r in rows:
        d = json.loads(r[2])
        d.update({'id': r[0], 'num': r[1], 'hasShot': bool(r[3]), 'ts': r[4], 'upd': r[5]})
        g = guest_get(d.get('phone') or '')
        d['guest'] = {'n': g.get('n', 0), 'trust': bool(g.get('trust'))}
        out.append(d)
    st = web_settings()
    return {'ok': True, 'orders': out,
            'settings': dict({k: st.get(k, '') for k in ('card', 'holder', 'bank', 'rate')},
                             wechat=bool(st.get('wechat')), alipay=bool(st.get('alipay')))}


def web_get_shot(oid):
    with DB_LOCK:
        row = DB.execute('SELECT shot FROM web_orders WHERE id = ?', (oid,)).fetchone()
    if not row:
        raise BadRequest('заказ не найден', 404)
    return {'ok': True, 'img': row[0] or ''}


def web_set(body):
    b = body or {}
    d = web_row(clamp_str(b.get('id'), 40))
    if 'fee' in b:
        try:
            fee = round(max(0.0, min(500.0, float(b.get('fee')))), 2)
        except (TypeError, ValueError):
            raise BadRequest('неверная цена доставки')
        d['fee'] = int(fee) if fee == int(fee) else fee
    if 'msg' in b:
        d['msg'] = clamp_str(b.get('msg'), 200)
    st = clamp_str(b.get('status'), 8)
    if st:
        if st not in WEB_STATUS:
            raise BadRequest('неизвестный статус')
        if st == 'acc' and d.get('kind') == 'del' and d.get('fee') is None:
            raise BadRequest('сначала впишите цену доставки')
        d['status'] = st
        d['hist'].append([st, now_ms()])
    web_save(d)
    return {'ok': True, 'order': web_row(d['id'])}


def web_set_settings(body):
    b = body or {}
    st = web_settings()
    for k in ('card', 'holder', 'bank'):
        if k in b:
            st[k] = clamp_str(b.get(k), 60)
    if 'rate' in b:
        try:
            st['rate'] = max(0.0, min(100.0, float(b.get('rate') or 0)))
        except (TypeError, ValueError):
            raise BadRequest('неверный курс')
    for k in ('wechat', 'alipay'):
        if k in b:
            v = str(b.get(k) or '')
            if v and not re.fullmatch(r'data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+', v):
                raise BadRequest('QR — не картинка')
            if len(v) > WEB['qrBytes'] * 4 // 3 + 40:
                raise BadRequest('картинка QR слишком большая')
            st[k] = v
    kv_set('web', st)
    return {'ok': True, 'pays': web_pays_available(st)}


def web_trust(body):
    phone = clean_phone((body or {}).get('phone'))
    if not phone:
        raise BadRequest('нет телефона')
    g = guest_get(phone)
    g['trust'] = bool((body or {}).get('trust'))
    guest_put(phone, g)
    return {'ok': True, 'trust': g['trust']}


# --- фото чека площадки (Meituan, Ele.me, JD, Douyin): распознаёт Claude, официант проверяет и подтверждает ---
# Рашид 21.12.2026: «как получить автоматом заказы с Meituan… чтобы не вручную». Открытой выгрузки заказов
# для одного кафе у Meituan нет, принтер текст заказов не отдаёт — поэтому фото чека.
# Ключ — переменная окружения ANTHROPIC_API_KEY (тот же файл /etc/plov-kassa.env). Нет ключа или библиотеки — 501.
try:
    import anthropic
    AI_OK = True
except ImportError:
    AI_OK = False

RECEIPT = {
    'model': os.environ.get('RECEIPT_MODEL', 'claude-opus-5-5'),
    'imgBytes': 1_600_000,   # касса сжимает фото до ~1600 px, обычно 200–500 КБ
    'perHour': 60,           # защита от случайного цикла: не больше 60 распознаваний в час
    'menuMax': 200,
}
# цена за 1 млн токенов, $: вход / выход — для журнала расходов
RECEIPT_PRICE = {'claude-opus-5-5': (4.0, 20.0), 'claude-sonnet-5-5': (2.0, 10.0), 'claude-haiku-5-5': (0.1, 0.5)}
RECEIPT_TIMES = []
RECEIPT_LOCK = threading.Lock()

RECEIPT_PROMPT = """На фото — заказ кафе «Центр плова» (Цзиньхуа, Китай) с площадки доставки: напечатанный чек \
облачного принтера или экран приложения Meituan (美团), Ele.me (饿了么), JD (京东) или Douyin (抖音).

Нужно для учёта: какие блюда кафе ушли в этом заказе и сколько порций.

- items — каждая позиция заказа: raw — название как напечатано (с размером/вариантом, если есть), qty — количество \
(×2, x2, 2份 → 2), price — цена позиции из чека (0, если не видно).
- dish — блюдо из меню кафе (список ниже), которому соответствует позиция. Сопоставляй по смыслу: \
手抓饭/抓饭/羊肉抓饭 — плов, 馕 — лепёшка, 烤包子 — самса и т. п. Если не уверен — пустая строка, официант выберет сам.
- Набор (套餐) из нескольких блюд раздели на отдельные позиции с одним и тем же raw.
- Не включай в items упаковку (餐盒费, 打包费), доставку (配送费), приборы (餐具), скидки (满减, 优惠, 红包).
- order_no — полный номер заказа (订单号 / 订单编号), seq — номер заказа за день (#12 → "12"). Не видно — пустая строка.
- total — сколько получает кафе (商家实收, 预计收入, 本单收入), иначе сколько заплатил гость (实付); не видно — 0.
- not_receipt — true, если на фото не заказ (размыто, другое). Тогда items пустой, в note коротко по-русски, что не так.
- note — коротко по-русски, если что-то не прочиталось (иначе пустая строка). Ничего не выдумывай: \
чего нет на фото, того нет в ответе.

Меню кафе (dish берётся только отсюда):
{menu}
{aliases}"""


def receipt_schema(menu):
    return {
        'type': 'object',
        'properties': {
            'platform': {'type': 'string', 'enum': ['meituan', 'eleme', 'jd', 'douyin', 'other']},
            'order_no': {'type': 'string'},
            'seq': {'type': 'string'},
            'total': {'type': 'number'},
            'items': {'type': 'array', 'items': {
                'type': 'object',
                'properties': {
                    'raw': {'type': 'string'},
                    'qty': {'type': 'number'},
                    'price': {'type': 'number'},
                    'dish': {'type': 'string', 'enum': [''] + menu},
                },
                'required': ['raw', 'qty', 'price', 'dish'],
                'additionalProperties': False,
            }},
            'not_receipt': {'type': 'boolean'},
            'note': {'type': 'string'},
        },
        'required': ['platform', 'order_no', 'seq', 'total', 'items', 'not_receipt', 'note'],
        'additionalProperties': False,
    }


def receipt_log_add(ms, model, inp, out, ok, info):
    pr = RECEIPT_PRICE.get(model, (4.0, 20.0))
    usd = round(inp * pr[0] / 1e6 + out * pr[1] / 1e6, 5)
    try:
        with DB_LOCK, DB:
            DB.execute('INSERT INTO receipt_log(ts, ms, model, inp, out, usd, ok, info) VALUES (?,?,?,?,?,?,?,?)',
                       (now_ms(), ms, model, inp, out, usd, 1 if ok else 0, json.dumps(info, ensure_ascii=False)[:2000]))
    except sqlite3.Error:
        pass
    return usd


def receipt_read(body):
    if not AI_OK or not os.environ.get('ANTHROPIC_API_KEY'):
        raise BadRequest('на сервере не настроено распознавание чеков', 501)
    b = body or {}
    img = str(b.get('img') or '')
    m = re.fullmatch(r'data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=]+)', img)
    if not m:
        raise BadRequest('это не картинка')
    if len(m.group(2)) * 3 // 4 > RECEIPT['imgBytes']:
        raise BadRequest('фото слишком большое')
    menu = []
    for n in (b.get('menu') or [])[:RECEIPT['menuMax']]:
        n = clamp_str(n, LIMITS['nameLen']).strip()
        if n and n not in menu:
            menu.append(n)
    if not menu:
        raise BadRequest('нет меню')
    aliases = []
    al = b.get('aliases') if isinstance(b.get('aliases'), dict) else {}
    for raw, dish in list(al.items())[:300]:
        raw, dish = clamp_str(raw, 80).strip(), clamp_str(dish, LIMITS['nameLen']).strip()
        if raw and dish in menu:
            aliases.append(f'{raw} → {dish}')
    t = time.time()
    with RECEIPT_LOCK:
        RECEIPT_TIMES[:] = [x for x in RECEIPT_TIMES if t - x < 3600]
        if len(RECEIPT_TIMES) >= RECEIPT['perHour']:
            raise BadRequest('слишком много фото за час — подождите', 429)
        RECEIPT_TIMES.append(t)
    prompt = RECEIPT_PROMPT.format(
        menu='\n'.join('- ' + n for n in menu),
        aliases=('\nУже подтверждённые официантом соответствия (raw → блюдо):\n' + '\n'.join(aliases)) if aliases else '')
    model = RECEIPT['model']
    client = anthropic.Anthropic(timeout=100.0, max_retries=1)
    t0 = time.time()
    try:
        resp = client.beta.messages.create(
            model=model,
            max_tokens=16000,
            betas=['server-side-fallback-2026-07-01'],
            fallbacks='default',
            output_config={'effort': 'low', 'format': {'type': 'json_schema', 'schema': receipt_schema(menu)}},
            messages=[{'role': 'user', 'content': [
                {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/' + m.group(1), 'data': m.group(2)}},
                {'type': 'text', 'text': prompt},
            ]}],
        )
    except anthropic.RateLimitError:
        receipt_log_add(int((time.time() - t0) * 1000), model, 0, 0, False, {'err': 'rate'})
        raise BadRequest('распознавание перегружено — попробуйте через минуту', 503)
    except anthropic.APIStatusError as e:
        receipt_log_add(int((time.time() - t0) * 1000), model, 0, 0, False, {'err': e.status_code})
        raise BadRequest('распознавание не ответило (%s)' % e.status_code, 502)
    except anthropic.APIConnectionError:
        receipt_log_add(int((time.time() - t0) * 1000), model, 0, 0, False, {'err': 'conn'})
        raise BadRequest('нет связи с распознаванием — попробуйте ещё раз', 502)
    ms = int((time.time() - t0) * 1000)
    u = resp.usage
    inp = (u.input_tokens or 0) + (getattr(u, 'cache_creation_input_tokens', 0) or 0) + (getattr(u, 'cache_read_input_tokens', 0) or 0)
    out = u.output_tokens or 0
    if resp.stop_reason == 'refusal':
        receipt_log_add(ms, model, inp, out, False, {'err': 'refusal'})
        raise BadRequest('распознавание отказалось читать это фото', 422)
    text = next((blk.text for blk in resp.content if blk.type == 'text'), '')
    try:
        data = json.loads(text)
    except ValueError:
        receipt_log_add(ms, model, inp, out, False, {'err': 'json', 'stop': resp.stop_reason})
        raise BadRequest('не удалось разобрать ответ распознавания', 502)
    items = []
    for it in (data.get('items') or [])[:LIMITS['items']]:
        try:
            q = round(float(it.get('qty') or 0) * 2) / 2
            p = float(it.get('price') or 0)
        except (TypeError, ValueError):
            continue
        if not 0 < q <= 99:
            continue
        d = str(it.get('dish') or '')
        items.append({'raw': clamp_str(it.get('raw'), 80), 'qty': q, 'price': p, 'dish': d if d in menu else ''})
    res = {
        'ok': True,
        'platform': data.get('platform') if data.get('platform') in ('meituan', 'eleme', 'jd', 'douyin') else 'other',
        'order_no': clamp_str(data.get('order_no'), 40).strip(),
        'seq': clamp_str(data.get('seq'), 10).strip().lstrip('#'),
        'total': float(data.get('total') or 0),
        'items': items,
        'not_receipt': bool(data.get('not_receipt')),
        'note': clamp_str(data.get('note'), 200),
        'ms': ms,
    }
    res['usd'] = receipt_log_add(ms, resp.model or model, inp, out, True,
                                 {'n': len(items), 'unmatched': sum(1 for x in items if not x['dish']),
                                  'platform': res['platform'], 'not_receipt': res['not_receipt']})
    return res


def key_ok(got):
    # сравнение за постоянное время: время ответа не подсказывает, сколько символов угадано
    return bool(KASSA_KEY) and hmac.compare_digest((got or '').encode(), KASSA_KEY.encode())


KASSA_ROUTES = ('/api/pending', '/api/ack', '/api/menu', '/api/push/key', '/api/push/sub', '/api/push/test', '/api/sync',
                '/api/web/list', '/api/web/set', '/api/web/kshot', '/api/web/settings', '/api/web/trust', '/api/receipt')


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
        self.send_header('Access-Control-Allow-Headers', 'Content-Type,X-Kassa-Key,X-Ver,X-Dev')
        self.send_header('Access-Control-Max-Age', '86400')
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def send_image(self, mime, raw):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Content-Type', mime)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'public, max-age=31536000, immutable')   # метка меняется вместе с фото
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def bad(self, msg, status=400):
        self.send({'ok': False, 'error': msg}, status)

    def path_only(self):
        return self.path.split('?', 1)[0].rstrip('/') or '/'

    def query(self, k):
        q = urllib.parse.parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '')
        return clamp_str((q.get(k) or [''])[0], 64)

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
        self.send_header('Access-Control-Allow-Headers', 'Content-Type,X-Kassa-Key,X-Ver,X-Dev')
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
            if path.startswith('/api/photo/') and method == 'GET':
                hit = dish_photos()['files'].get(path[len('/api/photo/'):])
                return self.send_image(*hit) if hit else self.bad('нет такого фото', 404)
            if path == '/api/order' and method == 'POST':
                return self.send(post_order(self.read_json()))
            if path == '/api/web/order' and method == 'POST':
                return self.send(web_order_new(self.read_json()))
            if path == '/api/web/status' and method == 'GET':
                return self.send(web_status(self.query('id')))
            if path == '/api/web/shot' and method == 'POST':
                return self.send(web_shot(self.read_json(WEB['shotBytes'] * 4 // 3 + 4096)))
            if path == '/api/web/cancel' and method == 'POST':
                return self.send(web_cancel(self.read_json()))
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
                if path == '/api/sync':
                    dev = clamp_str(self.headers.get('X-Dev') or '', 40)
                    ver = clamp_str(self.headers.get('X-Ver') or '', 20)
                    ua = clamp_str(self.headers.get('User-Agent') or '', 160)
                    ip = clamp_str((self.headers.get('X-Forwarded-For') or '').split(',')[0].strip(), 60)
                if path == '/api/sync' and method == 'GET':
                    q = urllib.parse.parse_qs(self.path.split('?', 1)[1] if '?' in self.path else '')
                    def num(k):
                        try:
                            return int((q.get(k) or ['0'])[0])
                        except ValueError:
                            return 0
                    res = sync_get(num('rs'), num('sv'))
                    sync_log_add('get', dev, ver, ua, ip, {'rs': num('rs'), 'sv': num('sv'), 'got': len(res.get('recs') or []),
                                                          'state': res.get('state') is not None})
                    return self.send(res)
                if path == '/api/sync' and method == 'POST':
                    body = self.read_json(LIMITS['syncBytes'])
                    info = sync_summary(body)
                    if MIN_SYNC_VER and ver_tuple(ver) < ver_tuple(MIN_SYNC_VER):
                        info['refused'] = 'old'
                        sync_log_add('post', dev, ver, ua, ip, info)
                        return self.bad('Касса устарела: «⚙️ Данные» → «🔄 Обновить приложение»', 426)
                    res = sync_post(body)
                    info['res'] = {k: res.get(k) for k in ('applied', 'conflict', 'sv')}
                    sync_log_add('post', dev, ver, ua, ip, info)
                    return self.send(res)
                if path == '/api/web/list' and method == 'GET':
                    return self.send(web_list())
                if path == '/api/web/set' and method == 'POST':
                    return self.send(web_set(self.read_json()))
                if path == '/api/web/kshot' and method == 'GET':
                    return self.send(web_get_shot(self.query('id')))
                if path == '/api/web/settings' and method == 'POST':
                    return self.send(web_set_settings(self.read_json(WEB['qrBytes'] * 3)))
                if path == '/api/web/trust' and method == 'POST':
                    return self.send(web_trust(self.read_json()))
                if path == '/api/receipt' and method == 'POST':
                    return self.send(receipt_read(self.read_json(RECEIPT['imgBytes'] * 4 // 3 + 64 * 1024)))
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
