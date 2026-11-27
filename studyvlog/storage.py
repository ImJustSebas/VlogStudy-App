import copy
import csv
import datetime as dt
import json
import os
import shutil
import time
import uuid

DEFAULT_SETTINGS = {
    "theme": "dark",
    "accent": "#6c7bff",
    "font_scale": 1.0,
    "week_start": 0,
    "time_format": "24h",
    "daily_goal_min": 120,
    "pomodoro": {"work": 25, "break": 5, "cycles": 4},
    "timer": {"hours": 0, "minutes": 45},
    "sound": True,
    "auto_next": True,
    "notify": True,
    "confirm_stop": True,
    "min_save_seconds": 60,
    "idle_limit_min": 10,
    "habits_enabled": False,
    "show_insights": True,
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
    "version": 1,
    "subjects": [],
    "sessions": [],
    "habits": [],
    "habit_log": {},
    "active": None,
}


def new_id():
    return uuid.uuid4().hex[:10]


def default_data_dir():
    local = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
    try:
        os.makedirs(local, exist_ok=True)
        probe = os.path.join(local, ".probe")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        return local
    except OSError:
        fallback = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "StudyVlog")
        os.makedirs(fallback, exist_ok=True)
        return fallback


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
            if candidate == path:
                try:
                    os.replace(path, f"{path}.corrupt-{int(time.time())}")
                except OSError:
                    pass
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


class Store:
    def __init__(self, folder=None):
        self.folder = folder or default_data_dir()
        os.makedirs(self.folder, exist_ok=True)
        self.settings_path = os.path.join(self.folder, "settings.json")
        self.data_path = os.path.join(self.folder, "data.json")
        self.rev = 0
        self.settings = _merge(DEFAULT_SETTINGS, _read_json(self.settings_path))
        self.data = _merge(DEFAULT_DATA, _read_json(self.data_path))
        self._sanitize()

    def _sanitize(self):
        d = self.data
        for key in ("subjects", "sessions", "habits"):
            if not isinstance(d.get(key), list):
                d[key] = []
        if not isinstance(d.get("habit_log"), dict):
            d["habit_log"] = {}
        good = []
        for s in d["sessions"]:
            try:
                if not isinstance(s, dict) or not s.get("segments"):
                    continue
                for st, secs in s["segments"]:
                    dt.datetime.fromisoformat(st)
                    float(secs)
                s.setdefault("id", new_id())
                good.append(s)
            except (ValueError, TypeError):
                continue
        d["sessions"] = good

    def save_settings(self):
        _atomic_write(self.settings_path, self.settings)

    def save_data(self):
        self.rev += 1
        _atomic_write(self.data_path, self.data)

    def subject(self, sid):
        return next((s for s in self.data["subjects"] if s["id"] == sid), None)

    def add_subject(self, name, color):
        s = {"id": new_id(), "name": name.strip(), "color": color}
        self.data["subjects"].append(s)
        self.save_data()
        return s

    def update_subject(self, sid, name=None, color=None):
        s = self.subject(sid)
        if not s:
            return
        if name is not None and name.strip():
            s["name"] = name.strip()
        if color is not None:
            s["color"] = color
        for ses in self.data["sessions"]:
            if ses.get("subject_id") == sid:
                ses["subject_name"], ses["subject_color"] = s["name"], s["color"]
        self.save_data()

    def remove_subject(self, sid):
        self.data["subjects"] = [s for s in self.data["subjects"] if s["id"] != sid]
        self.save_data()

    def add_session(self, rec):
        self.data["sessions"].append(rec)
        self.save_data()

    def delete_session(self, sid):
        self.data["sessions"] = [s for s in self.data["sessions"] if s["id"] != sid]
        self.save_data()

    def set_active(self, rec):
        self.data["active"] = rec
        _atomic_write(self.data_path, self.data)

    def habit(self, hid):
        return next((h for h in self.data["habits"] if h["id"] == hid), None)

    def add_habit(self, name, today):
        h = {"id": new_id(), "name": name.strip(), "created": today.isoformat(), "removed": None}
        self.data["habits"].append(h)
        self.save_data()
        return h

    def remove_habit(self, hid, today):
        h = self.habit(hid)
        if h and not h.get("removed"):
            h["removed"] = today.isoformat()
            self.save_data()

    def habit_done(self, day, hid):
        return hid in self.data["habit_log"].get(day.isoformat(), [])

    def set_habit(self, day, hid, done):
        key = day.isoformat()
        lst = self.data["habit_log"].setdefault(key, [])
        if done and hid not in lst:
            lst.append(hid)
            h = self.habit(hid)
            if h and day.isoformat() < h["created"]:
                h["created"] = day.isoformat()
        elif not done and hid in lst:
            lst.remove(hid)
        if not lst:
            self.data["habit_log"].pop(key, None)
        self.save_data()

    def export_json(self, path):
        _atomic_write(path, {"settings": self.settings, "data": self.data})

    def import_json(self, path):
        with open(path, "r", encoding="utf-8") as f:
            obj = json.load(f)
        if not isinstance(obj, dict) or "data" not in obj:
            raise ValueError("Archivo de respaldo no válido")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        self.export_json(os.path.join(self.folder, f"antes-de-importar-{stamp}.json"))
        self.data = _merge(DEFAULT_DATA, obj["data"])
        self.data["active"] = None
        self._sanitize()
        if isinstance(obj.get("settings"), dict):
            self.settings = _merge(DEFAULT_SETTINGS, obj["settings"])
            self.save_settings()
        self.save_data()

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
        self.data = copy.deepcopy(DEFAULT_DATA)
        self.save_data()
