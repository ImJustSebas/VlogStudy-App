import datetime as dt

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
DIAS_CORTOS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
DIAS_INICIAL = ["L", "M", "X", "J", "V", "S", "D"]


def fmt_dur(secs):
    secs = int(round(secs or 0))
    if secs <= 0:
        return "0 min"
    if secs < 60:
        return f"{secs} s"
    minutes = int(round(secs / 60))
    h, m = divmod(minutes, 60)
    if h and m:
        return f"{h} h {m:02d} min"
    if h:
        return f"{h} h"
    return f"{m} min"


def fmt_hms(secs):
    secs = max(0, int(secs))
    h, r = divmod(secs, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def fmt_clock(value, fmt="24h"):
    if isinstance(value, dt.datetime):
        h, m = value.hour, value.minute
    else:
        total = int(round(value)) % 1440
        h, m = divmod(total, 60)
    if fmt == "12h":
        suf = "a. m." if h < 12 else "p. m."
        return f"{(h % 12) or 12}:{m:02d} {suf}"
    return f"{h:02d}:{m:02d}"


def fmt_hour_label(h, fmt="24h"):
    if fmt == "12h":
        return f"{(h % 12) or 12}{'a' if h % 24 < 12 else 'p'}"
    return f"{h % 24:02d}"


def date_long(d):
    return f"{DIAS[d.weekday()].capitalize()} {d.day} de {MESES[d.month - 1]} de {d.year}"


def date_short(d):
    return f"{d.day} {MESES[d.month - 1][:3]}"


def month_label(d):
    return f"{MESES[d.month - 1].capitalize()} {d.year}"


def week_start_of(d, week_start=0):
    return d - dt.timedelta(days=(d.weekday() - week_start) % 7)


def month_bounds(d):
    first = d.replace(day=1)
    nxt = (first + dt.timedelta(days=32)).replace(day=1)
    return first, nxt - dt.timedelta(days=1)


def add_months(d, n):
    y, m = divmod(d.year * 12 + (d.month - 1) + n, 12)
    return dt.date(y, m + 1, 1)


def pct_delta(cur, prev):
    if not prev:
        return None
    return (cur - prev) / prev * 100.0


def fmt_delta(pct):
    if pct is None:
        return ""
    if abs(pct) < 1:
        return "= igual"
    return f"{'▲' if pct > 0 else '▼'} {abs(pct):.0f}%"
