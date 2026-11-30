import datetime as dt
import math
import random
from bisect import bisect_left
from collections import Counter, defaultdict
from statistics import fmean as mean, median

from .categories import BAD, IGNORE, Classifier
from .util import DIAS, fmt_clock, fmt_dur

MIN_GROUP = 5
MIN_BAND = 3
RESAMPLES = 800
# Hasta este tamaño se remuestrea; por encima, la aproximación normal da el mismo intervalo al instante.
RESAMPLE_LIMIT = 400
# Con historial abundante solo se mira lo reciente, para seguir los cambios de hábitos.
RECENT_DAYS = 120
RECENT_MIN = 60
# Peso (en sesiones) de la media general al ordenar grupos: evita que gane uno pequeño por suerte.
PRIOR = 4
PERSONAL_MIN = 20
MIN_POINTS = 3
INTERRUPTIONS = ("manual", "idle", "suspend")
RETURN_WINDOW = 120
PART_NAMES = {"apps": "Apps", "pauses": "Pausas", "block": "Continuidad", "plan": "Plan", "rating": "Tu valoración"}
WEIGHTS = {"apps": 0.30, "pauses": 0.25, "block": 0.15, "plan": 0.15, "rating": 0.15}


def _time(iso):
    return dt.datetime.fromisoformat(iso)


def _segments(session):
    return [(_time(s), _time(s) + dt.timedelta(seconds=float(n))) for s, n in session["segments"]]


def _pauses(session):
    return [(_time(s), float(n), reason, kind) for s, n, reason, kind in session.get("pauses") or ()]


def _studied_between(segments, a, b):
    return sum(max(0.0, (min(e, b) - max(s, a)).total_seconds()) for s, e in segments)


def _longest_block(segments, gap=60):
    best, start, end = 0.0, None, None
    for s, e in sorted(segments):
        if end is not None and (s - end).total_seconds() <= gap:
            end = max(end, e)
        else:
            start, end = s, e
        best = max(best, (end - start).total_seconds())
    return best


def _usage_totals(rows, classifier, subject_id, a=None, b=None):
    tracked = bad = music = 0.0
    culprits = Counter()
    for r in rows:
        if r["phase"] != "work":
            continue
        secs = r["secs"]
        if a is not None:
            start = _time(r["start"])
            end = start + dt.timedelta(seconds=secs)
            secs = max(0.0, (min(end, b) - max(start, a)).total_seconds())
        category = classifier.category(r["app"], r.get("site"), r.get("kind"), subject_id)
        if category == IGNORE or secs <= 0:
            continue
        tracked += secs
        if r.get("track"):
            music += secs
        if category in BAD:
            bad += secs
            culprits[r.get("site") or r["name"]] += secs
    return tracked, bad, music, culprits


def session_metrics(session, rows, classifier):
    segments = _segments(session)
    study = float(session["seconds"])
    interruptions = sorted(p for p in _pauses(session) if p[2] in INTERRUPTIONS and p[3] == "work")
    first_pause = None
    if interruptions:
        first_pause = _studied_between(segments, dt.datetime.min, interruptions[0][0]) / 60
    longest = _longest_block(segments)
    planned = session.get("planned_seconds")
    tracked, distracted, music, culprits = _usage_totals(rows, classifier, session.get("subject_id"))
    rating = session.get("rating") or {}
    parts, score = {}, None
    if study >= 60:
        if tracked >= 60:
            parts["apps"] = 1 - distracted / tracked
        per_hour = len(interruptions) / (study / 3600)
        parts["pauses"] = 1 / (1 + per_hour / 3)
        parts["block"] = min(1.0, longest / min(1500.0, study))
        if planned:
            parts["plan"] = min(1.0, study / planned)
        if rating.get("focus"):
            parts["rating"] = (rating["focus"] - 1) / 4
        score = 100 * sum(parts[k] * WEIGHTS[k] for k in parts) / sum(WEIGHTS[k] for k in parts)
    status = session.get("status", "ok")
    return {
        "id": session["id"], "start": _time(session["start"]), "status": status,
        "subject_id": session.get("subject_id"), "mode": session.get("mode"), "cfg": session.get("cfg") or {},
        "completed": bool(session.get("completed")) and status == "ok",
        "study": study, "planned": planned, "pauses": len(interruptions),
        "pauses_per_hour": len(interruptions) / (study / 3600) if study >= 60 else None,
        "first_pause_min": first_pause, "longest": longest,
        "tracked": tracked, "distracted": distracted, "culprits": dict(culprits),
        "distraction_share": distracted / tracked if tracked >= 60 else None,
        "music_share": music / tracked if tracked >= 60 else None,
        "rating": rating, "score": score, "parts": {k: round(v * 100) for k, v in parts.items()},
    }


