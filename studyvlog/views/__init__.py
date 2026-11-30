from .apps import AppsView
from .habits import HabitsView
from .settings import SettingsView
from .stats import StatsView
from .study import StudyView
from .subjects import SubjectsView

VIEWS = {"study": StudyView, "stats": StatsView, "subjects": SubjectsView, "apps": AppsView,
         "habits": HabitsView, "settings": SettingsView}
