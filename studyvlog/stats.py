import datetime as dt
from collections import defaultdict

from .util import (DIAS, add_months, fmt_clock, fmt_dur, month_bounds, pct_delta,
                   week_start_of)

ALL = "*"
GAP_MERGE = 60
DAY = dt.timedelta(days=1)
PAUSE_KEYS = ("pause_work", "pause_break", "idle", "suspended")


class Slice:
    __slots__ = ("day", "start", "end", "secs", "subject_id", "session_id")

    def __init__(self, day, start, end, subject_id, session_id):
        self.day, self.start, self.end = day, start, end
        self.secs = (end - start).total_seconds()
        self.subject_id, self.session_id = subject_id, session_id


def slices_of(session):
    out = []
    for st_iso, secs in session["segments"]:
        st = dt.datetime.fromisoformat(st_iso)
        en = st + dt.timedelta(seconds=float(secs))
        cur = st
        while cur < en:
            midnight = dt.datetime.combine(cur.date() + DAY, dt.time.min)
            nxt = min(en, midnight)
            out.append(Slice(cur.date(), cur, nxt, session.get("subject_id"), session["id"]))
            cur = nxt
    return out


def remove_overlaps(slices):
    out, last_end = [], None
    for s in sorted(slices, key=lambda x: x.start):
        start = max(s.start, last_end) if last_end else s.start
        if s.end <= start:
            continue
        if start != s.start:
            s = Slice(start.date(), start, s.end, s.subject_id, s.session_id)
        out.append(s)
        last_end = s.end
    return out


def pauses_of(session):
    out = []
    for st_iso, secs, reason, kind in session.get("pauses") or ():
        if reason == "idle":
            key = "idle"
        elif reason == "suspend":
            key = "suspended"
        elif reason == "wait" or kind == "break":
            key = "pause_break"
        else:
            key = "pause_work"
        part = {"segments": [[st_iso, secs]], "id": session["id"]}
        out.extend((sl.day, sl.end, sl.secs, key) for sl in slices_of(part))
    return out


def merge_blocks(slices, gap=GAP_MERGE):
    blocks = []
    for s in sorted(slices, key=lambda x: x.start):
        if blocks and (s.start - blocks[-1][1]).total_seconds() <= gap:
            blocks[-1][1] = max(blocks[-1][1], s.end)
        else:
            blocks.append([s.start, s.end])
    return blocks


def add_hours(arr, start, end):
    cur = start
    while cur < end:
        nxt = min(end, cur.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1))
        arr[cur.hour] += (nxt - cur).total_seconds()
        cur = nxt


def period_bounds(kind, anchor, week_start=0, first_day=None):
    if kind == "day":
        return anchor, anchor
    if kind == "week":
        s = week_start_of(anchor, week_start)
        return s, s + dt.timedelta(days=6)
    if kind == "month":
        return month_bounds(anchor)
    return (first_day or anchor), max(anchor, first_day or anchor)


def shift_anchor(kind, anchor, n):
    if kind == "day":
        return anchor + dt.timedelta(days=n)
    if kind == "week":
        return anchor + dt.timedelta(days=7 * n)
    if kind == "month":
        return add_months(anchor, n)
    return anchor


