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


def cross_sell_review(*, salon, membership, limit=25):
    """Suggest complementary services using distinct-customer same-day pairs.

    Observed association is not evidence of compatibility or willingness to buy.
    Only owner-offered active services are included; no automatic sale or SMS.
    """
    from collections import Counter, defaultdict
    from datetime import timedelta
    from itertools import combinations
    from apps.staff.models import StaffProfile

    if (not membership or membership.salon_id != salon.pk or not membership.is_active
            or membership.role != SalonMembership.Role.OWNER
            or not salon.is_active or not entitlements_for(salon).is_solo):
        raise PermissionDenied
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100")
    now = timezone.now()
    today = timezone.localdate(now)
    profile = StaffProfile.scoped(salon).filter(membership=membership,guest__isnull=True,
        is_active=True,is_bookable=True,is_deleted=False).first()
    if not profile:
        return {"pairs":[],"candidates":[],"eligible_count":0,"profile_ready":False}
    services = {s.pk:s for s in profile.services.filter(salon=salon,is_active=True,
        is_deleted=False,duration_minutes__gt=0,price_toman__gt=0)}
    history = Appointment.scoped(salon).filter(
        customer__salon=salon,customer__is_deleted=False,staff__salon=salon,
        service_id__in=services,status=Appointment.Status.COMPLETED,
        start_at__gte=now-timedelta(days=180),start_at__lt=now,
    ).order_by().values_list("customer_id","service_id","start_at")
    baskets=defaultdict(set)
    owned=defaultdict(set)
    latest={}
    for customer_id,service_id,start in history.iterator(chunk_size=1000):
        day=timezone.localdate(start)
        baskets[customer_id,day].add(service_id)
        owned[customer_id].add(service_id)
        previous=latest.get(customer_id)
        if previous is None or (start,service_id)>previous:
            latest[customer_id]=(start,service_id)
    service_customers=defaultdict(set)
    pair_customers=defaultdict(set)
    for (customer_id,_),items in baskets.items():
        for service_id in items:
            service_customers[service_id].add(customer_id)
        for pair in combinations(sorted(items),2):
            pair_customers[pair].add(customer_id)
    pairs=[]
    by_source=defaultdict(list)
    for (a,b),customers in pair_customers.items():
        support=len(customers)
        if support<3:
            continue
        for source,target in ((a,b),(b,a)):
            base=len(service_customers[source])
            confidence=support/base
            if base<5 or confidence<0.25:
                continue
            row={"source_id":source,"source_name":services[source].name,
                 "target_id":target,"target_name":services[target].name,
                 "shared_customers":support,"source_customers":base,
                 "observed_share_percent":round(100*confidence,1),
                 "target_price_toman":services[target].price_toman}
            pairs.append(row)
            by_source[source].append(row)
    rank=lambda r:(-r["observed_share_percent"],-r["shared_customers"],r["source_id"],r["target_id"])
    pairs.sort(key=rank)
    for rows in by_source.values():
        rows.sort(key=rank)
    from apps.customers.models import Customer
    upcoming = Appointment.scoped(salon).filter(customer_id=OuterRef("pk"),start_at__gte=now,
        status__in=[Appointment.Status.PENDING,Appointment.Status.CONFIRMED,Appointment.Status.CHECKED_IN])
    recent = AutomationMessage.scoped(salon).filter(customer_id=OuterRef("pk"),
        kind__in=["winback","campaign","birthday"]).filter(
        Q(status__in=["pending","claimed","unknown"]) |
        Q(status__in=["accepted","delivered"],attempted_at__gte=now-timedelta(days=30)) |
        Q(status__in=["accepted","delivered"],attempted_at__isnull=True,created_at__gte=now-timedelta(days=30)))
    eligible = Customer.scoped(salon).filter(pk__in=latest,is_deleted=False,marketing_consent=True).exclude(phone="").annotate(
        has_booking=Exists(upcoming),recent_contact=Exists(recent)).filter(has_booking=False,recent_contact=False)
    candidates=[]
    for customer_id,name in eligible.order_by("pk").values_list("pk","full_name").iterator(chunk_size=1000):
        start,source=latest[customer_id]
        if timezone.localdate(start)<today-timedelta(days=30):
            continue
        pair=next((r for r in by_source[source] if r["target_id"] not in owned[customer_id]),None)
        if pair:
            candidates.append({**pair,"customer_id":customer_id,"name":name,"last_visit":timezone.localdate(start)})
    candidates.sort(key=lambda r:(*rank(r),r["customer_id"]))
    return {"pairs":pairs[:limit],"candidates":candidates[:limit],"eligible_count":len(candidates),
            "profile_ready":True,"basis":"same_day_distinct_customer_association","as_of":today}