def _variance(values, center):
    return sum((x - center) ** 2 for x in values) / (len(values) - 1) if len(values) > 1 else 0.0


def compare(a, b, min_effect=MIN_POINTS, resamples=RESAMPLES):
    """Diferencia de medias con un intervalo del 90 %, con el método adecuado al tamaño de la muestra."""
    ma, mb = mean(a), mean(b)
    diff = ma - mb
    if len(a) + len(b) <= RESAMPLE_LIMIT:
        rng = random.Random(1234)
        diffs = sorted(mean(rng.choices(a, k=len(a))) - mean(rng.choices(b, k=len(b))) for _ in range(resamples))
        low, high = diffs[int(resamples * 0.05)], diffs[int(resamples * 0.95) - 1]
    else:
        margin = 1.645 * math.sqrt(_variance(a, ma) / len(a) + _variance(b, mb) / len(b))
        low, high = diff - margin, diff + margin
    similar = abs(diff) < min_effect
    return {"diff": diff, "low": low, "high": high, "similar": similar,
            "clear": not similar and (low > 0 or high < 0)}


def shrunk_mean(values, prior, weight=PRIOR):
    """Media atraída hacia la general cuanto menos datos haya."""
    return (sum(values) + prior * weight) / (len(values) + weight)


def recent_window(metrics):
    """Sesiones recientes si bastan para comparar; si no, todo el historial."""
    if not metrics:
        return metrics, False
    limit = max(m["start"] for m in metrics) - dt.timedelta(days=RECENT_DAYS)
    recent = [m for m in metrics if m["start"] >= limit]
    if RECENT_MIN <= len(recent) < len(metrics):
        return recent, True
    return metrics, False


def _finding(key, title, text, ready=True, progress=None):
    out = {"key": key, "title": title, "text": text, "ready": ready}
    if progress is not None:
        out["progress"] = round(max(0.0, min(1.0, progress)), 3)
    return out


def _missing(key, title, what, need, total=None, hint=""):
    text = f"Faltan {need} {'sesión' if need == 1 else 'sesiones'} {what}."
    if hint:
        text = f"{hint} {text}"
    return _finding(key, title, text, False, 1 - need / total if total else None)


def _confidence(result):
    return "La diferencia es consistente." if result["clear"] else "Es solo una tendencia: aún puede deberse al azar."


def _band_label(band, fmt):
    return f"{fmt_clock(band * 120, fmt)} y {fmt_clock((band * 120 + 120) % 1440, fmt)}"


