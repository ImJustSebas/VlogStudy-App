STUDY, NEUTRAL, DISTRACTION, GAME, IGNORE = "study", "neutral", "distraction", "game", "ignore"
LABELS = [(STUDY, "Estudio"), (NEUTRAL, "Neutral"), (DISTRACTION, "Distracción"), (GAME, "Juego"),
          (IGNORE, "No contar")]
NAMES = dict(LABELS)
BAD = (DISTRACTION, GAME)

_APPS = {
    STUDY: ("winword.exe", "excel.exe", "powerpnt.exe", "onenote.exe", "notion.exe", "obsidian.exe", "code.exe",
            "devenv.exe", "pycharm64.exe", "idea64.exe", "acrobat.exe", "acrord32.exe", "sumatrapdf.exe",
            "anki.exe", "zotero.exe", "matlab.exe", "geogebra.exe", "soffice.bin", "foxitpdfreader.exe"),
    DISTRACTION: ("discord.exe", "whatsapp.exe", "telegram.exe", "tiktok.exe", "instagram.exe", "steam.exe",
                  "steamwebhelper.exe", "epicgameslauncher.exe", "netflix.exe"),
}
_SITES = {
    STUDY: ("wikipedia", "google classroom", "classroom", "moodle", "canvas", "google docs", "documentos de google",
            "khan academy", "coursera", "overleaf"),
    DISTRACTION: ("instagram", "tiktok", "netflix", "facebook", "twitch", "x", "whatsapp", "discord", "disney+",
                  "prime video", "reddit"),
}
_APP_DEFAULT = {exe: cat for cat, names in _APPS.items() for exe in names}
_SITE_DEFAULT = {site: cat for cat, names in _SITES.items() for site in names}


def app_key(app):
    return f"app:{app.lower()}"


def site_key(site):
    return f"site:{site.lower()}"


class Classifier:

    def __init__(self, rules=None):
        self.rules = rules or {}
        self._cache = {}

    def _rule(self, key, subject_id):
        return self.rules.get((key, subject_id or "")) or self.rules.get((key, ""))

    def category(self, app, site=None, kind=None, subject_id=None):
        # El historial repite miles de veces las mismas combinaciones.
        key = (app, site, kind, subject_id)
        found = self._cache.get(key)
        if found is None:
            found = self._cache[key] = self._category(*key)
        return found

    def _category(self, app, site, kind, subject_id):
        if site:
            found = self._rule(site_key(site), subject_id) or _SITE_DEFAULT.get(site.lower())
            if found:
                return found
        found = self._rule(app_key(app), subject_id)
        if found:
            return found
        if kind == "game":
            return GAME
        if kind == "pwa":
            name = app.split(":", 1)[-1].lower()
            return _SITE_DEFAULT.get(name, NEUTRAL)
        return _APP_DEFAULT.get(app.lower(), NEUTRAL)
