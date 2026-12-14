"""Solo growth review; reuse existing follow-up records, never enqueue messages."""
from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef, Q, Count
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.retention.models import FollowUp, AutomationMessage
from apps.salons.entitlements import entitlements_for
from apps.salons.models import SalonMembership


def growth_review(*, salon, membership, limit=25):
    """Review existing open follow-ups; no implicit sync or messaging side effects."""
    if (not membership or membership.salon_id != salon.pk or not membership.is_active
            or membership.role != SalonMembership.Role.OWNER
            or not salon.is_active or not entitlements_for(salon).is_solo):
        raise PermissionDenied
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100")
    now = timezone.now()
    upcoming = Appointment.scoped(salon).filter(
        customer_id=OuterRef("customer_id"), start_at__gte=now,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
    )
    messages = AutomationMessage.scoped(salon).filter(
        followup_id=OuterRef("pk"), customer_id=OuterRef("customer_id"),
        kind="winback", status__in=["pending","claimed","accepted","delivered","unknown"],
    )
    queue = FollowUp.scoped(salon).filter(
        customer__salon=salon, customer__is_deleted=False,
        status=FollowUp.Status.OPEN,
    ).exclude(cycle_key="").annotate(
        has_booking=Exists(upcoming), has_message=Exists(messages),
    )
    eligible = queue.filter(has_booking=False, has_message=False,
        customer__marketing_consent=True).exclude(customer__phone="")
    counts = queue.aggregate(
        open_count=Count("pk"),
        booked_count=Count("pk",filter=Q(has_booking=True)),
        contacted_or_pending_count=Count("pk",filter=Q(has_message=True)),
    )
    rows = eligible.order_by("-days_since_visit","pk").values(
        "pk","customer_id","customer__full_name","days_since_visit","priority","reason",
    )[:limit]
    return {**counts,"eligible_count":eligible.count(),"candidates":list(rows),
            "basis":"existing_followup_cycles","as_of":timezone.localdate(now)}


def rebooking_review(*, salon, membership, limit=25):
    """One suggested service per customer, with configured cadence preferred.

    Read-only review, not a dispatch list or a reservation guarantee.
    """
    from collections import defaultdict
    from datetime import timedelta
    from statistics import median
    from apps.staff.models import StaffProfile
    from apps.appointments.services.scheduling import iter_day_slots

    if (not membership or membership.salon_id != salon.pk or not membership.is_active
            or membership.role != SalonMembership.Role.OWNER
            or not salon.is_active or not entitlements_for(salon).is_solo):
        raise PermissionDenied
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100")
    now = timezone.now()
    today = timezone.localdate(now)
    profile = StaffProfile.scoped(salon).filter(membership=membership, guest__isnull=True,
        is_active=True, is_bookable=True, is_deleted=False).first()
    if profile is None:
        return {"candidates": [], "eligible_count": 0, "profile_ready": False}
    services = {s.pk:s for s in profile.services.filter(salon=salon,is_active=True,is_deleted=False,duration_minutes__gt=0)}
    future = Appointment.scoped(salon).filter(customer_id=OuterRef("customer_id"),
        start_at__gte=now,status__in=[Appointment.Status.PENDING,Appointment.Status.CONFIRMED,Appointment.Status.CHECKED_IN])
    # Suppress recent or uncertain marketing contacts across existing automation kinds.
    recent = AutomationMessage.scoped(salon).filter(customer_id=OuterRef("customer_id"),
        kind__in=["winback","campaign","birthday"]).filter(
        Q(status__in=["pending","claimed","unknown"]) |
        Q(status__in=["accepted","delivered"], attempted_at__gte=now-timedelta(days=30)) |
        Q(status__in=["accepted","delivered"], attempted_at__isnull=True,created_at__gte=now-timedelta(days=30)))
    history = Appointment.scoped(salon).filter(
        customer__salon=salon,customer__is_deleted=False,customer__marketing_consent=True,
        staff__salon=salon,service_id__in=services,status=Appointment.Status.COMPLETED,
        start_at__gte=now-timedelta(days=365),start_at__lt=now,
    ).exclude(customer__phone="").annotate(has_booking=Exists(future),recent_contact=Exists(recent)).filter(
        has_booking=False,recent_contact=False).order_by().values_list(
        "customer_id","customer__full_name","service_id","start_at")
    visits=defaultdict(set)
    names={}
    for customer_id,name,service_id,start in history.iterator(chunk_size=1000):
        visits[customer_id,service_id].add(timezone.localdate(start))
        names[customer_id]=name
    best={}
    for (customer_id,service_id),dates in visits.items():
        days=sorted(dates)
        service=services[service_id]
        if service.revisit_days and 1 <= service.revisit_days <= 365:
            cadence=service.revisit_days
            basis="configured_service"
        elif len(days)>=3:
            cadence=max(7,min(365,round(median((b-a).days for a,b in zip(days,days[1:])))))
            basis="observed_service_cadence"
        else:
            continue
        due=days[-1]+timedelta(days=cadence)
        overdue=(today-due).days
        if overdue < -3 or overdue > 180:
            continue
        row={"customer_id":customer_id,"name":names[customer_id],"service_id":service_id,
             "service_name":service.name,"last_visit":days[-1],"due_day":due,
             "cadence_days":cadence,"basis":basis,"overdue_days":overdue}
        old=best.get(customer_id)
        if old is None or (overdue,-service_id)>(old["overdue_days"],-old["service_id"]):
            best[customer_id]=row
    candidates=sorted(best.values(),key=lambda r:(-r["overdue_days"],r["customer_id"]))[:limit]
    slots={}
    for row in candidates:
        duration=services[row["service_id"]].duration_minutes
        if duration not in slots:
            slots[duration]=None
            for offset in range(7):
                slot=next(iter_day_slots(profile,today+timedelta(days=offset),duration),None)
                if slot is not None:
                    slots[duration]=slot
                    break
        row["candidate_slot"]=slots[duration]
    return {"candidates":candidates,"eligible_count":len(best),"profile_ready":True,
            "basis":"service_revisit_review","as_of":today}

def daily_growth_review(*, salon, membership, limit=5):
    """Small daily action list for an independent provider.

    Reuse the existing retention queue and service cadence. Prefer rebooking
    over generic follow-up for the same customer. No mutations or SMS.
    Existing birthday, campaign, package and loyalty screens remain available.
    """
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("Limit must be between 1 and 10")
    rebooking = rebooking_review(salon=salon,membership=membership,limit=100)
    followups = growth_review(salon=salon,membership=membership,limit=100)
    actions=[]
    seen=set()
    for row in rebooking["candidates"]:
        if row["customer_id"] in seen:
            continue
        seen.add(row["customer_id"])
        actions.append({"kind":"rebooking","customer_id":row["customer_id"],
            "name":row["name"],"service_id":row["service_id"],"service_name":row["service_name"],
            "due_day":row["due_day"],"candidate_slot":row["candidate_slot"],
            "reason":"موعد مراجعه مجدد بر اساس سابقه خدمت"})
    for row in followups["candidates"]:
        if row["customer_id"] in seen:
            continue
        seen.add(row["customer_id"])
        actions.append({"kind":"followup","customer_id":row["customer_id"],
            "name":row["customer__full_name"],"followup_id":row["pk"],
            "days_since_visit":row["days_since_visit"],"reason":row["reason"]})
    return {"actions":actions[:limit],"reviewed_candidate_count":len(actions),
        "profile_ready":rebooking["profile_ready"],"basis":"daily_owner_review",
        "preview_only":True}
