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
import re
import hmac
import json
import os
import sqlite3
import threading
import time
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
}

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


KASSA_ROUTES = ('/api/pending', '/api/ack', '/api/menu')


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

    def read_json(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > LIMITS['bodyBytes']:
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
    a = ap.parse_args()
    if not KASSA_KEY:
        raise SystemExit('нет KASSA_KEY в окружении')
    os.makedirs(os.path.dirname(os.path.abspath(a.db)), exist_ok=True)
    DB = sqlite3.connect(a.db, check_same_thread=False, isolation_level=None)
    DB.execute('PRAGMA journal_mode=WAL')
    DB.executescript(SCHEMA)
    DB.isolation_level = ''   # дальше — транзакции через «with DB»
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    print(f'plov-kassa слушает {a.host}:{a.port}', flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
