import json
import socket
import threading
import sqlite3
from datetime import datetime

HOST = "127.0.0.1"
PORT = 5050
DB = "aquarium.db"

clients = set()
clients_lock = threading.Lock()

DEFAULTS = {
    "temp_min": 24.0,
    "temp_max": 27.0,
    "ph_min": 6.8,
    "ph_max": 7.6,
    "level_min": 35.0,   
    "light_start": 8,      
    "light_end": 20        
}

def now_ts():
    return datetime.now().isoformat(timespec="seconds")

def init_db():
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS readings(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            temp REAL NOT NULL,
            ph REAL NOT NULL,
            level REAL NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS state(
            id INTEGER PRIMARY KEY CHECK(id=1),
            heater INTEGER NOT NULL,
            pump INTEGER NOT NULL,
            light INTEGER NOT NULL,
            feeder INTEGER NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS config(
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    cur.execute("INSERT OR IGNORE INTO state(id, heater, pump, light, feeder, updated_at) VALUES (1, 0, 1, 0, 0, ?)", (now_ts(),))
    for k,v in DEFAULTS.items():
        cur.execute("INSERT OR IGNORE INTO config(key,value) VALUES(?,?)", (k, str(v)))
    con.commit()
    con.close()

def cfg_get(key: str):
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("SELECT value FROM config WHERE key=?", (key,))
    row = cur.fetchone()
    con.close()
    if not row:
        return None
    try:
        if "." in row[0]:
            return float(row[0])
        return int(row[0])
    except:
        return row[0]

def cfg_set(key: str, value):
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("INSERT INTO config(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
    con.commit()
    con.close()

def state_get():
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("SELECT heater,pump,light,feeder,updated_at FROM state WHERE id=1")
    row = cur.fetchone()
    con.close()
    if not row:
        return {"heater":0,"pump":1,"light":0,"feeder":0,"updated_at":now_ts()}
    return {"heater":bool(row[0]), "pump":bool(row[1]), "light":bool(row[2]), "feeder":bool(row[3]), "updated_at":row[4]}

def state_set(**kwargs):
    cur_state = state_get()
    cur_state.update(kwargs)
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("""
        UPDATE state
        SET heater=?, pump=?, light=?, feeder=?, updated_at=?
        WHERE id=1
    """, (
        1 if cur_state["heater"] else 0,
        1 if cur_state["pump"] else 0,
        1 if cur_state["light"] else 0,
        1 if cur_state["feeder"] else 0,
        now_ts()
    ))
    con.commit()
    con.close()

def save_reading(temp, ph, level):
    con = sqlite3.connect(DB)
    cur = con.cursor()
    cur.execute("INSERT INTO readings(ts,temp,ph,level) VALUES (?,?,?,?)", (now_ts(), float(temp), float(ph), float(level)))
    con.commit()
    con.close()

def broadcast(obj: dict):
    msg = (json.dumps(obj) + "\n").encode()
    dead = []
    with clients_lock:
        for c in clients:
            try:
                c.sendall(msg)
            except:
                dead.append(c)
        for c in dead:
            clients.discard(c)

def compute_control(reading):
    temp = float(reading["temp"])
    ph = float(reading["ph"])
    level = float(reading["level"])

    temp_min = float(cfg_get("temp_min"))
    temp_max = float(cfg_get("temp_max"))
    ph_min = float(cfg_get("ph_min"))
    ph_max = float(cfg_get("ph_max"))
    level_min = float(cfg_get("level_min"))
    light_start = int(cfg_get("light_start"))
    light_end = int(cfg_get("light_end"))

    st = state_get()
    heater = st["heater"]
    pump = st["pump"]
    light = st["light"]

    if temp < temp_min:
        heater = True
    elif temp > temp_max:
        heater = False

    if level < level_min or ph < ph_min or ph > ph_max:
        pump = True

    hour = datetime.now().hour
    light = (light_start <= hour < light_end)

    return {"heater": heater, "pump": pump, "light": light}

def handle_message(msg: dict):
    t = msg.get("type")

    if t == "register":
        broadcast({"type": "state", "state": state_get(), "config": {k: cfg_get(k) for k in DEFAULTS.keys()}})
        return

    if t == "reading":
        if not all(k in msg for k in ("temp","ph","level")):
            return
        save_reading(msg["temp"], msg["ph"], msg["level"])
        desired = compute_control(msg)
        state_set(**desired)
        broadcast({"type":"reading", "ts": now_ts(), "reading": {"temp": msg["temp"], "ph": msg["ph"], "level": msg["level"]}})
        broadcast({"type":"state", "state": state_get()})
        return

    if t == "cmd":
        action = msg.get("action")

        if action == "feed":
            state_set(feeder=True)
            broadcast({"type":"event", "event":"FEEDER_ON", "ts": now_ts()})
            state_set(feeder=False)
            broadcast({"type":"event", "event":"FEEDER_OFF", "ts": now_ts()})
            broadcast({"type":"state", "state": state_get()})
            return

        if action == "set":
            device = msg.get("device")
            value = bool(msg.get("value"))
            if device in ("heater","pump","light"):
                state_set(**{device: value})
                broadcast({"type":"event", "event":f"{device.upper()}_SET_{value}", "ts": now_ts()})
                broadcast({"type":"state", "state": state_get()})
            return

        if action == "cfg":
            key = msg.get("key")
            value = msg.get("value")
            if key in DEFAULTS:
                cfg_set(key, value)
                broadcast({"type":"event", "event":f"CFG_{key}_UPDATED", "ts": now_ts()})
                broadcast({"type":"state", "state": state_get(), "config": {k: cfg_get(k) for k in DEFAULTS.keys()}})
            return

def handle_conn(conn: socket.socket, addr):
    print("CLIENT CONNECTED", addr)
    buf = b""
    try:
        with clients_lock:
            clients.add(conn)

        while True:
            data = conn.recv(4096)
            if not data:
                break
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line.decode())
                except:
                    continue
                handle_message(msg)

    finally:
        with clients_lock:
            clients.discard(conn)
        conn.close()
        print("CLIENT DISCONNECTED", addr)

def main():
    init_db()
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((HOST, PORT))
    s.listen()
    print(f"SERVER READY on {HOST}:{PORT}")

    while True:
        conn, addr = s.accept()
        threading.Thread(target=handle_conn, args=(conn, addr), daemon=True).start()

if __name__ == "__main__":
    main()
