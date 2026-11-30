from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, CheckBox, FluentIcon, LineEdit, PushButton, TransparentToolButton

from ..widgets import clear_layout


class TaskList(QWidget):

    def __init__(self, app, subject_id, session_id=None):
        super().__init__()
        self.app, self.subject_id, self.session_id = app, subject_id, session_id
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        v.addWidget(CaptionLabel("Tareas"))
        self.items = QVBoxLayout()
        v.addLayout(self.items)
        row = QHBoxLayout()
        self.field = LineEdit()
        self.field.setPlaceholderText("Nueva tarea de esta materia (opcional)")
        self.field.returnPressed.connect(self._add)
        row.addWidget(self.field, 1)
        add = PushButton(FluentIcon.ADD, "Añadir")
        add.clicked.connect(self._add)
        row.addWidget(add)
        v.addLayout(row)
        self.rebuild()

    def set_subject(self, subject_id):
        self.subject_id = subject_id
        self.rebuild()

    def rebuild(self):
        clear_layout(self.items)
        for task in self.app.store.tasks(self.subject_id, self.session_id):
            row = QHBoxLayout()
            check = CheckBox(task["title"])
            check.setChecked(bool(task["done_at"]))
            check.toggled.connect(lambda done, tid=task["id"]: self.app.store.set_task_done(tid, done,
                                                                                         self.session_id))
            row.addWidget(check, 1)
            remove = TransparentToolButton(FluentIcon.DELETE)
            remove.clicked.connect(lambda _=False, tid=task["id"]: self._remove(tid))
            row.addWidget(remove)
            self.items.addLayout(row)

    def _add(self):
        title = self.field.text().strip()
        if title:
            self.app.store.add_task(self.subject_id, title)
            self.field.clear()
            self.rebuild()

    def _remove(self, task_id):
        self.app.store.delete_task(task_id)
        QTimer.singleShot(0, self.rebuild)
