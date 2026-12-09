from apps.staff.request_forms import SpecialistRequestForm
from apps.staff.task_forms import SpecialistTaskForm


def test_specialist_request_dates_teleport_inside_native_dialog():
    form = SpecialistRequestForm()
    for name in ("start_date", "end_date"):
        assert form.fields[name].widget.attrs["portal_target"] == "#sr-dialog"
        assert 'x-teleport="#sr-dialog"' in str(form[name])


def test_specialist_task_date_teleports_inside_native_dialog():
    form = SpecialistTaskForm()
    assert 'x-teleport="#st-dialog"' in str(form["due_date"])
