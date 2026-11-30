import ctypes
import datetime as dt
import os
import re
import sys

WINDOWS = sys.platform == "win32"

BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"}
CHROMIUM = BROWSERS - {"firefox.exe"}
IGNORED = {"searchhost.exe", "searchapp.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe",
           "shellhost.exe", "lockapp.exe", "logonui.exe", "textinputhost.exe", "consent.exe", "dwm.exe",
           "csrss.exe", "svchost.exe", "taskhostw.exe", "runtimebroker.exe", "sihost.exe", "widgets.exe",
           "pickerhost.exe", "studyvlog.exe"}
FRIENDLY = {"chrome.exe": "Google Chrome", "msedge.exe": "Microsoft Edge", "firefox.exe": "Firefox",
            "brave.exe": "Brave", "opera.exe": "Opera", "vivaldi.exe": "Vivaldi", "winword.exe": "Word",
            "excel.exe": "Excel", "powerpnt.exe": "PowerPoint", "onenote.exe": "OneNote",
            "code.exe": "Visual Studio Code", "spotify.exe": "Spotify", "explorer.exe": "Explorador de archivos",
            "discord.exe": "Discord", "notepad.exe": "Bloc de notas"}
KNOWN_SITES = ["YouTube", "Google Classroom", "Google Docs", "Documentos de Google", "Gmail", "Google Drive",
               "WhatsApp", "Instagram", "TikTok", "Netflix", "Twitch", "Facebook", "Wikipedia", "Reddit",
               "Discord", "ChatGPT", "Claude", "Moodle", "Canvas", "Khan Academy", "Coursera", "Overleaf",
               "Prime Video", "Disney+", "GitHub", "Stack Overflow"]
_BROWSER_SUFFIX = re.compile(
    r"\s*[-—–]\s*(Google Chrome|Microsoft\W*Edge|Mozilla Firefox|Brave|Opera|Vivaldi)\s*$", re.IGNORECASE)
_PRIVATE = re.compile(r"InPrivate|Incognito|Incógnito|Private Browsing|Navegación privada", re.IGNORECASE)
_GAME_DIRS = ("\\steamapps\\common\\", "\\epic games\\", "\\riot games\\", "\\xboxgames\\")
_GAME_EXES = {"robloxplayerbeta.exe", "minecraft.windows.exe"}


def site_from_title(title):
    if not title or _PRIVATE.search(title):
        return None
    page = _BROWSER_SUFFIX.sub("", title.replace("​", "")).strip()
    page = re.sub(r"\s+y \d+ páginas? más.*$|\s+and \d+ more pages?.*$", "", page)
    page = re.sub(r"^\(\d+\)\s*", "", page)
    parts = [p.strip() for p in re.split(r"\s[-—–|·/]\s", page) if p.strip()]
    for part in reversed(parts):
        for site in KNOWN_SITES:
            if part.lower() == site.lower():
                return site
        if part == "X":
            return "X"
    if len(parts) == 1:
        for site in KNOWN_SITES:
            if site.lower() == parts[0].lower():
                return site
    if len(parts) > 1 and len(parts[-1]) <= 30 and "@" not in parts[-1]:
        return parts[-1]
    return "Otra página"


def is_game(path, title=""):
    low = path.lower()
    exe = os.path.basename(low)
    if exe in _GAME_EXES or (exe == "javaw.exe" and title.startswith("Minecraft")):
        return True
    return any(d in low for d in _GAME_DIRS) and "\\launcher\\" not in low and "riotclient" not in exe


