import copy
import csv
import datetime as dt
import glob
import json
import os
import shutil
import sqlite3
import time
import uuid

DB_NAME = "studyvlog.db"
BACKUPS_KEPT = 7
OK, SHORT, DISCARDED, INVALID = "ok", "short", "discarded", "invalid"

DEFAULT_SETTINGS = {
    "theme": "dark",
    "accent": "#6c7bff",
    "font_scale": 1.0,
    "week_start": 0,
    "time_format": "24h",
    "daily_goal_min": 120,
    "pomodoro": {"work": 25, "break": 5, "cycles": 4},
    "experiment": {"enabled": False, "a": 15, "b": 20},
    "timer": {"hours": 0, "minutes": 45},
    "sound": True,
    "auto_next": True,
    "notify": True,
    "confirm_stop": True,
    "min_save_seconds": 60,
    "idle_limit_min": 10,
    "track_activity": True,
    "habits_enabled": False,
    "show_insights": True,
    "show_performance": True,
    "show_apps": True,
    "show_timeline": True,
    "show_hour_chart": True,
    "show_subjects": True,
    "show_sessions": True,
    "start_page": "study",
    "last_subject": None,
    "last_mode": "pomodoro",
    "geometry": None,
}

DEFAULT_DATA = {
    "version": 2,
    "subjects": [],
    "sessions": [],
    "habits": [],
    "habit_log": {},
    "active": None,
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS subjects(id TEXT PRIMARY KEY, doc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS habits(id TEXT PRIMARY KEY, doc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS habit_log(day TEXT NOT NULL, habit_id TEXT NOT NULL, PRIMARY KEY(day, habit_id));
CREATE TABLE IF NOT EXISTS sessions(
    id TEXT PRIMARY KEY, status TEXT NOT NULL, start TEXT NOT NULL, subject_id TEXT, doc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS usage(
    id INTEGER PRIMARY KEY, session_id TEXT NOT NULL, start TEXT NOT NULL, secs REAL NOT NULL,
    app TEXT NOT NULL, name TEXT NOT NULL, site TEXT, kind TEXT, phase TEXT NOT NULL, track TEXT);
CREATE INDEX IF NOT EXISTS usage_session ON usage(session_id);
CREATE INDEX IF NOT EXISTS usage_start ON usage(start);
CREATE TABLE IF NOT EXISTS categories(
    key TEXT NOT NULL, subject_id TEXT NOT NULL, category TEXT NOT NULL, PRIMARY KEY(key, subject_id));
CREATE TABLE IF NOT EXISTS tasks(
    id TEXT PRIMARY KEY, subject_id TEXT, title TEXT NOT NULL, created TEXT NOT NULL,
    done_at TEXT, session_id TEXT);
CREATE TABLE IF NOT EXISTS quarantine(id INTEGER PRIMARY KEY, at TEXT NOT NULL, raw TEXT NOT NULL);
"""

USAGE_COLS = ("session_id", "start", "secs", "app", "name", "site", "kind", "phase", "track")
TASK_COLS = ("id", "subject_id", "title", "created", "done_at", "session_id")


def new_id():
    return uuid.uuid4().hex[:10]


def legacy_data_dirs():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    roaming = os.environ.get("APPDATA", os.path.expanduser("~"))
    return [os.path.join(here, "data"), os.path.join(roaming, "StudyVlog")]


def adopt_legacy(target, sources):
    if any(os.path.exists(os.path.join(target, n)) for n in (DB_NAME, "data.json", "settings.json")):
        return None
    found = [d for d in sources if os.path.isfile(os.path.join(d, "data.json"))]
    if not found:
        return None
    source = max(found, key=lambda d: os.path.getmtime(os.path.join(d, "data.json")))
    for name in ("settings.json", "data.json", "data.json.bak"):
        path = os.path.join(source, name)
        if os.path.isfile(path):
            shutil.copy2(path, os.path.join(target, name))
    return source


def default_data_dir():
    override = os.environ.get("STUDYVLOG_DATA")
    if override:
        os.makedirs(override, exist_ok=True)
        return override
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, "StudyVlog")
    os.makedirs(folder, exist_ok=True)
    adopt_legacy(folder, legacy_data_dirs())
    return folder


def _merge(default, loaded):
    out = copy.deepcopy(default)
    if isinstance(loaded, dict):
        for k, v in loaded.items():
            if isinstance(out.get(k), dict) and isinstance(v, dict):
                out[k] = _merge(out[k], v)
            else:
                out[k] = v
    return out


def _read_json(path):
    for candidate in (path, path + ".bak"):
        if not os.path.exists(candidate):
            continue
        try:
            with open(candidate, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            continue
    return None


def _atomic_write(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    if os.path.exists(path):
        try:
            shutil.copyfile(path, path + ".bak")
        except OSError:
            pass
    os.replace(tmp, path)


def _dumps(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def valid_session(s, allow_empty=False):
    try:
        if not isinstance(s, dict) or not isinstance(s.get("segments"), list):
            return False
        if not s["segments"] and not allow_empty:
            return False
        for st, secs in s["segments"]:
            dt.datetime.fromisoformat(st)
            float(secs)
        dt.datetime.fromisoformat(s["start"])
        dt.datetime.fromisoformat(s["end"])
        float(s["seconds"])
        for st, secs, _reason, _kind in s.get("pauses") or ():
            dt.datetime.fromisoformat(st)
            float(secs)
        return True
    except (KeyError, ValueError, TypeError):
        return False


def finished_usage(con, a=None, b=None):
    """Tiempo por app, sitio y materia de las sesiones terminadas, entre las fechas a y b."""
    where, args = [], []
    if a is not None:
        where.append("start >= ?")
        args.append(a.isoformat())
    if b is not None:
        where.append("start < ?")
        args.append((b + dt.timedelta(days=1)).isoformat())
    # Se agrupa primero por sesión para cruzar con la tabla de sesiones muchas menos filas.
    sql = ("WITH g AS (SELECT session_id, app, name, site, kind, track IS NOT NULL AS music, SUM(secs) AS total "
           f"FROM usage {'WHERE ' + ' AND '.join(where) if where else ''} "
           "GROUP BY session_id, app, name, site, kind, music) "
           "SELECT g.app, g.name, g.site, g.kind, s.subject_id, g.music, SUM(g.total) "
           "FROM g JOIN sessions s ON s.id = g.session_id WHERE s.status = ? GROUP BY 1, 2, 3, 4, 5, 6")
    return [{"app": app, "name": name, "site": site, "kind": kind, "subject_id": sid, "music": bool(music),
             "secs": secs} for app, name, site, kind, sid, music, secs in con.execute(sql, args + [OK])]


def usage_snapshot(db_path):
    """Resumen de todo el historial con una conexión propia, para calcularlo fuera del hilo de la interfaz."""
    con = sqlite3.connect(db_path, timeout=10)
    try:
        return finished_usage(con)
    finally:
        con.close()


def read_dataset(db_path):
    con = sqlite3.connect(db_path, timeout=10)
    try:
        sessions = []
        for status, doc in con.execute("SELECT status, doc FROM sessions WHERE status != ?", (INVALID,)):
            try:
                rec = json.loads(doc)
            except ValueError:
                continue
            rec["status"] = status
            sessions.append(rec)
        usage = {}
        for row in con.execute(f"SELECT {','.join(USAGE_COLS)} FROM usage ORDER BY start, id"):
            usage.setdefault(row[0], []).append(dict(zip(USAGE_COLS, row)))
        rules = {(k, s): c for k, s, c in con.execute("SELECT key, subject_id, category FROM categories")}
        habits = [json.loads(d) for (d,) in con.execute("SELECT doc FROM habits")]
        habit_log = {}
        for day, hid in con.execute("SELECT day, habit_id FROM habit_log"):
            habit_log.setdefault(day, []).append(hid)
        tasks_done = con.execute("SELECT COUNT(*) FROM tasks WHERE done_at IS NOT NULL").fetchone()[0]
        return {"sessions": sessions, "usage": usage, "rules": rules, "habits": habits, "habit_log": habit_log,
                "tasks_done": tasks_done}
    finally:
        con.close()


class Store:
    def __init__(self, folder=None):
        self.folder = folder or default_data_dir()
        os.makedirs(self.folder, exist_ok=True)
        self.settings_path = os.path.join(self.folder, "settings.json")
        self.legacy_path = os.path.join(self.folder, "data.json")
        self.db_path = os.path.join(self.folder, DB_NAME)
        self.backup_dir = os.path.join(self.folder, "backups")
        self.rev = 0
        self._usage_cache = (None, {})
        self._usage_rev = 0
        self.warnings = []
        self.settings = _merge(DEFAULT_SETTINGS, _read_json(self.settings_path))
        self.db = self._open()
        if self._meta("schema") is None:
            self._migrate_json()
        self.data = self._load()
        self.backup(overwrite=False)

    def _connect(self):
        con = sqlite3.connect(self.db_path, timeout=10)
        try:
            if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("quick_check")
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=NORMAL")
            con.executescript(SCHEMA)
        except sqlite3.DatabaseError:
            con.close()
            raise
        return con

    def _open(self):
        try:
            return self._connect()
        except sqlite3.OperationalError:
            raise
        except sqlite3.DatabaseError:
            stamp = int(time.time())
            for suffix in ("", "-wal", "-shm"):
                path = self.db_path + suffix
                if os.path.exists(path):
                    os.replace(path, f"{self.db_path}.corrupt-{stamp}{suffix}")
            for backup in sorted(glob.glob(os.path.join(self.backup_dir, "studyvlog-*.db")), reverse=True):
                shutil.copyfile(backup, self.db_path)
                try:
                    con = self._connect()
                except sqlite3.DatabaseError:
                    os.remove(self.db_path)
                    continue
                self.warnings.append(f"La base de datos estaba dañada. Se restauró el respaldo "
                                     f"{os.path.basename(backup)}.")
                return con
            self.warnings.append("La base de datos estaba dañada y no había respaldos. El archivo dañado se "
                                 "conservó en la carpeta de datos.")
            return self._connect()

    def backup(self, overwrite=True):
        path = os.path.join(self.backup_dir, f"studyvlog-{dt.date.today():%Y%m%d}.db")
        if os.path.exists(path) and not overwrite:
            return
        try:
            os.makedirs(self.backup_dir, exist_ok=True)
            tmp = path + ".tmp"
            if os.path.exists(tmp):
                os.remove(tmp)
            target = sqlite3.connect(tmp)
            try:
                self.db.backup(target)
            finally:
                target.close()
            os.replace(tmp, path)
            for old in sorted(glob.glob(os.path.join(self.backup_dir, "studyvlog-*.db")))[:-BACKUPS_KEPT]:
                os.remove(old)
        except (OSError, sqlite3.Error) as e:
            self.warnings.append(f"No se pudo crear el respaldo diario: {e}")

    def _migrate_json(self):
        had_file = os.path.exists(self.legacy_path) or os.path.exists(self.legacy_path + ".bak")
        old = _read_json(self.legacy_path)
        if had_file and old is None:
            self.warnings.append("No se pudo leer data.json de la versión anterior. El archivo se conserva intacto.")
        with self.db:
            if isinstance(old, dict):
                self._write_all(_merge(DEFAULT_DATA, old))
            self._set_meta("schema", 1)

    def _write_all(self, data):
        for s in data.get("subjects") or []:
            if isinstance(s, dict) and s.get("id") and s.get("name"):
                self.db.execute("INSERT OR REPLACE INTO subjects VALUES(?,?)", (s["id"], _dumps(s)))
            else:
                self._quarantine(s)
        for h in data.get("habits") or []:
            if isinstance(h, dict) and h.get("id") and h.get("name") and h.get("created"):
                self.db.execute("INSERT OR REPLACE INTO habits VALUES(?,?)", (h["id"], _dumps(h)))
            else:
                self._quarantine(h)
        log = data.get("habit_log")
        for day, ids in (log if isinstance(log, dict) else {}).items():
            for hid in ids:
                self.db.execute("INSERT OR IGNORE INTO habit_log VALUES(?,?)", (day, hid))
        for s in data.get("sessions") or []:
            if valid_session(s):
                s.setdefault("id", new_id())
                self._put_session(s, OK)
            else:
                self._quarantine(s)
        if isinstance(data.get("active"), dict):
            self._set_meta("active", data["active"])

    def _quarantine(self, raw):
        self.db.execute("INSERT INTO quarantine(at, raw) VALUES(?,?)",
                        (dt.datetime.now().isoformat(timespec="seconds"), _dumps(raw)))
        message = "Algunos registros no se pudieron leer. Se apartaron sin borrarlos."
        if message not in self.warnings:
            self.warnings.append(message)

    def _load(self):
        data = copy.deepcopy(DEFAULT_DATA)
        data["subjects"] = [json.loads(d) for (d,) in self.db.execute("SELECT doc FROM subjects ORDER BY rowid")]
        data["habits"] = [json.loads(d) for (d,) in self.db.execute("SELECT doc FROM habits ORDER BY rowid")]
        for day, hid in self.db.execute("SELECT day, habit_id FROM habit_log ORDER BY rowid"):
            data["habit_log"].setdefault(day, []).append(hid)
        bad = []
        for sid, doc in self.db.execute("SELECT id, doc FROM sessions WHERE status=? ORDER BY rowid", (OK,)):
            try:
                rec = json.loads(doc)
            except ValueError:
                rec = None
            if valid_session(rec):
                data["sessions"].append(rec)
            else:
                bad.append((INVALID, sid))
        if bad:
            with self.db:
                self.db.executemany("UPDATE sessions SET status=? WHERE id=?", bad)
            self.warnings.append("Algunas sesiones no se pudieron leer. Se apartaron sin borrarlas.")
        data["active"] = self._meta("active")
        return data

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None

    def _meta(self, key):
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def _set_meta(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, _dumps(value)))

    def save_settings(self):
        _atomic_write(self.settings_path, self.settings)

    def subject(self, sid):
        return next((s for s in self.data["subjects"] if s["id"] == sid), None)

    def add_subject(self, name, color):
        s = {"id": new_id(), "name": name.strip(), "color": color}
        with self.db:
            self.db.execute("INSERT INTO subjects VALUES(?,?)", (s["id"], _dumps(s)))
        self.data["subjects"].append(s)
        self.rev += 1
        return s

    def update_subject(self, sid, name=None, color=None):
        s = self.subject(sid)
        if not s:
            return
        if name is not None and name.strip():
            s["name"] = name.strip()
        if color is not None:
            s["color"] = color
        with self.db:
            self.db.execute("UPDATE subjects SET doc=? WHERE id=?", (_dumps(s), sid))
            for ses in self.data["sessions"]:
                if ses.get("subject_id") == sid:
                    ses["subject_name"], ses["subject_color"] = s["name"], s["color"]
                    self.db.execute("UPDATE sessions SET doc=? WHERE id=?", (_dumps(ses), ses["id"]))
        self.rev += 1

    def remove_subject(self, sid):
        with self.db:
            self.db.execute("DELETE FROM subjects WHERE id=?", (sid,))
        self.data["subjects"] = [s for s in self.data["subjects"] if s["id"] != sid]
        self.rev += 1

    def _put_session(self, rec, status):
        self.db.execute("INSERT OR REPLACE INTO sessions VALUES(?,?,?,?,?)",
                        (rec["id"], status, rec["start"], rec.get("subject_id"), _dumps(rec)))

    def add_session(self, rec, status=OK):
        rec = {k: v for k, v in rec.items() if k != "live"}
        with self.db:
            self._put_session(rec, status)
        if status == OK:
            self.data["sessions"].append(rec)
            self.rev += 1
        return rec

    def update_session(self, sid, **fields):
        rec = next((s for s in self.data["sessions"] if s["id"] == sid), None)
        if rec is None:
            return None
        rec.update(fields)
        with self.db:
            self.db.execute("UPDATE sessions SET doc=? WHERE id=?", (_dumps(rec), sid))
        return rec

    def delete_session(self, sid):
        with self.db:
            self.db.execute("DELETE FROM sessions WHERE id=?", (sid,))
            self.db.execute("DELETE FROM usage WHERE session_id=?", (sid,))
        self.data["sessions"] = [s for s in self.data["sessions"] if s["id"] != sid]
        self.rev += 1

    def set_active(self, rec):
        self.data["active"] = rec
        with self.db:
            if rec is None:
                self.db.execute("DELETE FROM meta WHERE key='active'")
            else:
                self._set_meta("active", rec)

    def add_usage(self, row):
        with self.db:
            cur = self.db.execute(
                f"INSERT INTO usage({','.join(USAGE_COLS)}) VALUES({','.join('?' * len(USAGE_COLS))})",
                [row.get(c) for c in USAGE_COLS])
        self._touch_usage(row.get("session_id"))
        return cur.lastrowid

    def update_usage(self, row_id, secs):
        with self.db:
            self.db.execute("UPDATE usage SET secs=? WHERE id=?", (round(secs, 1), row_id))

    def trim_usage(self, session_id, cut):
        self._touch_usage(session_id)
        rows = self.db.execute("SELECT id, start, secs FROM usage WHERE session_id=?", (session_id,)).fetchall()
        with self.db:
            for row_id, start, secs in rows:
                keep = (cut - dt.datetime.fromisoformat(start)).total_seconds()
                if keep <= 0:
                    self.db.execute("DELETE FROM usage WHERE id=?", (row_id,))
                elif keep < secs:
                    self.db.execute("UPDATE usage SET secs=? WHERE id=?", (round(keep, 1), row_id))

    def usage_summary(self, a=None, b=None, subject="*", live_session=None):
        """Tiempo por app y sitio. Lo ya terminado se recuerda: con años de registro es costoso de sumar."""
        cache = self._finished_cache()
        if (a, b) not in cache:
            cache[(a, b)] = finished_usage(self.db, a, b)
        out = [dict(r) for r in cache[(a, b)] if subject == "*" or r["subject_id"] == subject]
        if live_session and (subject == "*" or live_session[1] == subject):
            out.extend(self._live_usage(live_session, a, b))
        return out

    def usage_stamp(self):
        return id(self.db), self.rev, self._usage_rev

    def prime_usage(self, stamp, rows):
        """Guarda un resumen calculado en segundo plano, si los datos no han cambiado desde entonces."""
        if stamp == self.usage_stamp():
            self._finished_cache()[(None, None)] = rows

    def _finished_cache(self):
        if self._usage_cache[0] != self.usage_stamp():
            self._usage_cache = (self.usage_stamp(), {})
        return self._usage_cache[1]

    def _is_finished(self, session_id):
        return any(s["id"] == session_id for s in reversed(self.data["sessions"]))

    def _live_usage(self, live_session, a, b):
        session_id, subject_id = live_session
        if self._is_finished(session_id):
            return []
        first = a.isoformat() if a else ""
        last = (b + dt.timedelta(days=1)).isoformat() if b else "9999"
        rows = self.db.execute(
            "SELECT app, name, site, kind, track IS NOT NULL, SUM(secs) FROM usage "
            "WHERE session_id = ? AND start >= ? AND start < ? GROUP BY 1, 2, 3, 4, 5", (session_id, first, last))
        return [{"app": app, "name": name, "site": site, "kind": kind, "subject_id": subject_id,
                 "music": bool(music), "secs": secs} for app, name, site, kind, music, secs in rows]

    def _touch_usage(self, session_id):
        # La sesión en curso no forma parte de lo recordado: solo invalida cambiar una ya terminada.
        if self._is_finished(session_id):
            self._usage_rev += 1

    def category_rules(self):
        return {(k, s): c for k, s, c in self.db.execute("SELECT key, subject_id, category FROM categories")}

    def set_category(self, key, subject_id, category):
        with self.db:
            if category is None:
                self.db.execute("DELETE FROM categories WHERE key=? AND subject_id=?", (key, subject_id or ""))
            else:
                self.db.execute("INSERT OR REPLACE INTO categories VALUES(?,?,?)",
                                (key, subject_id or "", category))

    def add_task(self, subject_id, title):
        task = (new_id(), subject_id, title.strip(), dt.datetime.now().isoformat(timespec="seconds"), None, None)
        with self.db:
            self.db.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?)", task)
        return dict(zip(TASK_COLS, task))

    def tasks(self, subject_id, session_id=None):
        rows = self.db.execute(
            f"SELECT {','.join(TASK_COLS)} FROM tasks WHERE subject_id IS ? "
            "AND (done_at IS NULL OR session_id = ?) ORDER BY created, rowid", (subject_id, session_id))
        return [dict(zip(TASK_COLS, r)) for r in rows]

    def set_task_done(self, task_id, done, session_id=None):
        stamp = dt.datetime.now().isoformat(timespec="seconds") if done else None
        with self.db:
            self.db.execute("UPDATE tasks SET done_at=?, session_id=? WHERE id=?",
                            (stamp, session_id if done else None, task_id))

    def delete_task(self, task_id):
        with self.db:
            self.db.execute("DELETE FROM tasks WHERE id=?", (task_id,))

    def cached_analysis(self):
        return self._meta("analysis")

    def save_analysis(self, result):
        with self.db:
            self._set_meta("analysis", result)

    def habit(self, hid):
        return next((h for h in self.data["habits"] if h["id"] == hid), None)

    def _save_habit(self, h):
        self.db.execute("INSERT OR REPLACE INTO habits VALUES(?,?)", (h["id"], _dumps(h)))

    def add_habit(self, name, today):
        h = {"id": new_id(), "name": name.strip(), "created": today.isoformat(), "removed": None}
        with self.db:
            self._save_habit(h)
        self.data["habits"].append(h)
        self.rev += 1
        return h

    def remove_habit(self, hid, today):
        h = self.habit(hid)
        if h and not h.get("removed"):
            h["removed"] = today.isoformat()
            with self.db:
                self._save_habit(h)
            self.rev += 1

    def habit_done(self, day, hid):
        return hid in self.data["habit_log"].get(day.isoformat(), [])

    def set_habit(self, day, hid, done):
        key = day.isoformat()
        lst = self.data["habit_log"].setdefault(key, [])
        with self.db:
            if done and hid not in lst:
                lst.append(hid)
                self.db.execute("INSERT OR IGNORE INTO habit_log VALUES(?,?)", (key, hid))
                h = self.habit(hid)
                if h and key < h["created"]:
                    h["created"] = key
                    self._save_habit(h)
            elif not done and hid in lst:
                lst.remove(hid)
                self.db.execute("DELETE FROM habit_log WHERE day=? AND habit_id=?", (key, hid))
        if not lst:
            self.data["habit_log"].pop(key, None)
        self.rev += 1

    def export_json(self, path):
        hidden = []
        for status, doc in self.db.execute("SELECT status, doc FROM sessions WHERE status IN (?,?)",
                                           (SHORT, DISCARDED)):
            hidden.append(dict(json.loads(doc), status=status))
        extra = {
            "hidden_sessions": hidden,
            "usage": [dict(zip(USAGE_COLS, r)) for r in
                      self.db.execute(f"SELECT {','.join(USAGE_COLS)} FROM usage ORDER BY id")],
            "categories": [list(r) for r in self.db.execute("SELECT key, subject_id, category FROM categories")],
            "tasks": [dict(zip(TASK_COLS, r)) for r in
                      self.db.execute(f"SELECT {','.join(TASK_COLS)} FROM tasks")],
        }
        _atomic_write(path, {"settings": self.settings, "data": self.data, "extra": extra})

    def _clear_tables(self):
        for table in ("subjects", "habits", "habit_log", "sessions", "usage", "categories", "tasks"):
            self.db.execute(f"DELETE FROM {table}")
        self.db.execute("DELETE FROM meta WHERE key IN ('active', 'analysis')")

    def import_json(self, path):
        with open(path, "r", encoding="utf-8") as f:
            obj = json.load(f)
        if not isinstance(obj, dict) or not isinstance(obj.get("data"), dict):
            raise ValueError("Archivo de respaldo no válido")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        self.export_json(os.path.join(self.folder, f"antes-de-importar-{stamp}.json"))
        data = _merge(DEFAULT_DATA, obj["data"])
        data["active"] = None
        extra = obj.get("extra") if isinstance(obj.get("extra"), dict) else {}
        try:
            with self.db:
                self._clear_tables()
                self._write_all(data)
                for rec in extra.get("hidden_sessions", []):
                    status = rec.pop("status", DISCARDED)
                    if status in (SHORT, DISCARDED) and valid_session(rec, allow_empty=True):
                        self._put_session(rec, status)
                for row in extra.get("usage", []):
                    self.db.execute(
                        f"INSERT INTO usage({','.join(USAGE_COLS)}) VALUES({','.join('?' * len(USAGE_COLS))})",
                        [row.get(c) for c in USAGE_COLS])
                for key, sid, cat in extra.get("categories", []):
                    self.db.execute("INSERT OR REPLACE INTO categories VALUES(?,?,?)", (key, sid, cat))
                for task in extra.get("tasks", []):
                    self.db.execute("INSERT OR REPLACE INTO tasks VALUES(?,?,?,?,?,?)",
                                    [task.get(c) for c in TASK_COLS])
        except (sqlite3.Error, TypeError, KeyError, AttributeError) as e:
            raise ValueError(f"El respaldo tiene datos no válidos: {e}") from e
        if isinstance(obj.get("settings"), dict):
            self.settings = _merge(DEFAULT_SETTINGS, obj["settings"])
            self.save_settings()
        self.data = self._load()
        self.rev += 1

    def export_csv(self, path):
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["fecha", "inicio", "fin", "materia", "modo", "segundos_estudio", "minutos_estudio"])
            for s in sorted(self.data["sessions"], key=lambda x: x["start"]):
                st = dt.datetime.fromisoformat(s["start"])
                en = dt.datetime.fromisoformat(s["end"])
                name = (self.subject(s.get("subject_id")) or {}).get("name") or s.get("subject_name") or "Sin materia"
                w.writerow([st.date().isoformat(), st.strftime("%H:%M"), en.strftime("%H:%M"), name,
                            s.get("mode", ""), int(s["seconds"]), round(s["seconds"] / 60, 1)])

    def reset_all(self):
        stamp = time.strftime("%Y%m%d-%H%M%S")
        self.export_json(os.path.join(self.folder, f"antes-de-borrar-{stamp}.json"))
        with self.db:
            self._clear_tables()
            self.db.execute("DELETE FROM quarantine")
        self.data = copy.deepcopy(DEFAULT_DATA)
        self.rev += 1