class Stats:
    def __init__(self, sessions, subject=ALL):
        self.subject = subject
        self.by_day = defaultdict(list)
        self.manual = defaultdict(float)
        self.pauses = defaultdict(list)
        self.clock_days = set()
        self.windows = defaultdict(list)
        verified = []
        for s in sessions:
            mine = subject == ALL or s.get("subject_id") == subject
            if s.get("mode") == "manual":
                if mine:
                    for sl in slices_of(s):
                        self.manual[sl.day] += sl.secs
                continue
            slices = slices_of(s)
            verified.extend(slices)
            if mine:
                bounds = {}
                for sl in slices:
                    low, high = bounds.get(sl.day, (sl.start, sl.end))
                    bounds[sl.day] = (min(low, sl.start), max(high, sl.end))
                for day, end, secs, key in pauses_of(s):
                    self.pauses[day].append((end, secs, key))
                    if day in bounds:
                        low, high = bounds[day]
                        bounds[day] = (min(low, end - dt.timedelta(seconds=secs)), max(high, end))
                for day, window in bounds.items():
                    self.windows[day].append(window)
                if "clock" in (s.get("flags") or ()):
                    self.clock_days.update(sl.day for sl in slices)
        for sl in remove_overlaps(verified):
            if subject == ALL or sl.subject_id == subject:
                self.by_day[sl.day].append(sl)
        self.first_day = min(self.by_day) if self.by_day else None
        self.last_day = max(self.by_day) if self.by_day else None
        self._totals = {d: sum(s.secs for s in sl) for d, sl in self.by_day.items()}

    def total(self, day):
        return self._totals.get(day, 0.0)

    def total_range(self, a, b):
        d, tot = a, 0.0
        while d <= b:
            tot += self.total(d)
            d += DAY
        return tot

    def active_days(self, a, b):
        return [a + dt.timedelta(days=i) for i in range((b - a).days + 1)
                if self.total(a + dt.timedelta(days=i)) >= 60]

    def streak(self, today):
        d = today if self.total(today) >= 60 else today - DAY
        n = 0
        while self.total(d) >= 60:
            n += 1
            d -= DAY
        return n

    def best_streak(self):
        if not self.by_day:
            return 0
        days = sorted(d for d in self.by_day if self.total(d) >= 60)
        best = cur = 0
        prev = None
        for d in days:
            cur = cur + 1 if prev and d - prev == DAY else 1
            best = max(best, cur)
            prev = d
        return best

    def pause_totals(self, days):
        out = dict.fromkeys(PAUSE_KEYS, 0.0)
        for d in days:
            for _, secs, key in self.pauses.get(d, ()):
                out[key] += secs
        return out

    def day_report(self, day):
        sl = self.by_day.get(day, [])
        rep = {"day": day, "total": 0.0, "first": None, "last": None, "span": 0.0,
               "efficiency": None, "window": 0.0, "longest": 0.0, "longest_range": None,
               "sessions": 0, "by_subject": {}, "by_hour": [0.0] * 24,
               "blocks": [], "gaps": 0.0, "slices": sl,
               "manual": self.manual.get(day, 0.0), "clock_warning": day in self.clock_days}
        rep.update(self.pause_totals([day]))
        if not sl:
            return rep
        rep["total"] = sum(s.secs for s in sl)
        rep["first"] = min(s.start for s in sl)
        rep["last"] = max(s.end for s in sl)
        rep["span"] = (rep["last"] - rep["first"]).total_seconds()
        spans = [Slice(day, a, b, None, None) for a, b in self.windows.get(day, ())]
        window = sum((b - a).total_seconds() for a, b in merge_blocks(spans, gap=0))
        rep["window"] = window
        rep["efficiency"] = min(1.0, rep["total"] / window) if window > 0 else 1.0
        rep["gaps"] = max(0.0, window - rep["total"])
        blocks = merge_blocks(sl)
        rep["blocks"] = blocks
        best = max(blocks, key=lambda b: (b[1] - b[0]).total_seconds())
        rep["longest"] = (best[1] - best[0]).total_seconds()
        rep["longest_range"] = (best[0], best[1])
        rep["sessions"] = len({s.session_id for s in sl})
        bysub = defaultdict(float)
        for s in sl:
            bysub[s.subject_id] += s.secs
            add_hours(rep["by_hour"], s.start, s.end)
        rep["by_subject"] = dict(bysub)
        return rep

    def range_report(self, a, b, today=None):
        today = today or dt.date.today()
        ndays = (b - a).days + 1
        days = [a + dt.timedelta(days=i) for i in range(ndays)]
        totals = [self.total(d) for d in days]
        rep = {"start": a, "end": b, "days": days, "totals": totals,
               "total": sum(totals), "ndays": ndays,
               "manual": sum(self.manual.get(d, 0.0) for d in days),
               "clock_warning": any(d in self.clock_days for d in days)}
        rep.update(self.pause_totals(days))
        active = [d for d, t in zip(days, totals) if t >= 60]
        rep["active_days"] = len(active)
        rep["avg_active"] = rep["total"] / len(active) if active else 0.0
        elapsed = [d for d in days if d <= today]
        rep["avg_all"] = rep["total"] / len(elapsed) if elapsed else 0.0
        if active:
            bi = max(range(ndays), key=lambda i: totals[i])
            rep["best_day"] = (days[bi], totals[bi])
        else:
            rep["best_day"] = None
        by_hour, by_subject = [0.0] * 24, defaultdict(float)
        sess, wd_sum, wd_cnt = set(), [0.0] * 7, [0] * 7
        starts, ends = [], []
        longest, longest_day = 0.0, None
        per_day_subject = {}
        for d in days:
            sl = self.by_day.get(d, [])
            dsub = defaultdict(float)
            for s in sl:
                add_hours(by_hour, s.start, s.end)
                by_subject[s.subject_id] += s.secs
                dsub[s.subject_id] += s.secs
                sess.add(s.session_id)
            per_day_subject[d] = dict(dsub)
            if self.total(d) >= 60:
                wd_sum[d.weekday()] += self.total(d)
                midnight = dt.datetime.combine(d, dt.time.min)
                starts.append((min(s.start for s in sl) - midnight).total_seconds() / 60)
                ends.append((max(s.end for s in sl) - midnight).total_seconds() / 60)
                bl = merge_blocks(sl)
                lg = max((x[1] - x[0]).total_seconds() for x in bl)
                if lg > longest:
                    longest, longest_day = lg, d
            if d <= today:
                wd_cnt[d.weekday()] += 1
        rep.update(by_hour=by_hour, by_subject=dict(by_subject), sessions=len(sess),
                   per_day_subject=per_day_subject,
                   avg_start=sum(starts) / len(starts) if starts else None,
                   avg_end=sum(ends) / len(ends) if ends else None,
                   longest=longest, longest_day=longest_day,
                   by_weekday=[wd_sum[i] / wd_cnt[i] if wd_cnt[i] else 0.0 for i in range(7)])
        return rep

    def best_hour(self, a, b):
        hours = [0.0] * 24
        for day, slices in self.by_day.items():
            if a <= day <= b:
                for s in slices:
                    add_hours(hours, s.start, s.end)
        h = max(range(24), key=hours.__getitem__)
        return h if hours[h] > 0 else None


