from django.contrib import messages
from django import forms
from django.db.models import Q, Count
from django.db import transaction
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.urls import reverse
from urllib.parse import urlencode
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render

from apps.portfolio.images import optimize_portfolio_image
from apps.portfolio.forms import PortfolioItemForm
from apps.portfolio.models import PortfolioItem
from apps.salons.decorators import salon_required
from apps.salons.models import SalonMembership
from apps.salons.permissions import require_role


@salon_required
@require_role(SalonMembership.Role.MANAGER)
def portfolio_list(request):
    items = PortfolioItem.scoped(request.salon).filter(is_deleted=False).order_by("sort_order", "-created_at")
    missing = Q(image="") | Q(image__isnull=True)
    stats = items.aggregate(total=Count("pk"), missing=Count("pk", filter=missing),
        published=Count("pk", filter=Q(is_published=True) & ~missing),
        draft=Count("pk", filter=Q(is_published=False) | missing))
    q = request.GET.get("q", "").strip()[:100]
    status = request.GET.get("status", "")
    service = request.GET.get("service", "")
    mode = "list" if request.GET.get("view") == "list" else "grid"
    from apps.services.models import Service
    services = Service.scoped(request.salon).filter(is_deleted=False).order_by("name")
    if q:
        items = items.filter(Q(title__icontains=q)|Q(category__icontains=q)|Q(description__icontains=q))
    if status == "published":
        items = items.filter(is_published=True).exclude(missing)
    elif status == "draft":
        items = items.filter(Q(is_published=False) | missing)
    elif status == "missing":
        items = items.filter(missing)
    if service.isascii() and service.isdecimal() and len(service)<19:
        items = items.filter(service_id=int(service))
    pager = Paginator(items.select_related("service"), 6).get_page(request.GET.get("page"))
    params = urlencode({"q": q, "status": status, "service": service})
    return render(request, "portfolio/list.html", {"items": pager.object_list, "portfolio_page": pager,
        "stats": stats, "q": q, "status": status, "service_filter": service, "services": services, "mode": mode, "params": params})


@salon_required
@require_role(SalonMembership.Role.MANAGER)
def portfolio_create(request):
    if request.method == "POST":
        form = PortfolioItemForm(request.POST, request.FILES, salon=request.salon)
        if form.is_valid():
            try:
                primary = optimize_portfolio_image(request.FILES["image"]) if "image" in request.FILES else None
                additional = [optimize_portfolio_image(image) for image in form.cleaned_data.get("additional_images", [])]
            except ValueError as exc:
                form.add_error("image", forms.ValidationError(str(exc)))
            else:
                item = form.save(commit=False)
                item.salon = request.salon
                if primary is not None:
                    item.image = primary
                with transaction.atomic():
                    if item.is_folder_cover and item.service_id:
                        PortfolioItem.scoped(request.salon).filter(service_id=item.service_id, is_deleted=False, is_folder_cover=True).update(is_folder_cover=False)
                    item.save()
                    for offset, image in enumerate(additional, start=1):
                        PortfolioItem.objects.create(
                            salon=request.salon, title=item.title, description=item.description,
                            image=image, category=item.category, service=item.service,
                            sort_order=item.sort_order + offset, is_published=item.is_published,
                            is_folder_cover=False,
                        )
                messages.success(request, "نمونه‌کار ذخیره شد.")
                return redirect("portfolio:list")
    else:
        form = PortfolioItemForm(salon=request.salon)
    return render(request, "portfolio/form.html", {"form": form})