def hours_findings(metrics, fmt):
    scored = [m for m in metrics if m["score"] is not None]
    bands = defaultdict(list)
    for m in scored:
        bands[m["start"].hour // 2].append(m)
    usable = {k: v for k, v in bands.items() if len(v) >= MIN_BAND}
    if len(usable) < 2:
        have = sorted((len(v) for v in bands.values()), reverse=True) + [0, 0]
        need = sum(max(0, MIN_BAND - n) for n in have[:2])
        hint = ""
        if scored:
            top = max(bands, key=lambda k: mean(m["score"] for m in bands[k]))
            hint = (f"Primera señal: tu mejor sesión media va entre las {_band_label(top, fmt)} "
                    f"({mean(m['score'] for m in bands[top]):.0f}/100).")
        return [_missing("hours", "Tus mejores horas", "repartidas en al menos dos horarios distintos", need,
                         MIN_BAND * 2, hint)], None
    overall = mean(m["score"] for m in scored)
    best = max(usable, key=lambda k: shrunk_mean([m["score"] for m in usable[k]], overall))
    others = [m["score"] for k, v in usable.items() if k != best for m in v]
    result = compare([m["score"] for m in usable[best]], others)
    if result["similar"]:
        text = f"Tu enfoque es parecido en todos los horarios (unos {mean(others):.0f}/100)."
    else:
        text = (f"Rindes mejor entre las {_band_label(best, fmt)}: enfoque medio "
                f"{mean(m['score'] for m in usable[best]):.0f}/100 frente a {mean(others):.0f}/100 en otros "
                f"horarios ({len(usable[best])} sesiones). {_confidence(result)}")
    out = [_finding("hours", "Tus mejores horas", text)]
    usual = mean(m["pauses_per_hour"] for m in scored)
    calm = min(usable, key=lambda k: shrunk_mean([m["pauses_per_hour"] for m in usable[k]], usual))
    firsts = [m["first_pause_min"] for m in usable[calm] if m["first_pause_min"] is not None]
    extra = f" Cuando pausas, la primera pausa llega hacia el minuto {median(firsts):.0f}." if firsts else ""
    out.append(_finding("calm_hours", "Cuándo estudias de corrido",
                        f"Pausas menos entre las {_band_label(calm, fmt)}: "
                        f"{mean(m['pauses_per_hour'] for m in usable[calm]):.1f} pausas por hora de estudio.{extra}"))
    return out, {"band": best, "clear": result["clear"]}


def weekday_finding(metrics):
    days = defaultdict(list)
    for m in metrics:
        if m["score"] is not None:
            days[m["start"].weekday()].append(m["score"])
    usable = {k: v for k, v in days.items() if len(v) >= MIN_BAND}
    if len(usable) < 2:
        return None
    overall = mean(x for v in usable.values() for x in v)
    best = max(usable, key=lambda k: shrunk_mean(usable[k], overall))
    others = [x for k, v in usable.items() if k != best for x in v]
    result = compare(usable[best], others)
    if result["similar"]:
        return _finding("weekday", "Tu mejor día", "Te concentras de forma parecida todos los días.")
    return _finding("weekday", "Tu mejor día", f"El {DIAS[best]} es cuando mejor te concentras "
                    f"({mean(usable[best]):.0f}/100 frente a {mean(others):.0f}/100). {_confidence(result)}")


def break_samples(session, rows, classifier):
    phases = session.get("phases") or []
    segments, pauses = _segments(session), _pauses(session)
    per_length = defaultdict(list)
    for i, ph in enumerate(phases):
        if ph["kind"] != "break" or not ph["planned"] or ph["skipped"]:
            continue
        b_start, b_end = _time(ph["start"]), _time(ph["end"])
        extra = sum(n for s, n, _r, kind in pauses if kind == "break" and b_start <= s <= b_end)
        length = round(ph["planned"] / 60)
        nxt = phases[i + 1] if i + 1 < len(phases) else None
        if nxt is None or not nxt["planned"]:
            per_length[length].append({"share": 0.0, "return": extra, "pauses": 0, "abandon": 1.0,
                                       "distraction": None})
            continue
        w_start, w_end = _time(nxt["start"]), _time(nxt["end"])
        inside = sorted(p for p in pauses if p[3] == "work" and w_start <= p[0] <= w_end)
        first = None
        count = 0
        for start, secs, reason, _kind in inside:
            late = (start - w_start).total_seconds() > RETURN_WINDOW
            if reason == "wait" or (reason == "idle" and not late):
                extra += secs
            elif reason in INTERRUPTIONS:
                count += 1
                first = first or start
        done = _studied_between(segments, w_start, first or w_end)
        tracked, bad, _music, _c = _usage_totals(rows, classifier, session.get("subject_id"), w_start, w_end)
        finished = nxt["skipped"] or nxt["secs"] >= nxt["planned"] - 1
        per_length[length].append({
            "share": min(1.0, done / nxt["planned"]), "return": extra, "pauses": count,
            "abandon": 0.0 if finished else 1.0, "distraction": bad / tracked if tracked >= 60 else None})
    out = {}
    for length, items in per_length.items():
        summary = {}
        for key in ("share", "return", "pauses", "abandon", "distraction"):
            values = [x[key] for x in items if x[key] is not None]
            summary[key] = mean(values) if values else None
        out[length] = summary
    return out


def breaks_finding(sessions, usage, classifier):
    groups, experiment = defaultdict(list), defaultdict(list)
    for s in sessions:
        if s.get("mode") != "pomodoro":
            continue
        for length, sample in break_samples(s, usage.get(s["id"], []), classifier).items():
            groups[length].append(sample)
            if (s.get("cfg") or {}).get("experiment"):
                experiment[length].append(sample)
    title = "Qué descanso te conviene"
    randomized = sum(1 for v in experiment.values() if len(v) >= MIN_GROUP) >= 2
    if randomized:
        groups = experiment
    top = sorted(groups, key=lambda k: -len(groups[k]))[:2]
    if len(top) < 2:
        return _finding("breaks", title, "Usa dos duraciones de descanso distintas (o activa el modo experimento) "
                        "para poder compararlas.", False), None
    need = sum(max(0, MIN_GROUP - len(groups[k])) for k in top)
    if need:
        return _missing("breaks", title, f"con descansos de {top[0]} y {top[1]} min", need, MIN_GROUP * 2), None
    x, y = top
    result = compare([v["share"] for v in groups[x]], [v["share"] for v in groups[y]], min_effect=0.03)
    if result["diff"] < 0:
        x, y = y, x

    def describe(length):
        def avg(key):
            values = [v[key] for v in groups[length] if v[key] is not None]
            return mean(values) if values else None
        text = (f"con {length} min estudias sin pausar el {avg('share') * 100:.0f}% del bloque siguiente, tardas "
                f"{fmt_dur(avg('return'))} extra en volver, haces {avg('pauses'):.1f} pausas y abandonas el "
                f"{avg('abandon') * 100:.0f}% de las veces")
        if avg("distraction") is not None:
            text += f" ({avg('distraction') * 100:.0f}% en distracciones)"
        return text

    verdict = (f"Te conviene más el descanso de {x} min." if result["clear"]
               else "Todavía no hay una diferencia clara entre ambos.")
    source = " Datos del modo experimento (orden al azar)." if randomized else \
        " Comparación sin sorteo: la hora o la materia pueden influir."
    text = f"{verdict} Tras descansar: {describe(x)}; {describe(y)}.{source}"
    return _finding("breaks", title, text), (x if result["clear"] else None)


def group_finding(key, title, groups, template, need_text):
    top = sorted(groups, key=lambda k: -len(groups[k]))[:2]
    if len(top) < 2 or min(len(groups[k]) for k in top) < MIN_GROUP:
        sizes = sorted((len(v) for v in groups.values()), reverse=True) + [0, 0]
        need = sum(max(0, MIN_GROUP - n) for n in sizes[:2])
        return _missing(key, title, need_text, need, MIN_GROUP * 2), None
    x, y = sorted(top, key=lambda k: -mean(groups[k]))
    result = compare(groups[x], groups[y])
    if result["similar"]:
        return _finding(key, title, f"Sin diferencia apreciable entre {x} y {y} "
                        f"({mean(groups[x]):.0f} y {mean(groups[y]):.0f} sobre 100)."), None
    text = template.format(x=x, y=y, mx=mean(groups[x]), my=mean(groups[y])) + " " + _confidence(result)
    return _finding(key, title, text), (x if result["clear"] else None)


def fatigue_finding(metrics):
    firsts = [m["first_pause_min"] for m in metrics if m["first_pause_min"] is not None and m["study"] >= 60]
    title = "Tu punto de fatiga"
    if len(firsts) < MIN_GROUP:
        hint = f"Primera señal: sueles parar hacia el minuto {median(firsts):.0f}." if firsts else ""
        return _missing("fatigue", title, "con alguna pausa", MIN_GROUP - len(firsts), MIN_GROUP, hint), None
    value = median(firsts)
    return _finding("fatigue", title, f"Cuando pausas, la primera pausa suele llegar a los {value:.0f} min de "
                    f"estudio ({len(firsts)} sesiones)."), value


def triggers_finding(sessions, usage, classifier):
    hits = Counter()
    for s in sessions:
        rows = usage.get(s["id"], [])
        if not rows:
            continue
        begins = [r["start"] for r in rows]
        for start, _secs, reason, kind in _pauses(s):
            if reason not in ("manual", "idle") or kind != "work":
                continue
            # Las filas vienen ordenadas: basta mirar hacia atrás desde la pausa.
            recent = None
            for i in range(bisect_left(begins, start.isoformat()) - 1, -1, -1):
                r = rows[i]
                begin = _time(r["start"])
                if begin < start and (start - begin).total_seconds() - r["secs"] <= 60:
                    recent = r
                    break
            if recent and classifier.category(recent["app"], recent.get("site"), recent.get("kind"),
                                              s.get("subject_id")) in BAD:
                hits[recent.get("site") or recent["name"]] += 1
    common = [(name, n) for name, n in hits.most_common(3) if n >= 3]
    if not common:
        return None
    listed = ", ".join(f"{name} ({n} veces)" for name, n in common)
    return _finding("triggers", "Qué precede a tus pausas", f"Antes de pausar sueles estar en: {listed}.")


def habit_findings(metrics, habits, habit_log):
    minutes = defaultdict(float)
    for m in metrics:
        if m["status"] == "ok":
            minutes[m["start"].date()] += m["study"] / 60
    out = []
    for h in habits:
        created = dt.date.fromisoformat(h["created"])
        removed = dt.date.fromisoformat(h["removed"]) if h.get("removed") else None
        done, missed = [], []
        for day, total in minutes.items():
            if day < created or (removed and day >= removed):
                continue
            (done if h["id"] in habit_log.get(day.isoformat(), []) else missed).append(total)
        if len(done) < MIN_GROUP or len(missed) < MIN_GROUP:
            continue
        result = compare(done, missed, min_effect=5)
        out.append(_finding(f"habit:{h['id']}", f"Hábito: {h['name']}",
                            f"Los días con estudio en que lo cumples estudias {fmt_dur(mean(done) * 60)} de media; "
                            f"cuando no, {fmt_dur(mean(missed) * 60)}. {_confidence(result)}"))
    return out


def goals_finding(metrics, tasks_done):
    answers = [{"yes": 1.0, "partial": 0.5, "no": 0.0}[m["rating"]["goal"]] for m in metrics
               if m["rating"].get("goal") in ("yes", "partial", "no")]
    parts = []
    if answers:
        parts.append(f"Cumpliste tus objetivos en un {mean(answers) * 100:.0f}% ({len(answers)} sesiones valoradas; "
                     "«en parte» cuenta la mitad).")
    if tasks_done:
        parts.append(f"Tareas completadas: {tasks_done}.")
    return _finding("goals", "Objetivos y tareas", " ".join(parts)) if parts else None


def daily_totals(metrics):
    out = defaultdict(float)
    for m in metrics:
        if m["status"] == "ok":
            out[m["start"].date()] += m["study"]
    return {day: secs for day, secs in out.items() if secs >= 60}


def theil_sen(values):
    """Pendiente típica entre todos los pares: una semana excepcional no la distorsiona."""
    slopes = [(values[j] - values[i]) / (j - i) for i in range(len(values)) for j in range(i + 1, len(values))]
    return median(slopes) if slopes else 0.0


def trend_finding(days, today):
    title = "Tu tendencia"
    past = {d: v for d, v in days.items() if d <= today}
    if not past:
        return None
    span = (today - min(past)).days + 1
    if span < 14:
        return _finding("trend", title, f"Con dos semanas de historial verás si vas a más o a menos. "
                        f"Llevas {span} {'día' if span == 1 else 'días'}.", False, span / 14)

    def week(back):
        end = today - dt.timedelta(days=7 * back)
        return sum(past.get(end - dt.timedelta(days=i), 0.0) for i in range(7))

    if span < 28:
        now, before = week(0), week(1)
        if not before:
            return _finding("trend", title, f"En los últimos 7 días estudiaste {fmt_dur(now)}.")
        change = (now - before) / before * 100
        word = "parecido a" if abs(change) < 10 else f"un {abs(change):.0f}% {'más' if change > 0 else 'menos'} que"
        return _finding("trend", title, f"Los últimos 7 días estudiaste {word} los 7 anteriores "
                        f"({fmt_dur(now)} y {fmt_dur(before)}). Aún es pronto para hablar de tendencia.")
    weeks = [week(back) for back in range(min(12, span // 7) - 1, -1, -1)]
    slope, usual = theil_sen(weeks), median(weeks)
    if abs(slope) < max(600.0, usual * 0.04):
        text = f"Tu ritmo es estable: unos {fmt_dur(usual)} por semana."
    else:
        text = (f"Tu estudio semanal {'sube' if slope > 0 else 'baja'} unos {fmt_dur(abs(slope))} cada semana "
                f"(lo habitual son {fmt_dur(usual)}).")
    return _finding("trend", title, f"{text} Calculado con las últimas {len(weeks)} semanas.")


def _quantile(ordered, q):
    pos = (len(ordered) - 1) * q
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)


def rhythm_finding(days, today, goal_secs=0):
    """Constancia y meta realista, medidas sobre las últimas semanas."""
    title = "Tu ritmo y tu meta"
    past = [d for d in days if d <= today]
    if not past:
        return None
    window = min(56, (today - min(past)).days + 1)
    # El día en curso solo cuenta si ya hubo estudio, para no penalizar una mañana sin empezar.
    recent = [days[d] for d in past if (today - d).days < window]
    if len(recent) < MIN_GROUP:
        need = MIN_GROUP - len(recent)
        return _finding("rhythm", title, f"Faltan {need} {'día' if need == 1 else 'días'} con estudio para conocer "
                        "tu ritmo.", False, len(recent) / MIN_GROUP)
    counted = max(len(recent), window if today in days else window - 1)
    per_week = len(recent) / counted * 7
    ordered = sorted(recent)
    text = f"Estudias unos {per_week:.0f} de cada 7 días y un día típico son {fmt_dur(median(ordered))}."
    suggested = max(15, round(_quantile(ordered, 0.6) / 900) * 15)
    if goal_secs:
        hit = sum(1 for v in ordered if v >= goal_secs) / len(ordered)
        if hit < 0.3 and suggested * 60 < goal_secs:
            text += (f" Llegas a tu meta el {hit * 100:.0f}% de esos días: con {fmt_dur(suggested * 60)} sería "
                     "exigente pero alcanzable.")
        elif hit > 0.85 and suggested * 60 > goal_secs:
            text += (f" Cumples tu meta el {hit * 100:.0f}% de esos días: puedes subirla a "
                     f"{fmt_dur(suggested * 60)}.")
        else:
            text += f" Cumples tu meta el {hit * 100:.0f}% de esos días."
    else:
        text += f" Una meta diaria de {fmt_dur(suggested * 60)} encajaría contigo."
    return _finding("rhythm", title, text)


def recommend(m, context, fmt="24h"):
    if m["distraction_share"] is not None and m["distraction_share"] >= 0.15 and m["distracted"] >= 120:
        name, secs = max(m["culprits"].items(), key=lambda kv: kv[1])
        return f"En esta sesión, {name} te ocupó {fmt_dur(secs)}. Ciérralo antes de empezar la próxima."
    if m["pauses"] >= 2 and m["pauses_per_hour"] and m["pauses_per_hour"] >= 3 and m["first_pause_min"] is not None:
        block = max(10, int(m["first_pause_min"] // 5) * 5)
        return (f"Hiciste {m['pauses']} pausas y la primera llegó a los {m['first_pause_min']:.0f} min. "
                f"Prueba bloques de {block} min.")
    winner = context.get("break")
    if winner is not None and m["mode"] == "pomodoro" and not m["cfg"].get("experiment") \
            and m["cfg"].get("break") != winner:
        return f"Tus datos favorecen los descansos de {winner} min. Úsalo en tu próximo pomodoro."
    if m["planned"] and m["study"] < 0.7 * m["planned"]:
        goal = max(10, int(m["study"] / 60 // 5) * 5)
        return (f"Completaste el {m['study'] / m['planned'] * 100:.0f}% del plan. Empieza con un objetivo de "
                f"{goal} min y auméntalo poco a poco.")
    if m["rating"].get("fatigue", 0) >= 4:
        return "Marcaste mucho cansancio. Descansa más antes de la próxima sesión o hazla más corta."
    hours = context.get("hours")
    if hours and hours["clear"] and m["start"].hour // 2 != hours["band"]:
        return f"Sueles rendir mejor entre las {_band_label(hours['band'], fmt)}. Agenda ahí lo más difícil."
    music = context.get("music")
    if music and m["music_share"] is not None and ("con música" if m["music_share"] >= 0.5 else "sin música") != music:
        return f"Te concentras mejor {music}. Pruébalo en la próxima sesión."
    history = context.get("scores") or []
    if m["score"] is not None and len(history) >= PERSONAL_MIN:
        # Con historial suficiente, «bueno» se mide contra la propia persona y no contra un número fijo.
        better = bisect_left(history, m["score"]) / len(history)
        if better >= 0.7 and m["score"] >= 60:
            return (f"Gran sesión: tu enfoque ({m['score']:.0f}/100) supera al {better * 100:.0f}% de tus sesiones. "
                    "Repite esta configuración.")
    elif m["score"] is not None and m["score"] >= 75:
        return f"Sesión sólida (enfoque {m['score']:.0f}/100). Repite esta configuración."
    if m["score"] is not None and m["parts"]:
        weakest = min(m["parts"], key=m["parts"].get)
        advice = {"apps": "ten abiertas solo las apps que necesitas",
                  "pauses": "anota lo que te distraiga y revísalo en el descanso",
                  "block": "intenta un bloque seguido un poco más largo",
                  "plan": "planifica una sesión algo más corta y termínala",
                  "rating": "define un objetivo concreto antes de empezar"}[weakest]
        return f"Para subir tu enfoque, {advice}."
    return "Completa al menos un minuto de estudio para recibir una recomendación."


def analyze(dataset, session_id=None, time_fmt="24h", habits_enabled=False, goal_secs=0, today=None):
    classifier = Classifier(dataset["rules"])
    usage = dataset["usage"]
    sessions = [s for s in dataset["sessions"] if s.get("mode") != "manual"]
    metrics = [session_metrics(s, usage.get(s["id"], []), classifier) for s in sessions]

    today = today or dt.date.today()
    recent, trimmed = recent_window(metrics)
    recent_ids = {m["id"] for m in recent}
    sessions_recent = [s for s in sessions if s["id"] in recent_ids]

    findings, hours = hours_findings(recent, time_fmt)
    day = weekday_finding(recent)
    if day:
        findings.append(day)
    finding, winner = breaks_finding(sessions_recent, usage, classifier)
    findings.append(finding)

    blocks = defaultdict(list)
    music = defaultdict(list)
    for m in recent:
        if m["score"] is None:
            continue
        if m["mode"] == "pomodoro" and m["cfg"].get("work"):
            blocks[m["cfg"]["work"]].append(m["score"])
        if m["music_share"] is not None:
            if m["music_share"] >= 0.5:
                music["con música"].append(m["score"])
            elif m["music_share"] <= 0.1:
                music["sin música"].append(m["score"])
    findings.append(group_finding(
        "blocks", "Duración de bloque", blocks,
        "Con bloques de {x} min tu enfoque medio es {mx:.0f}/100, frente a {my:.0f}/100 con {y} min.",
        "con dos duraciones de bloque distintas")[0])
    finding, music_winner = group_finding(
        "music", "Música", music,
        "Te concentras mejor {x} ({mx:.0f}/100) que {y} ({my:.0f}/100), según Spotify.",
        "con y sin música en Spotify")
    findings.append(finding)
    findings.append(fatigue_finding(recent)[0])
    trigger = triggers_finding(sessions_recent, usage, classifier)
    if trigger:
        findings.append(trigger)
    started = [m for m in recent if m["planned"]]
    if len(started) >= MIN_GROUP:
        left = sum(1 for m in started if not m["completed"])
        findings.append(_finding("abandon", "Sesiones sin terminar",
                                 f"No completas el plan en el {left / len(started) * 100:.0f}% de tus "
                                 f"pomodoros y temporizadores ({len(started)} en total)."))
    goals = goals_finding(metrics, dataset.get("tasks_done", 0))
    if goals:
        findings.append(goals)
    if habits_enabled:
        findings.extend(habit_findings(recent, dataset["habits"], dataset["habit_log"]))
    if trimmed:
        note = f" Basado en tus últimos {RECENT_DAYS // 30} meses."
        for item in findings:
            if item["ready"] and item["key"] != "goals":
                item["text"] += note
    days = daily_totals(metrics)
    overview = [f for f in (trend_finding(days, today), rhythm_finding(days, today, goal_secs)) if f]
    findings = overview + findings

    context = {"hours": hours, "break": winner, "music": music_winner,
               "scores": sorted(m["score"] for m in recent if m["score"] is not None and m["status"] == "ok")}
    tip = None
    target = next((m for m in metrics if m["id"] == session_id), None)
    if target:
        tip = recommend(target, context, time_fmt)
    return {
        "findings": findings,
        "scores": {m["id"]: {"score": round(m["score"]), "parts": m["parts"], "study": m["study"]}
                   for m in metrics if m["score"] is not None and m["status"] == "ok"},
        "session_id": session_id,
        "tip": tip,
    }


def focus_summary(analysis, session_ids):
    scores = (analysis or {}).get("scores", {})
    items = [scores[i] for i in session_ids if i in scores]
    total = sum(x["study"] for x in items)
    if not total:
        return None
    parts = {}
    for key in PART_NAMES:
        having = [x for x in items if key in x["parts"]]
        weight = sum(x["study"] for x in having)
        if weight:
            parts[key] = sum(x["parts"][key] * x["study"] for x in having) / weight
    return {"score": sum(x["score"] * x["study"] for x in items) / total, "parts": parts}
