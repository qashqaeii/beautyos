from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseNotAllowed
from django.shortcuts import render


@login_required
def workspace(request, section=None):
    if not request.user.is_active:
        raise PermissionDenied
    if section in {"personal-customers", "personal-services"}:
        from apps.dashboard.specialist_directory import render_directory
        return render_directory(request, None, section)
    if section == "locations":
        from apps.dashboard.specialist_locations import render_locations
        return render_locations(request, None)
    if section == "calendar":
        from apps.dashboard.specialist_calendar import render_calendar
        return render_calendar(request, None)
    if section == "personal-finance":
        from apps.dashboard.specialist_finance import render_finance
        return render_finance(request, None)
    if section == "collaboration-finance":
        from apps.dashboard.specialist_collaboration_finance import render_collaboration_finance
        return render_collaboration_finance(request, None)
    if section is not None:
        from django.http import Http404
        raise Http404
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    from apps.dashboard.independent_summary import build_summary
    return render(request, "dashboard/independent_home.html", build_summary(request.user, request.GET.get("location", "")))