def package_review(*, salon, membership, limit=25):
    """Read-only offers based on observed visit cadence and actual catalog prices.

    Packages currently represent generic sessions, not service-specific contracts.
    The comparison is a historical-price illustration, not a savings guarantee.
    """
    from collections import defaultdict
    from datetime import timedelta
    from statistics import median
    from django.db.models import F
    from apps.customers.models import Customer
    from apps.packages.models import CustomerPackage, ServicePackage
    from apps.staff.models import StaffProfile

    if (not membership or membership.salon_id != salon.pk or not membership.is_active
            or membership.role != SalonMembership.Role.OWNER
            or not salon.is_active or not entitlements_for(salon).is_solo):
        raise PermissionDenied
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100")
    now = timezone.now()
    today = timezone.localdate(now)
    profile = StaffProfile.scoped(salon).filter(membership=membership,guest__isnull=True,
        is_active=True,is_bookable=True,is_deleted=False).first()
    if not profile:
        return {"candidates":[],"eligible_count":0,"profile_ready":False}
    packages = list(ServicePackage.scoped(salon).filter(is_active=True,
        price_toman__gt=0,session_count__gte=2,validity_days__gt=0).order_by("pk"))
    if not packages:
        return {"candidates":[],"eligible_count":0,"profile_ready":True}
    service_ids = profile.services.filter(salon=salon,is_active=True,is_deleted=False).values("pk")
    active_package = CustomerPackage.scoped(salon).filter(customer_id=OuterRef("pk"),
        package__salon=salon,expires_at__gt=now,sessions_used__lt=F("sessions_total"))
    recent = AutomationMessage.scoped(salon).filter(customer_id=OuterRef("pk"),
        kind__in=["winback","campaign","birthday"]).filter(
        Q(status__in=["pending","claimed","unknown"]) |
        Q(status__in=["accepted","delivered"],attempted_at__gte=now-timedelta(days=30)) |
        Q(status__in=["accepted","delivered"],attempted_at__isnull=True,created_at__gte=now-timedelta(days=30)))
    eligible = Customer.scoped(salon).filter(is_deleted=False,marketing_consent=True).exclude(phone="").annotate(
        has_package=Exists(active_package),recent_contact=Exists(recent)).filter(has_package=False,recent_contact=False)
    visits = defaultdict(dict)
    names = {}
    history = Appointment.scoped(salon).filter(
        staff=profile,customer__salon=salon,customer_id__in=eligible.values("pk"),
        service_id__in=service_ids,status=Appointment.Status.COMPLETED,
        start_at__gte=now-timedelta(days=180),start_at__lt=now,price_toman__gt=0,
    ).exclude(package_use__reversed_at__isnull=True,package_use__isnull=False).order_by().values_list(
        "customer_id","customer__full_name","start_at","price_toman")
    for customer_id,name,start,price in history.iterator(chunk_size=1000):
        day=timezone.localdate(start)
        # One conservative observation per visit day, avoiding multi-service inflation.
        visits[customer_id][day]=min(price,visits[customer_id].get(day,price))
        names[customer_id]=name
    candidates=[]
    for customer_id,observations in visits.items():
        days=sorted(observations)
        if len(days)<3 or days[-1]<today-timedelta(days=60):
            continue
        cadence=max(1,round(median((b-a).days for a,b in zip(days,days[1:]))))
        typical_price=int(median(observations.values()))
        options=[]
        for package in packages:
            # Allow a complete cadence interval before the first predicted visit.
            expected_days=cadence*package.session_count
            comparison=typical_price*package.session_count
            if expected_days>package.validity_days or package.price_toman>=comparison:
                continue
            options.append({"package_id":package.pk,"package_name":package.name,
                "sessions":package.session_count,"validity_days":package.validity_days,
                "price_toman":package.price_toman,"historical_face_value_toman":comparison,
                "illustrative_difference_toman":comparison-package.price_toman,
                "estimated_use_days":expected_days})
        if options:
            best=min(options,key=lambda r:(r["price_toman"],r["sessions"],r["package_id"]))
            candidates.append({**best,"customer_id":customer_id,"name":names[customer_id],
                "visit_days":len(days),"last_visit":days[-1],"cadence_days":cadence,
                "median_booked_price_toman":typical_price})
    candidates.sort(key=lambda r:(-r["visit_days"],r["customer_id"]))
    return {"candidates":candidates[:limit],"eligible_count":len(candidates),
            "profile_ready":True,"basis":"historical_booked_price_and_visit_cadence",
            "as_of":today}


def _jalali_occurrence(original, first, last, *, anniversary=False):
    """Exact Jalali month/day; do not invent an Esfand 30 in a non-leap year."""
    import jdatetime
    source = jdatetime.date.fromgregorian(date=original)
    start = jdatetime.date.fromgregorian(date=first)
    end = jdatetime.date.fromgregorian(date=last)
    for year in range(start.year, end.year+1):
        if year < source.year or (anniversary and year == source.year):
            continue
        try:
            day = jdatetime.date(year,source.month,source.day).togregorian()
        except ValueError:
            continue
        if first <= day <= last:
            return day,year,year-source.year
    return None


