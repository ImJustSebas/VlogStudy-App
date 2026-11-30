from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, ComboBox, StrongBodyLabel

from ..categories import LABELS, Classifier, app_key, site_key
from ..util import fmt_dur
from ..widgets import Card, Heading, muted
from .base import BaseView, set_combo

LIMIT = 60


class AppsView(BaseView):
    def __init__(self, app):
        super().__init__(app, "apps")
        self.scope = ""
        self.v.addWidget(Heading("Apps"))
        self.v.addWidget(muted("Apps y sitios usados durante tus sesiones. Elige qué cuenta como estudio o "
                               "distracción; el cambio se aplica también a tu historial."))
        row = QHBoxLayout()
        row.addWidget(CaptionLabel("Categorías para"))
        self.scope_sel = ComboBox()
        self.scope_sel.setMinimumWidth(220)
        self.scope_sel.currentIndexChanged.connect(lambda _: self._set_scope(self.scope_sel.currentData()))
        row.addWidget(self.scope_sel)
        row.addStretch(1)
        self.v.addLayout(row)
        self.list_w = QWidget()
        self.list = QVBoxLayout(self.list_w)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(8)
        self.v.addWidget(self.list_w)
        self.v.addStretch(1)

    def signature(self):
        return super().signature() + (self.scope,)

    def reload(self):
        options = [("", "Todas las materias")] + [(s["id"], s["name"]) for s in self.app.store.data["subjects"]]
        set_combo(self.scope_sel, options, self.scope)
        self.scope = self.scope_sel.currentData()
        self.render()

    def _set_scope(self, scope):
        self.scope = scope
        self.render()

    def render(self):
        self.rebuild(self.list, self._cards())

    def _cards(self):
        store = self.app.store
        entries = {}
        for row in store.usage_summary():
            key = site_key(row["site"]) if row["site"] else app_key(row["app"])
            entry = entries.setdefault(key, dict(row, secs=0.0))
            entry["secs"] += row["secs"]
        if not entries:
            card = Card()
            card.add(muted("Todavía no hay actividad. Aparecerá aquí después de tu próxima sesión (se puede "
                           "desactivar en Ajustes)."))
            self.list.addWidget(card)
            return
        rules = store.category_rules()
        classifier = Classifier(rules)
        for key, e in sorted(entries.items(), key=lambda kv: -kv[1]["secs"])[:LIMIT]:
            card = Card(pad=12)
            row = QHBoxLayout()
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(StrongBodyLabel(e["site"] or e["name"]))
            detail = f"{e['name']}  ·  " if e["site"] else ""
            col.addWidget(CaptionLabel(f"{detail}{fmt_dur(e['secs'])}"))
            row.addLayout(col, 1)
            combo = ComboBox()
            combo.setMinimumWidth(190)
            if self.scope:
                set_combo(combo, [(None, "Igual que en general")] + LABELS, rules.get((key, self.scope)))
            else:
                set_combo(combo, LABELS, classifier.category(e["app"], e["site"], e["kind"]))
            combo.currentIndexChanged.connect(lambda _, k=key, c=combo: self._set(k, c.currentData()))
            row.addWidget(combo)
            card.v.addLayout(row)
            self.list.addWidget(card)
            yield

    def _set(self, key, category):
        self.app.store.set_category(key, self.scope, category)
        self.app.request_analysis()
        QTimer.singleShot(0, self.render)
