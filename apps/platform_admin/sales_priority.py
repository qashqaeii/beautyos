"""Transparent operational priority; no statistical purchase prediction."""
from django.db.models import Case, When, Value, IntegerField, Q
from django.utils import timezone

RULES = (
    ("phone", 15, "شماره تماس ثبت شده"),
    ("salon", 20, "سالن ثبت‌شده در پلتفرم"),
    ("engaged", 25, "معرفی محصول یا دوره آزمایشی"),
    ("due", 40, "پیگیری سررسید شده"),
)


def with_priority(queryset, now=None):
    now = now or timezone.now()
    conditions = (
        ~Q(phone=""), Q(salon__isnull=False),
        Q(stage__in=["demo", "trial"]), Q(next_followup__lte=now),
    )
    score = Value(0, output_field=IntegerField())
    for (_, points, _), condition in zip(RULES, conditions):
        score = score + Case(When(condition, then=Value(points)), default=Value(0), output_field=IntegerField())
    return queryset.annotate(priority_score=Case(
        When(stage__in=["won", "lost"], then=Value(0)),
        default=score, output_field=IntegerField(),
    ))


def priority_details(lead, now=None):
    now = now or timezone.now()
    if lead.stage in ("won", "lost"):
        return {"score": 0, "reasons": ["پرونده بسته شده است."]}
    matches = (bool(lead.phone), bool(lead.salon_id), lead.stage in ("demo", "trial"),
               bool(lead.next_followup and lead.next_followup <= now))
    selected = [(points, label) for (_, points, label), match in zip(RULES, matches) if match]
    return {"score": sum(points for points, _ in selected), "reasons": [f"{label} (+{points})" for points, label in selected]}
