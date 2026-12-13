"""Read-only projections of the existing loyalty ledger for Solo."""
from django.db.models import Count, Q, Sum
from apps.loyalty.models import LoyaltyAccount, LoyaltyPolicy, LoyaltyReward, LoyaltyTransaction, transaction_signed_points
from apps.loyalty.tiers import tier_for_points, next_tier_progress


def active_accounts(salon):
    return LoyaltyAccount.scoped(salon).filter(customer__salon=salon, customer__is_deleted=False)


def solo_club_summary(salon):
    policy = LoyaltyPolicy.scoped(salon).first()
    totals = active_accounts(salon).aggregate(members=Count("pk"),
        with_points=Count("pk", filter=Q(points_balance__gt=0)),
        points=Sum("points_balance", filter=Q(points_balance__gt=0)))
    return {**totals, "points": totals["points"] or 0,
        "enabled": bool(policy and policy.enabled), "policy": policy}


def customer_club_snapshot(salon, customer):
    if customer.salon_id != salon.pk or customer.is_deleted:
        return None
    account = active_accounts(salon).filter(customer=customer).first()
    if account is None:
        return {"account": None}
    next_tier, into, span = next_tier_progress(account.points_balance)
    rewards = LoyaltyReward.scoped(salon).filter(is_active=True, points_cost__lte=account.points_balance)
    transactions = LoyaltyTransaction.scoped(salon).filter(account=account).order_by("-created_at", "-pk")[:5]
    return {"account": account, "tier": tier_for_points(account.points_balance),
        "next_tier": next_tier, "remaining": max(0, next_tier.min_points-account.points_balance) if next_tier else 0,
        "progress": int(100*into/span) if span else 100,
        "affordable_count": rewards.count(),
        "transactions": [{"tx": row, "signed": transaction_signed_points(row)} for row in transactions]}
