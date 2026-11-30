import datetime as dt
import time

from .storage import new_id

WORK, BREAK = "work", "break"
MAX_GAP = 60
CLOCK_TOLERANCE = 120


class StudyEngine:
    def __init__(self, clock=time.monotonic, wall=dt.datetime.now):
        self.clock = clock
        self.wall = wall
        self.reset()

    def reset(self):
        self.status = "idle"
        self.paused = False
        self.mode = None
        self.subject = None
        self.cfg = {}
        self.phases = []
        self.idx = 0
        self.phase_elapsed = 0.0
        self.last_m = None
        self.seg_start = None
        self.seg_secs = 0.0
        self.segments = []
        self.break_secs = 0.0
        self.started_at = None
        self.auto_next = True
        self.pauses = []
        self.pause_open = None
        self.last_wall = None
        self.idle_removed = 0.0
        self.flags = set()
        self.sid = None
        self.goal = ""
        self.phase_log = []

    @property
    def active(self):
        return self.status in (WORK, BREAK)

    @property
    def cycles_total(self):
        return sum(1 for k, _ in self.phases if k == WORK)

    @property
    def cycle_index(self):
        return sum(1 for k, _ in self.phases[: self.idx + 1] if k == WORK)

    @property
    def phase_duration(self):
        return self.phases[self.idx][1] if self.phases else None

    def remaining(self):
        d = self.phase_duration
        return None if d is None else max(0.0, d - self.phase_elapsed)

    def progress(self):
        d = self.phase_duration
        return 0.0 if not d else min(1.0, self.phase_elapsed / d)

    def study_secs(self):
        return sum(s for _, s in self.segments) + self.seg_secs

    def pause_reason(self):
        return self.pause_open[2] if self.pause_open else None

    def planned_secs(self):
        if any(d is None for _, d in self.phases):
            return None
        return sum(d for k, d in self.phases if k == WORK)

    def start(self, mode, subject, cfg, auto_next=True, goal=""):
        phases = []
        if mode == "pomodoro":
            w, b, n = int(cfg["work"]) * 60, int(cfg["break"]) * 60, int(cfg["cycles"])
            if w <= 0 or n <= 0 or b < 0:
                raise ValueError("Configuración de pomodoro no válida")
            for i in range(n):
                phases.append((WORK, w))
                if i < n - 1 and b > 0:
                    phases.append((BREAK, b))
        elif mode == "timer":
            total = (int(cfg["hours"]) * 60 + int(cfg["minutes"])) * 60
            if total <= 0:
                raise ValueError("El temporizador debe durar al menos 1 minuto")
            phases = [(WORK, total)]
        elif mode == "stopwatch":
            phases = [(WORK, None)]
        else:
            raise ValueError(f"Modo desconocido: {mode}")
        self.reset()
        self.mode, self.subject, self.cfg = mode, subject, dict(cfg)
        self.phases = phases
        self.auto_next = auto_next
        self.status = WORK
        self.started_at = self.wall()
        self.seg_start = self.started_at
        self.last_m = self.clock()
        self.last_wall = self.started_at
        self.sid = new_id()
        self.goal = goal.strip()
        self._log_phase(self.started_at)

    def tick(self):
        events = []
        if not self.active or self.paused:
            return events
        now = self.clock()
        wall = self.wall()
        delta = max(0.0, now - self.last_m)
        wall_delta = (wall - self.last_wall).total_seconds()
        self.last_m, self.last_wall = now, wall
        if delta > MAX_GAP:
            if self.status == WORK:
                self._close_seg()
            self._set_paused("suspend", delta)
            events.append("suspended")
            return events
        if abs(wall_delta - delta) > CLOCK_TOLERANCE:
            self.flags.add("clock")
        while delta > 0 and self.active:
            kind, dur = self.phases[self.idx]
            if dur is None:
                self._acc(kind, delta)
                break
            remaining = dur - self.phase_elapsed
            if delta < remaining:
                self._acc(kind, delta)
                break
            self._acc(kind, remaining)
            delta -= remaining
            if self._end_phase(events, delta):
                break
        return events

    def pause(self):
        events = self.tick()
        if not self.active or self.paused:
            return events
        if self.status == WORK:
            self._close_seg()
        self._set_paused("manual")
        return events

    def idle_pause(self, idle):
        if not (self.active and not self.paused and self.status == WORK):
            return 0.0
        cut = self.wall() - dt.timedelta(seconds=idle)
        removed = 0.0
        if self.seg_start is not None:
            keep = max(0.0, min(self.seg_secs, (cut - self.seg_start).total_seconds()))
            removed = self.seg_secs - keep
            self.seg_secs = keep
            self.phase_elapsed = max(0.0, self.phase_elapsed - removed)
        self._close_seg()
        kept = []
        for start, secs in self.segments:
            keep = max(0.0, min(secs, (cut - start).total_seconds()))
            removed += secs - keep
            if keep > 0.5:
                kept.append((start, keep))
        self.segments = kept
        self.idle_removed += removed
        self._set_paused("idle", idle)
        return removed

    def resume(self):
        if not (self.active and self.paused):
            return
        self._unpause()
        if self.status == WORK and self.seg_start is None:
            self._open_seg(0)

    def skip(self):
        events = self.tick()
        if not self.active:
            return events
        if self.phases[self.idx][1] is None or len(self.phases) == 1:
            return events
        was_paused = self.paused
        if was_paused:
            self._unpause()
        self._end_phase(events, 0.0, skipped=True)
        if was_paused and self.active and not self.paused:
            self._set_paused("manual")
        return events

    def finish(self):
        if not self.active:
            return None
        self.tick()
        completed = self.status == "finished"
        self._close_seg()
        rec = self._build(self.segments, completed=completed)
        self.reset()
        return rec

    def take_result(self):
        if self.status != "finished":
            return None
        rec = self._build(self.segments, completed=True)
        self.reset()
        return rec

    def discard(self):
        self.reset()

    def provisional_record(self):
        segs = list(self.segments)
        if self.seg_start is not None and self.seg_secs > 0.5:
            segs.append((self.seg_start, self.seg_secs))
        if not segs:
            return None
        rec = self._build(segs, completed=False)
        rec["live"] = True
        return rec

    def _acc(self, kind, x):
        self.phase_elapsed += x
        if kind == WORK:
            self.seg_secs += x
        else:
            self.break_secs += x

    def _set_paused(self, reason, offset=0.0):
        self.paused = True
        self.last_m = None
        start = self.wall() - dt.timedelta(seconds=offset)
        self.pause_open = (start, self.clock() - offset, reason, self.status)

    def _unpause(self):
        entry = self._open_pause_entry()
        if entry:
            self.pauses.append(entry)
        self.pause_open = None
        self.paused = False
        self.last_m = self.clock()
        self.last_wall = self.wall()

    def _open_pause_entry(self):
        if not self.pause_open:
            return None
        start, mono, reason, kind = self.pause_open
        secs = max(self.clock() - mono, (self.wall() - start).total_seconds())
        if secs < 1:
            return None
        return [start.isoformat(timespec="seconds"), round(secs, 1), reason, kind]

    def _open_seg(self, offset):
        if self.status == WORK and self.seg_start is None:
            self.seg_start = self.wall() - dt.timedelta(seconds=offset)
            self.seg_secs = 0.0

    def _close_seg(self):
        if self.seg_start is not None and self.seg_secs > 0.5:
            self.segments.append((self.seg_start, self.seg_secs))
        self.seg_start = None
        self.seg_secs = 0.0

    def _log_phase(self, start):
        kind, planned = self.phases[self.idx]
        self.phase_log.append({"kind": kind, "planned": planned, "start": start.isoformat(timespec="seconds"),
                               "end": None, "secs": 0.0, "skipped": False})

    def _end_phase(self, events, leftover, skipped=False):
        if self.phases[self.idx][0] == WORK:
            self._close_seg()
        boundary = self.wall() - dt.timedelta(seconds=leftover)
        self.phase_log[-1].update(end=boundary.isoformat(timespec="seconds"),
                                  secs=round(self.phase_elapsed, 1), skipped=skipped)
        self.idx += 1
        self.phase_elapsed = 0.0
        if self.idx >= len(self.phases):
            self.status = "finished"
            events.append("finished")
            return True
        self.status = self.phases[self.idx][0]
        self._log_phase(boundary)
        events.append("phase_change")
        if not self.auto_next:
            self._set_paused("wait", leftover)
            return True
        if self.status == WORK:
            self._open_seg(leftover)
        return False

    def _build(self, segs, completed):
        segs = [(s, float(sec)) for s, sec in segs if sec > 0.5]
        subj = self.subject or {}
        total = sum(sec for _, sec in segs)
        start = segs[0][0] if segs else self.started_at
        now = self.wall()
        last_s, last_sec = segs[-1] if segs else (now, 0.0)
        phases = [dict(p) for p in self.phase_log]
        if phases and phases[-1]["end"] is None:
            phases[-1].update(end=now.isoformat(timespec="seconds"), secs=round(self.phase_elapsed, 1))
        open_pause = self._open_pause_entry()
        pauses = self.pauses + ([open_pause] if open_pause else [])
        return {
            "id": self.sid,
            "created": self.started_at.isoformat(timespec="seconds"),
            "goal": self.goal,
            "phases": phases,
            "subject_id": subj.get("id"),
            "subject_name": subj.get("name"),
            "subject_color": subj.get("color"),
            "mode": self.mode,
            "date": start.date().isoformat(),
            "start": start.isoformat(timespec="seconds"),
            "end": (last_s + dt.timedelta(seconds=last_sec)).isoformat(timespec="seconds"),
            "seconds": int(round(total)),
            "segments": [[s.isoformat(timespec="seconds"), round(sec, 1)] for s, sec in segs],
            "planned_seconds": self.planned_secs(),
            "break_seconds": int(round(self.break_secs)),
            "completed": completed,
            "pauses": [list(p) for p in pauses],
            "idle_removed_seconds": int(round(self.idle_removed)),
            "flags": sorted(self.flags),
            "cfg": dict(self.cfg),
        }


def manual_record(subject, start, minutes):
    secs = int(minutes * 60)
    return {
        "id": new_id(),
        "subject_id": (subject or {}).get("id"),
        "subject_name": (subject or {}).get("name"),
        "subject_color": (subject or {}).get("color"),
        "mode": "manual",
        "date": start.date().isoformat(),
        "start": start.isoformat(timespec="seconds"),
        "end": (start + dt.timedelta(seconds=secs)).isoformat(timespec="seconds"),
        "seconds": secs,
        "segments": [[start.isoformat(timespec="seconds"), float(secs)]],
        "planned_seconds": None,
        "break_seconds": 0,
        "completed": True,
        "cfg": {},
    }
