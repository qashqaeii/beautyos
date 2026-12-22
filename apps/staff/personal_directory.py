"""Owner-scoped personal customer and service management."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.staff.models import SpecialistCustomer, SpecialistService


def _owned(actor, model):
    if not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied
    return model.objects.filter(user=actor)


def customers(actor):
    return _owned(actor, SpecialistCustomer)


def services(actor):
    return _owned(actor, SpecialistService)


def _save(actor, model, pk, fields):
    rows = _owned(actor, model)
    obj = model(user=actor) if pk is None else rows.select_for_update().filter(pk=pk).first()
    if obj is None:
        raise PermissionDenied
    for key, value in fields.items():
        setattr(obj, key, value)
    obj.full_clean()
    obj.save()
    return obj


@transaction.atomic
def save_customer(*, actor, full_name, phone="", notes="", pk=None):
    if not full_name.strip():
        raise ValidationError("نام مشتری الزامی است.")
    return _save(actor, SpecialistCustomer, pk, dict(full_name=full_name.strip(), phone=phone.strip(), notes=notes))


@transaction.atomic
def save_service(*, actor, name, duration_minutes, price_toman, pk=None):
    if not name.strip() or not 1 <= duration_minutes <= 1440 or price_toman < 0:
        raise ValidationError("اطلاعات خدمت معتبر نیست.")
    return _save(actor, SpecialistService, pk, dict(name=name.strip(), duration_minutes=duration_minutes, price_toman=price_toman))


@transaction.atomic
def deactivate(*, actor, kind, pk):
    model = {"customer": SpecialistCustomer, "service": SpecialistService}.get(kind)
    if model is None:
        raise ValidationError("نوع رکورد معتبر نیست.")
    obj = _owned(actor, model).select_for_update().filter(pk=pk).first()
    if obj is None:
        raise PermissionDenied
    obj.is_active = False
    obj.save(update_fields=["is_active", "updated_at"])
