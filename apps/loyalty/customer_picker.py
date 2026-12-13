"""Bounded customer choices for loyalty dialogs; ModelChoiceField validates IDs."""
from django import forms
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from apps.customers.models import Customer
from apps.customers.search import picker_match
from apps.core.utils.phone import display_iran_mobile
from apps.loyalty.solo_referrals import eligible_referrers
from apps.salons.decorators import salon_required
from apps.salons.permissions_policy import P_LOYALTY_MANAGE, require_permission


def valid_pk(raw):
    raw = str(raw or "")
    return int(raw) if raw.isascii() and raw.isdecimal() and len(raw)<=19 and 0<int(raw)<2**63 else None


class LoyaltyCustomerWidget(forms.TextInput):
    template_name = "loyalty/widgets/customer_picker.html"

    def __init__(self, *, queryset, url, locked=False):
        self.queryset = queryset
        self.url = url
        self.locked = locked
        super().__init__()

    def get_context(self, name, value, attrs):
        pk = valid_pk(value)
        selected = self.queryset.filter(pk=pk).first() if pk else None
        context = super().get_context(name, value, attrs)
        context["widget"].update(picker_url=self.url, selected=selected, locked=self.locked,
            selected_id=selected.pk if selected else "")
        return context


def configure_picker(form, name, url):
    field = form.fields[name]
    field.widget = LoyaltyCustomerWidget(queryset=field.queryset, url=url, locked=field.disabled)


@salon_required
@require_permission(P_LOYALTY_MANAGE)
@require_GET
def search(request):
    from apps.customers.solo_crm import is_solo_owner
    from django.core.exceptions import PermissionDenied
    if not is_solo_owner(request):
        raise PermissionDenied
    salon = request.salon
    kind = request.GET.get("kind","customer")
    if kind not in ("customer","referrer"):
        return JsonResponse({"results":[]},status=400)
    qs = eligible_referrers(salon) if kind == "referrer" else Customer.scoped(salon).filter(is_deleted=False)
    exclude = valid_pk(request.GET.get("exclude"))
    if exclude:
        qs=qs.exclude(pk=exclude)
    q=request.GET.get("q","").strip()[:100]
    match,_=picker_match(q)
    rows=list(qs.filter(match).order_by("full_name","pk")[:11])
    response=JsonResponse({"results":[{"id":str(c.pk),"name":c.full_name,"phone":display_iran_mobile(c.phone)} for c in rows[:10]],"has_more":len(rows)>10})
    response["Cache-Control"]="private, no-store"
    return response