@salon_required
@require_role(SalonMembership.Role.MANAGER)
def portfolio_edit(request, pk):
    item = get_object_or_404(PortfolioItem.scoped(request.salon), pk=pk, is_deleted=False)
    if request.method == "POST":
        form = PortfolioItemForm(request.POST, request.FILES, instance=item, salon=request.salon)
        if form.is_valid():
            try:
                primary = optimize_portfolio_image(request.FILES["image"]) if "image" in request.FILES else None
                additional = [optimize_portfolio_image(image) for image in form.cleaned_data.get("additional_images", [])]
            except ValueError as exc:
                form.add_error("image", forms.ValidationError(str(exc)))
            else:
                with transaction.atomic():
                    updated = form.save(commit=False)
                    if primary is not None:
                        updated.image = primary
                    if updated.is_folder_cover and updated.service_id:
                        PortfolioItem.scoped(request.salon).filter(service_id=updated.service_id, is_deleted=False, is_folder_cover=True).exclude(pk=updated.pk).update(is_folder_cover=False)
                    updated.save()
                    for offset, image in enumerate(additional, start=1):
                        PortfolioItem.objects.create(
                            salon=request.salon, title=updated.title, description=updated.description,
                            image=image, category=updated.category, service=updated.service,
                            sort_order=updated.sort_order + offset, is_published=updated.is_published,
                            is_folder_cover=False,
                        )
                messages.success(request, "به‌روزرسانی شد.")
                return redirect("portfolio:list")
    else:
        form = PortfolioItemForm(instance=item, salon=request.salon)
    saved_images = PortfolioItem.scoped(request.salon).filter(
        is_deleted=False, service_id=item.service_id,
    ).exclude(Q(image="") | Q(image__isnull=True)).order_by("sort_order", "-created_at", "pk")
    if not item.service_id:
        saved_images = saved_images.filter(pk=item.pk)
    return render(request, "portfolio/form.html", {"form": form, "item": item, "saved_images": saved_images})

@salon_required
@require_role(SalonMembership.Role.MANAGER)
@require_POST
def portfolio_action(request, pk):
    item = get_object_or_404(PortfolioItem.scoped(request.salon), pk=pk, is_deleted=False)
    action = request.POST.get("action")
    if action == "delete":
        item.is_deleted = True
        item.deleted_at = timezone.now()
        item.is_published = False
        item.is_folder_cover = False
        item.save(update_fields=["is_deleted", "deleted_at", "is_published", "is_folder_cover", "updated_at"])
        messages.success(request, "نمونه‌کار حذف شد.")
    elif action in ("move_previous", "move_next"):
        with transaction.atomic():
            siblings = list(PortfolioItem.scoped(request.salon).filter(
                is_deleted=False, service_id=item.service_id,
            ).select_for_update().order_by("sort_order", "-created_at", "pk"))
            index = next((i for i, sibling in enumerate(siblings) if sibling.pk == item.pk), None)
            if index is not None:
                target = index + (-1 if action == "move_previous" else 1)
                if 0 <= target < len(siblings):
                    siblings[index], siblings[target] = siblings[target], siblings[index]
                    for position, sibling in enumerate(siblings):
                        sibling.sort_order = position
                    PortfolioItem.objects.bulk_update(siblings, ["sort_order"])
                    messages.success(request, "ترتیب نمونه‌کار تغییر کرد.")
    elif action == "unpublish":
        item.is_published = False
        item.is_folder_cover = False
        item.save(update_fields=["is_published", "is_folder_cover", "updated_at"])
        messages.success(request, "انتشار نمونه‌کار متوقف شد.")
    elif action == "publish":
        if not item.image or not item.image.storage.exists(item.image.name):
            messages.error(request, "برای انتشار ابتدا تصویر معتبر اضافه کنید.")
        else:
            item.is_published = True
            item.save(update_fields=["is_published", "updated_at"])
            messages.success(request, "نمونه‌کار منتشر شد.")
    elif action == "set_cover":
        if not item.service_id:
            messages.error(request, "برای انتخاب کاور، نمونه‌کار باید به یک خدمت متصل باشد.")
        elif not item.is_published or not item.image or not item.image.storage.exists(item.image.name):
            messages.error(request, "فقط نمونه‌کار منتشرشده با تصویر معتبر می‌تواند کاور باشد.")
        else:
            with transaction.atomic():
                PortfolioItem.scoped(request.salon).filter(
                    service_id=item.service_id, is_deleted=False, is_folder_cover=True,
                ).exclude(pk=item.pk).update(is_folder_cover=False)
                item.is_folder_cover = True
                item.save(update_fields=["is_folder_cover", "updated_at"])
            messages.success(request, "کاور پوشه خدمت انتخاب شد.")
    editor = request.POST.get("return_editor", "")
    if editor.isascii() and editor.isdecimal() and len(editor) < 19:
        if PortfolioItem.scoped(request.salon).filter(pk=int(editor), is_deleted=False, service_id=item.service_id).exists():
            return redirect("portfolio:edit", pk=int(editor))
    params = urlencode({k: request.GET[k] for k in ("q","status","service","view","page") if k in request.GET})
    return redirect(reverse("portfolio:list") + ("?" + params if params else ""))
