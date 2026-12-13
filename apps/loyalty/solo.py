"""Read-only Solo loyalty projections; existing award and redemption ledger is authoritative."""
from django.db.models import Count, Q
from apps.loyalty.models import LoyaltyAccount, LoyaltyPolicy, LoyaltyReward, RewardRedemption, LoyaltyTransaction, transaction_signed_points
from apps.loyalty.tiers import tier_for_points, next_tier_progress


def active_accounts(salon):
    return LoyaltyAccount.scoped(salon).filter(customer__salon=salon, customer__is_deleted=False)


def solo_club_summary(salon):
    policy = LoyaltyPolicy.scoped(salon).first()
    accounts = active_accounts(salon).aggregate(
        members=Count("pk"), with_points=Count("pk", filter=Q(points_balance__gt=0)))
    from apps.loyalty.solo_referrals import referral_summary
    return {
        "referrals": referral_summary(salon),
        **accounts, "enabled": bool(policy and policy.enabled),
        "visit_points": policy.visit_points if policy else 0,
        "reward_count": LoyaltyReward.scoped(salon).filter(is_active=True).count(),
        "pending_rewards": RewardRedemption.scoped(salon).filter(status="pending",
            account__salon=salon, account__customer__salon=salon,
            account__customer__is_deleted=False, reward__salon=salon).count(),
    }


def solo_customer_loyalty(salon, customer):
    if customer.salon_id != salon.pk or customer.is_deleted:
        return None
    account = active_accounts(salon).filter(customer=customer).first()
    policy = LoyaltyPolicy.scoped(salon).first()
    points = account.points_balance if account else 0
    tier = tier_for_points(points)
    nxt, _, _ = next_tier_progress(points)
    rewards = LoyaltyReward.scoped(salon).filter(is_active=True, points_cost__lte=points).order_by("points_cost","pk")
    from apps.loyalty.benefits import available_vouchers
    from django.db.models import Sum
    vouchers = available_vouchers(salon, customer)
    from apps.loyalty.solo_referrals import referral_summary
    return {
        "referrals": referral_summary(salon, customer),
        "voucher_count": vouchers.count(),
        "voucher_total": vouchers.aggregate(total=Sum("amount_toman"))["total"] or 0,
        "account": account, "points": points, "tier": tier,
        "enabled": bool(policy and policy.enabled),
        "next_tier": nxt, "remaining": max(0, nxt.min_points-points) if nxt else 0,
        "affordable_count": rewards.count(),
        "recent": [{"tx": tx, "signed": transaction_signed_points(tx)} for tx in
            LoyaltyTransaction.scoped(salon).filter(account=account).order_by("-created_at","-pk")[:3]] if account else [],
    }


def customer_club_snapshot(salon, customer):
    """Compatibility contract for existing integrations; reuse one projection."""
    data = solo_customer_loyalty(salon, customer)
    if data is None:
        return None
    if data["account"] is None:
        return {"account": None}
    return {**data, "transactions": data["recent"]}
