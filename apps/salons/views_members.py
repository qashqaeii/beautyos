from django.contrib import messages
from django.core.exceptions import PermissionDenied
from apps.salons.entitlements import entitlements_for
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.db.models import Q, F, Value
from django.db.models.functions import Replace
from django.core.paginator import Paginator
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.salons.decorators import salon_required
from apps.salons.forms_members import InviteMemberForm
from apps.salons import invitations
from apps.salons.models import SalonInvitation, SalonMembership
from apps.salons.permissions_policy import require_permission, P_MEMBERS_MANAGE


@salon_required
@require_permission(P_MEMBERS_MANAGE)
def members_home(request):
    all_members = SalonMembership.objects.filter(salon=request.salon, is_active=True).select_related("user")
    pending = SalonInvitation.objects.filter(salon=request.salon, status=SalonInvitation.Status.PENDING).order_by("-created_at")
    q = request.GET.get("q", "").strip()[:160]
    tab = "invites" if request.GET.get("tab") == "invites" else "members"
    role = request.GET.get("role", "")
    members = all_members.order_by("role", "user__full_name", "pk")
    if q:
        replacements = (("ي", "ی"), ("ى", "ی"), ("ك", "ک"), ("‌", ""), ("ـ", ""), (" ", ""))
        name = F("user__full_name")
        for old, new in replacements:
            name = Replace(name, Value(old), Value(new))
        match = Q()
        for word in q.replace("‌", " ").split()[:8]:
            for old, new in replacements:
                word = word.replace(old, new)
            if word:
                match &= Q(directory_name__icontains=word)
        digits = q.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
        if all(ch in "0123456789+ -()" for ch in digits):
            compact = "".join(ch for ch in digits if ch.isdigit())
            for prefix in ("0098", "98", "0"):
                if compact.startswith(prefix + "9"):
                    compact = compact[len(prefix):]
                    break
            match = Q(user__phone__contains=compact) if compact else Q(pk__in=[])
        else:
            match = match | Q(user__phone__icontains=q) if match else Q(user__phone__icontains=q)
        members = members.alias(directory_name=name).filter(match)
    if role in SalonMembership.Role.values:
        members = members.filter(role=role)
    member_page = Paginator(members, 10).get_page(request.GET.get("page") if tab == "members" else 1)
    invite_page = Paginator(pending, 10).get_page(request.GET.get("page") if tab == "invites" else 1)
    return render(request, "salons/members.html", {
        "pending_invites": invite_page, "members": member_page, "invite_form": InviteMemberForm(),
        "member_page": member_page, "invite_page": invite_page, "tab": tab,
        "is_solo": entitlements_for(request.salon).is_solo,
        "member_total": all_members.count(),
        "specialist_total": all_members.filter(role=SalonMembership.Role.SPECIALIST).count(),
        "role_total": all_members.order_by().values("role").distinct().count(),
        "pending_total": pending.filter(expires_at__gte=timezone.now()).count(),
        "q": q, "role": role, "role_choices": SalonMembership.Role.choices,
        "now": timezone.now(),
    })


@salon_required
@require_permission(P_MEMBERS_MANAGE)
@require_POST
def invite_create(request):
    if entitlements_for(request.salon).is_solo:
        raise PermissionDenied("افزودن عضو دائمی در پلن متخصص مستقل ممکن نیست.")
    form = InviteMemberForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            invitations.create_invitation(
                salon=request.salon,
                inviter=request.user,
                phone=form.cleaned_data["phone"],
                role=form.cleaned_data["role"],
            )
            messages.success(request, "دعوت‌نامه ایجاد شد.")
        except ValueError as exc:
            messages.error(request, str(exc))
    elif form.errors:
        messages.error(request, "شماره موبایل و نقش را بررسی کنید.")
    return redirect("salons_members:home")


@salon_required
@require_permission(P_MEMBERS_MANAGE)
@require_POST
def invite_cancel(request, pk):
    invite = get_object_or_404(SalonInvitation, pk=pk, salon=request.salon, status=SalonInvitation.Status.PENDING)
    invite.status = SalonInvitation.Status.CANCELLED
    invite.save(update_fields=["status", "updated_at"])
    messages.success(request, "دعوت لغو شد.")
    return redirect("salons_members:home")


@salon_required
@require_permission(P_MEMBERS_MANAGE)
@require_POST
def toggle_staff_manage(request, pk):
    if entitlements_for(request.salon).is_solo:
        raise PermissionDenied("تغییر اختیارات تیم در این پلن ممکن نیست.")
    membership = get_object_or_404(SalonMembership, pk=pk, salon=request.salon, is_active=True)
    if membership.role != SalonMembership.Role.RECEPTIONIST:
        messages.error(request, "فقط برای منشی قابل تنظیم است.")
        return redirect("salons_members:home")
    membership.can_manage_staff = not membership.can_manage_staff
    membership.save(update_fields=["can_manage_staff", "updated_at"])
    label = "فعال" if membership.can_manage_staff else "غیرفعال"
    messages.success(request, f"مدیریت متخصص‌ها برای این منشی {label} شد.")
    return redirect("salons_members:home")


@login_required
def accept_invite(request, token):
    from apps.salons.invitations import accept_invitation

    try:
        membership = accept_invitation(token, request.user)
        request.session["active_salon_id"] = str(membership.salon_id)
        request.session["explicit_salon_id"] = str(membership.salon_id)
        messages.success(request, f"به سالن {membership.salon.name} پیوستید.")
        return redirect("dashboard:home")
    except (SalonInvitation.DoesNotExist, ValueError) as exc:
        messages.error(request, str(exc) if str(exc) else "دعوت معتبر نیست.")
        return redirect("dashboard:home")