def habit_active(h, day):
    created = dt.date.fromisoformat(h["created"])
    removed = dt.date.fromisoformat(h["removed"]) if h.get("removed") else None
    return created <= day and (removed is None or day < removed)


def habits_for_day(data, day, today):
    out = []
    done_ids = set(data["habit_log"].get(day.isoformat(), []))
    for h in data["habits"]:
        if not habit_active(h, day) and h["id"] not in done_ids:
            continue
        if h["id"] in done_ids:
            st = "done"
        elif day > today:
            st = "future"
        elif day == today:
            st = "pending"
        else:
            st = "missed"
        out.append((h, st))
    return out


def habits_for_range(data, a, b, today):
    rows = []
    for h in data["habits"]:
        done, due, missed = 0, 0, []
        d = a
        while d <= min(b, today):
            is_done = h["id"] in data["habit_log"].get(d.isoformat(), [])
            if is_done:
                done += 1
                due += 1
            elif habit_active(h, d):
                due += 1
                if d < today:
                    missed.append(d)
                else:
                    due -= 1
            d += DAY
        if due or done:
            rows.append({"habit": h, "done": done, "due": due, "missed": missed})
    return rows


def _plural(n, one, many):
    return one if n == 1 else many


def honesty_insights(rep):
    out = []
    if rep["pause_break"] >= 60:
        out.append(f"Alargaste tus descansos {fmt_dur(rep['pause_break'])} más de lo previsto.")
    if rep["pause_work"] >= 60:
        out.append(f"Estuviste {fmt_dur(rep['pause_work'])} en pausa durante el estudio.")
    if rep["idle"] >= 60:
        out.append(f"Se detectaron {fmt_dur(rep['idle'])} de inactividad, que no cuentan como estudio.")
    if rep["suspended"] >= 60:
        out.append(f"El equipo estuvo suspendido {fmt_dur(rep['suspended'])} en plena sesión; no se contaron.")
    if rep["manual"] >= 60:
        out.append(f"Declaraste {fmt_dur(rep['manual'])} a mano: no están verificados y no suman.")
    if rep["clock_warning"]:
        out.append("Se detectó un cambio en el reloj del sistema: estos datos pueden no ser fiables.")
    return out