if WINDOWS:
    from ctypes import wintypes as w

    _user32 = ctypes.WinDLL("user32")
    _kernel32 = ctypes.WinDLL("kernel32")
    _shell32 = ctypes.WinDLL("shell32")
    _ole32 = ctypes.WinDLL("ole32")
    _version = ctypes.WinDLL("version")
    _EnumProc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    def _proto(fn, res, *args):
        fn.restype, fn.argtypes = res, list(args)

    _proto(_user32.GetForegroundWindow, w.HWND)
    _proto(_user32.GetWindowThreadProcessId, w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
    _proto(_user32.GetWindowTextW, ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
    _proto(_user32.GetClassNameW, ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
    _proto(_user32.EnumWindows, w.BOOL, _EnumProc, w.LPARAM)
    _proto(_user32.EnumChildWindows, w.BOOL, w.HWND, _EnumProc, w.LPARAM)
    _proto(_kernel32.OpenProcess, w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
    _proto(_kernel32.CloseHandle, w.BOOL, w.HANDLE)
    _proto(_kernel32.QueryFullProcessImageNameW, w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))
    _proto(_version.GetFileVersionInfoSizeW, w.DWORD, w.LPCWSTR, ctypes.c_void_p)
    _proto(_version.GetFileVersionInfoW, w.BOOL, w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p)
    _proto(_version.VerQueryValueW, w.BOOL, ctypes.c_void_p, w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
           ctypes.POINTER(w.UINT))

    class _GUID(ctypes.Structure):
        _fields_ = [("d1", w.DWORD), ("d2", w.WORD), ("d3", w.WORD), ("d4", ctypes.c_ubyte * 8)]

    class _PropertyKey(ctypes.Structure):
        _fields_ = [("fmtid", _GUID), ("pid", w.DWORD)]

    class _PropVariant(ctypes.Structure):
        _fields_ = [("vt", w.WORD), ("r1", w.WORD), ("r2", w.WORD), ("r3", w.WORD), ("ptr", ctypes.c_void_p),
                    ("extra", ctypes.c_void_p)]

    def _guid(d1, d2, d3, *d4):
        return _GUID(d1, d2, d3, (ctypes.c_ubyte * 8)(*d4))

    _IID_PROPERTY_STORE = _guid(0x886D8EEB, 0x8CF2, 0x4446, 0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99)
    _AUMID_KEY = _PropertyKey(_guid(0x9F4C2855, 0x9F79, 0x4B39, 0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3), 5)
    _proto(_shell32.SHGetPropertyStoreForWindow, ctypes.c_long, w.HWND, ctypes.POINTER(_GUID),
           ctypes.POINTER(ctypes.c_void_p))
    _proto(_ole32.PropVariantClear, ctypes.c_long, ctypes.POINTER(_PropVariant))


def window_app_id(hwnd):
    store = ctypes.c_void_p()
    if _shell32.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(_IID_PROPERTY_STORE), ctypes.byref(store)) != 0:
        return None
    vtbl = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
    get_value = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_PropertyKey),
                                   ctypes.POINTER(_PropVariant))(vtbl[5])
    value = _PropVariant()
    try:
        if get_value(store, ctypes.byref(_AUMID_KEY), ctypes.byref(value)) != 0:
            return None
        vt_lpwstr = 31
        result = ctypes.wstring_at(value.ptr) if value.vt == vt_lpwstr and value.ptr else None
        _ole32.PropVariantClear(ctypes.byref(value))
        return result
    finally:
        release(store)


def _window_text(hwnd, getter="GetWindowTextW"):
    buf = ctypes.create_unicode_buffer(512)
    getattr(_user32, getter)(hwnd, buf, len(buf))
    return buf.value


def _pid_of(hwnd):
    pid = ctypes.c_ulong(0)
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _process_path(pid):
    handle = _kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = ctypes.c_ulong(len(buf))
        return buf.value if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)) else None
    finally:
        _kernel32.CloseHandle(handle)


def _file_description(path):
    size = _version.GetFileVersionInfoSizeW(path, None)
    if not size:
        return None
    data = ctypes.create_string_buffer(size)
    if not _version.GetFileVersionInfoW(path, 0, size, data):
        return None
    ptr, length = ctypes.c_void_p(), ctypes.c_uint()
    if not _version.VerQueryValueW(data, "\\VarFileInfo\\Translation", ctypes.byref(ptr), ctypes.byref(length)) \
            or length.value < 4:
        return None
    lang, codepage = (ctypes.c_ushort * 2).from_address(ptr.value)
    query = f"\\StringFileInfo\\{lang:04x}{codepage:04x}\\FileDescription"
    if not _version.VerQueryValueW(data, query, ctypes.byref(ptr), ctypes.byref(length)) or not length.value:
        return None
    return ctypes.wstring_at(ptr.value).strip() or None


