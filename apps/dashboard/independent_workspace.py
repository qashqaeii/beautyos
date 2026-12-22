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
    if section is not None:
        from django.http import Http404
        raise Http404
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    return render(request, "dashboard/independent_home.html")