def day_insights(stats, day, today, goal_secs, time_fmt="24h"):
    out = []
    rep = stats.day_report(day)
    if rep["total"] <= 0:
        if day == today:
            out.append("Aún no has estudiado hoy. ¡Empieza una sesión cuando quieras!")
        else:
            out.append("No hay sesiones registradas este día.")
        return out + honesty_insights(rep)
    out.extend(honesty_insights(rep))
    prev = [stats.total(day - dt.timedelta(days=i)) for i in range(1, 8)]
    prev_active = [p for p in prev if p >= 60]
    y = prev[0]
    if y >= 60:
        d = pct_delta(rep["total"], y)
        if d is not None and abs(d) >= 5:
            out.append(f"Estudiaste un {abs(d):.0f}% {'más' if d > 0 else 'menos'} que el día anterior "
                       f"({fmt_dur(rep['total'])} vs {fmt_dur(y)}).")
    if len(prev_active) >= 3:
        avg = sum(prev_active) / len(prev_active)
        d = pct_delta(rep["total"], avg)
        if d is not None and abs(d) >= 10:
            out.append(f"Estás {abs(d):.0f}% {'por encima' if d > 0 else 'por debajo'} de tu promedio de los últimos "
                       f"7 días ({fmt_dur(avg)} por día de estudio).")
    starts = []
    for i in range(1, 15):
        pd = day - dt.timedelta(days=i)
        sl = stats.by_day.get(pd)
        if sl and stats.total(pd) >= 60:
            starts.append((min(s.start for s in sl) - dt.datetime.combine(pd, dt.time.min)).total_seconds() / 60)
    if len(starts) >= 3 and rep["first"]:
        habitual = sum(starts) / len(starts)
        mine = (rep["first"] - dt.datetime.combine(day, dt.time.min)).total_seconds() / 60
        diff = habitual - mine
        if abs(diff) >= 20:
            out.append(f"Empezaste {fmt_dur(abs(diff) * 60)} {'antes' if diff > 0 else 'después'} de lo habitual "
                       f"(lo normal es hacia las {fmt_clock(habitual, time_fmt)}).")
    if rep["efficiency"] is not None and rep["window"] >= 1800:
        e = rep["efficiency"] * 100
        if e >= 85:
            out.append(f"Gran concentración: el {e:.0f}% del tiempo de tus sesiones fue estudio real.")
        elif e < 50:
            out.append(f"Solo el {e:.0f}% del tiempo de tus sesiones fue estudio real; hubo muchas pausas o descansos.")
    if rep["longest"] >= 600:
        best_prev = 0.0
        for i in range(1, 15):
            pr = stats.day_report(day - dt.timedelta(days=i))
            best_prev = max(best_prev, pr["longest"])
        if best_prev and rep["longest"] > best_prev:
            out.append(f"¡Nuevo récord reciente! Tu bloque continuo más largo fue de {fmt_dur(rep['longest'])}.")
    if goal_secs:
        if rep["total"] >= goal_secs:
            out.append(f"Meta diaria cumplida ({fmt_dur(goal_secs)}). ¡Bien hecho!")
        else:
            falta = goal_secs - rep["total"]
            out.append(f"Te faltan {fmt_dur(falta)} para la meta diaria de {fmt_dur(goal_secs)}.")
    if stats.first_day and (day - stats.first_day).days < 3:
        out.append("Estás empezando: con unos días más podré compararte con tu propio historial y afinar los consejos.")
    if len(rep["by_subject"]) > 1:
        top = max(rep["by_subject"].items(), key=lambda kv: kv[1])
        out.append(f"Tu materia principal ocupó el {top[1] / rep['total'] * 100:.0f}% del tiempo.")
    return out