class WindowProbe:
    def __init__(self):
        if WINDOWS:
            _ole32.CoInitialize(None)
        self.names = {}
        self.pwa_names = {}
        self.spotify = None
        self.spotify_wait = 0

    def sample(self):
        if not WINDOWS:
            return None
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = _pid_of(hwnd)
        if pid == os.getpid():
            return None
        path = _process_path(pid)
        if not path:
            return None
        exe = os.path.basename(path).lower()
        title = _window_text(hwnd)
        if exe == "applicationframehost.exe":
            child = self._hosted_path(hwnd, pid)
            if child:
                path, exe = child, os.path.basename(child).lower()
            elif title:
                return self._result(f"uwp:{title.lower()}", title)
        if exe in IGNORED:
            return None
        if exe == "explorer.exe" and _window_text(hwnd, "GetClassNameW") not in ("CabinetWClass", "ExploreWClass"):
            return None
        if exe in CHROMIUM:
            app_id = window_app_id(hwnd) or ""
            if "_crx_" in app_id:
                name = self.pwa_names.get(app_id)
                if not name:
                    name = re.split(r"\s[-—–|]\s", _BROWSER_SUFFIX.sub("", title))[0].strip()[:40]
                    name = name or "App de Chrome"
                    self.pwa_names[app_id] = name
                return self._result(f"pwa:{name.lower()}", name, kind="pwa")
        site = site_from_title(title) if exe in BROWSERS else None
        kind = "game" if is_game(path, title) else None
        return self._result(exe, self._name(path, exe), site=site, kind=kind)

    def _result(self, app, name, site=None, kind=None):
        return {"app": app, "name": name, "site": site, "kind": kind, "track": self.playing_track()}

    def _name(self, path, exe):
        if exe in FRIENDLY:
            return FRIENDLY[exe]
        if path not in self.names:
            self.names[path] = (_file_description(path) or os.path.splitext(os.path.basename(path))[0])[:60]
        return self.names[path]

    @staticmethod
    def _hosted_path(hwnd, host_pid):
        found = []

        def visit(child, _):
            pid = _pid_of(child)
            if pid != host_pid:
                path = _process_path(pid)
                if path:
                    found.append(path)
                    return False
            return True

        _user32.EnumChildWindows(hwnd, _EnumProc(visit), 0)
        return found[0] if found else None

    def playing_track(self):
        if self.spotify and _pid_of(self.spotify[0]) != self.spotify[1]:
            self.spotify = None
        if not self.spotify:
            if self.spotify_wait > 0:
                self.spotify_wait -= 1
                return None
            self.spotify = self._find_spotify()
            if not self.spotify:
                self.spotify_wait = 15
                return None
        title = _window_text(self.spotify[0])
        return title if " - " in title else None

    @staticmethod
    def _find_spotify():
        found, paths = [], {}

        def visit(hwnd, _):
            if not _window_text(hwnd, "GetClassNameW").startswith("Chrome_WidgetWin"):
                return True
            title = _window_text(hwnd)
            if not title:
                return True
            pid = _pid_of(hwnd)
            if pid not in paths:
                paths[pid] = os.path.basename(_process_path(pid) or "").lower()
            if paths[pid] == "spotify.exe":
                found.append((hwnd, pid))
                return False
            return True

        _user32.EnumWindows(_EnumProc(visit), 0)
        return found[0] if found else None


class UsageRecorder:
    MAX_STEP = 10
    FLUSH_EVERY = 10

    def __init__(self, store, probe, wall=dt.datetime.now):
        self.store, self.probe, self.wall = store, probe, wall
        self.row = None

    def sample(self, session_id, phase, now):
        info = self.probe.sample()
        if self.row:
            self.row["secs"] += min(self.MAX_STEP, max(0.0, now - self.row["last"]))
            self.row["last"] = now
        if info is None:
            self.close()
            return None
        key = (session_id, phase, info["app"], info["site"], info["track"])
        if self.row and self.row["key"] == key:
            if now - self.row["flushed"] >= self.FLUSH_EVERY:
                self.store.update_usage(self.row["id"], self.row["secs"])
                self.row["flushed"] = now
        else:
            self.close()
            row_id = self.store.add_usage(dict(info, session_id=session_id, phase=phase, secs=0.0,
                                               start=self.wall().isoformat(timespec="seconds")))
            self.row = {"id": row_id, "key": key, "secs": 0.0, "last": now, "flushed": now}
        return info

    def close(self, now=None):
        if not self.row:
            return
        if now is not None:
            self.row["secs"] += min(self.MAX_STEP, max(0.0, now - self.row["last"]))
        self.store.update_usage(self.row["id"], self.row["secs"])
        self.row = None