def occasion_review(*, salon, membership, days=14, limit=25):
    """Preview upcoming birthdays and first-visit anniversaries.

    No award, voucher, campaign recipient or automation message is created.
    Birthdays follow the existing exact-day automation policy.
    """
    from datetime import timedelta
    from django.db.models import Min
    from apps.customers.models import Customer
    from apps.loyalty.models import LoyaltyAccount, LoyaltyPolicy, LoyaltyVoucher
    from apps.retention.models import AutomationPolicy
    from apps.salons.models import SalonSettings

    if (not membership or membership.salon_id != salon.pk or not membership.is_active
            or membership.role != SalonMembership.Role.OWNER
            or not salon.is_active or not entitlements_for(salon).is_solo):
        raise PermissionDenied
    if type(days) is not int or not 1 <= days <= 31:
        raise ValueError("Days must be between 1 and 31")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100")
    now=timezone.now()
    today=timezone.localdate(now)
    last=today+timedelta(days=days-1)
    recent=AutomationMessage.scoped(salon).filter(customer_id=OuterRef("pk"),
        kind__in=["winback","campaign","birthday"]).filter(
        Q(status__in=["pending","claimed","unknown"]) |
        Q(status__in=["accepted","delivered"],attempted_at__gte=now-timedelta(days=30)) |
        Q(status__in=["accepted","delivered"],attempted_at__isnull=True,created_at__gte=now-timedelta(days=30)))
    available_voucher=LoyaltyVoucher.scoped(salon).filter(customer_id=OuterRef("pk"),
        is_active=True,invoice__isnull=True,expires_on__gte=today)
    customers=Customer.scoped(salon).filter(is_deleted=False,marketing_consent=True).exclude(phone="").annotate(
        first_completed=Min("appointments__start_at",filter=Q(
            appointments__salon=salon,appointments__staff__salon=salon,appointments__service__salon=salon,
            appointments__status=Appointment.Status.COMPLETED,appointments__start_at__lt=now)),
        recent_contact=Exists(recent),has_voucher=Exists(available_voucher),
    ).filter(recent_contact=False)
    policy=LoyaltyPolicy.scoped(salon).filter(enabled=True).first()
    automation=AutomationPolicy.scoped(salon).first()
    marketing_enabled=SalonSettings.objects.filter(salon=salon,sms_marketing_enabled=True).exists()
    # The existing birthday sender uses this same customer/year identity.
    birthday_keys=set(AutomationMessage.scoped(salon).filter(kind="birthday").values_list("source_key",flat=True))
    accounts=dict(LoyaltyAccount.scoped(salon).filter(customer__salon=salon).values_list("customer_id","points_balance"))
    candidates=[]
    for c in customers.iterator(chunk_size=500):
        options=[]
        if c.birth_date and c.birth_date<=today:
            occurrence=_jalali_occurrence(c.birth_date,today,last)
            if occurrence and f"{c.pk}:{occurrence[1]}" not in birthday_keys:
                options.append(("birthday",occurrence))
        if c.first_completed:
            occurrence=_jalali_occurrence(timezone.localdate(c.first_completed),today,last,anniversary=True)
            if occurrence:
                options.append(("first_visit_anniversary",occurrence))
        if not options:
            continue
        kind,(day,year,years)=min(options,key=lambda item:(item[1][0],item[0]))
        birthday=kind=="birthday"
        text=(f"{c.full_name} عزیز، تولدت مبارک! با آرزوی روزهایی زیبا از طرف {salon.name}." if birthday else
              f"{c.full_name} عزیز، از همراهی شما با {salon.name} سپاسگزاریم. خوشحالیم که بخشی از مسیر زیبایی شما بوده‌ایم.")
        candidates.append({"customer_id":c.pk,"name":c.full_name,"kind":kind,"day":day,
            "days_until":(day-today).days,"anniversary_years":None if birthday else years,
            "message_preview":text if len(text)<=480 else "",
            "loyalty_points_balance":accounts.get(c.pk,0),
            "configured_birthday_points":policy.birthday_points if birthday and policy else 0,
            "has_existing_voucher":c.has_voucher,
            "suggest_review_voucher":bool(policy and not c.has_voucher),
            "existing_birthday_automation":bool(birthday and automation and automation.birthday_enabled and marketing_enabled)})
    candidates.sort(key=lambda r:(r["day"],r["customer_id"]))
    return {"candidates":candidates[:limit],"eligible_count":len(candidates),
            "first":today,"last":last,"marketing_enabled":marketing_enabled,
            "basis":"jalali_exact_day_occasions","preview_only":True}