def range_insights(stats, kind, rep, prev_rep, today, goal_secs, subject_name, time_fmt="24h"):
    out = []
    label = {"week": "de la semana", "month": "del mes", "total": "de todo tu historial"}[kind]
    if rep["total"] <= 0:
        return ["Todavía no hay estudio registrado en este periodo."] + honesty_insights(rep)
    out.extend(honesty_insights(rep))
    if prev_rep and prev_rep["total"] >= 60 and kind != "total":
        d = pct_delta(rep["total"], prev_rep["total"])
        if d is not None and abs(d) >= 3:
            prev_lbl = "la semana anterior" if kind == "week" else "el mes anterior"
            partial = " (mismos días)" if prev_rep.get("partial") else ""
            out.append(f"Estudiaste un {abs(d):.0f}% {'más' if d > 0 else 'menos'} que {prev_lbl}{partial}: "
                       f"{fmt_dur(rep['total'])} vs {fmt_dur(prev_rep['total'])}.")
    if rep["best_day"]:
        d, t = rep["best_day"]
        out.append(f"Tu mejor día {label} fue el {DIAS[d.weekday()]} {d.day}, con {fmt_dur(t)}.")
    ndays_elapsed = len([x for x in rep["days"] if x <= today])
    if ndays_elapsed and kind != "total":
        out.append(f"Estudiaste {rep['active_days']} de {ndays_elapsed} {_plural(ndays_elapsed, 'día', 'días')} "
                   f"transcurridos.")
    if goal_secs and kind != "total":
        hit = sum(1 for d, t in zip(rep["days"], rep["totals"]) if t >= goal_secs and d <= today)
        out.append(f"Cumpliste la meta diaria {hit} {_plural(hit, 'vez', 'veces')}.")
    h = stats.best_hour(rep["start"], rep["end"]) if rep["sessions"] >= 3 else None
    if h is not None:
        out.append(f"La franja en la que más tiempo estudias es de {fmt_clock(h * 60, time_fmt)} a "
                   f"{fmt_clock(((h + 1) % 24) * 60, time_fmt)}.")
    if rep["avg_start"] is not None and kind != "total":
        out.append(f"Sueles empezar hacia las {fmt_clock(rep['avg_start'], time_fmt)} y terminar hacia las "
                   f"{fmt_clock(rep['avg_end'], time_fmt)}.")
    wd = rep["by_weekday"]
    # Con menos de dos semanas, «el día más fuerte» sería casualidad.
    if max(wd) > 0 and rep["active_days"] >= 10:
        out.append(f"El {DIAS[wd.index(max(wd))]} es tu día más fuerte "
                   f"({fmt_dur(max(wd))} de media).")
    if kind == "total":
        if stats.first_day and (today - stats.first_day).days >= 59:
            now = stats.total_range(today - 29 * DAY, today)
            before = stats.total_range(today - 59 * DAY, today - 30 * DAY)
            change = pct_delta(now, before)
            if change is not None and abs(change) >= 5:
                out.append(f"En los últimos 30 días estudiaste un {abs(change):.0f}% "
                           f"{'más' if change > 0 else 'menos'} que en los 30 anteriores.")
        out.append(f"Racha actual: {stats.streak(today)} {_plural(stats.streak(today), 'día', 'días')}; "
                   f"mejor racha: {stats.best_streak()}.")
    return out
