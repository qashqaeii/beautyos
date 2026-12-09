"""Populate an existing owner's salon with isolated, synthetic QA records.

No external calls, no real telephone numbers, no production execution.
"""
import os
import random
import uuid
from collections import Counter
from datetime import datetime, time, timedelta, date

from django.conf import settings
from django.db import connection
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.core.utils.phone import normalize_iran_mobile
from apps.core.utils.dates import jalali_three_previous_months_bounds, jalali_month_bounds
from apps.core.demo_seed.salon_dataset import SPECIALISTS, SERVICE_ROWS, PRODUCTS
from apps.accounts.models import User
from apps.salons.models import Salon, SalonMembership, SalonSettings
from apps.staff.models import StaffProfile, StaffWorkHours, SpecialistTask, StaffTimeOff, SpecialistRequest
from apps.services.models import Service, ServiceCategory
from apps.customers.models import Customer, CustomerNote, CustomerTag, CustomerActivity
from apps.customers.services import refresh_customer_stats
from apps.appointments.models import Appointment
from apps.commissions.models import CommissionRule, CommissionEntry, CommissionSettlement
from apps.commissions.services import recognize_commission_for_appointment, create_settlement
from apps.finance.checkout import issue_invoice
from apps.finance.ledger import post_movement, refund_payment
from apps.finance.stock_finance import consume_material, sell_product, return_product
from apps.finance.cash_close import cash_totals, close_cash_day
from apps.finance.services import record_salon_debt_payment, create_appointment_deposit
from apps.finance.models import Payment, Invoice, InvoiceLine, StaffAgreement, StaffPeriod, StaffPeriodPayment, SalonDebt, SalonDebtPayment, FinancialAccount, AccountMovement, AccountDefault, Refund, MaterialCost, ProductSale, CashClose
from apps.expenses.models import Expense
from apps.inventory.models import InventoryCategory, InventoryItem, StockMovement
from apps.loyalty.models import LoyaltyPolicy, LoyaltyReward, Referral, LoyaltyVoucher
from apps.loyalty.benefits import award_referral
from apps.loyalty.automation import award_visit
from apps.packages.models import ServicePackage, CustomerPackage, PackageSessionUse
from apps.packages.services import consume_package_session
from apps.loyalty.memberships import buy_membership
from apps.retention.models import Campaign, FollowUp, AutomationPolicy
from apps.waitlist.models import WaitlistEntry

MARK = "qa-owner-salon-v1"
FIRST = "آوا سارا نیلوفر نازنین مریم مهسا هستی یاسمن نرگس نگار پریسا لیلا الهام شادی آتنا درسا سحر شیما ندا رها".split()
LAST = "احمدی کریمی رضایی موسوی حیدری جعفری توکلی مرادی عباسی شریفی نادری صادقی فلاح اکبری قاسمی امینی رستمی کاظمی نوری حسینی".split()
EXTRA = [
    (0, "رنگساژ", 60, 900000), (0, "آمبره مو", 150, 3500000),
    (1, "کوتاهی لیر", 45, 700000), (1, "استایل فر", 60, 750000),
    (2, "ترمیم ژل", 75, 800000), (2, "ریموو ناخن", 45, 350000),
    (3, "میکاپ نامزدی", 90, 2500000), (3, "میکاپ سبک", 60, 900000),
    (4, "شینیون باز", 60, 900000), (4, "بافت مجلسی", 60, 700000),
    (5, "لیفت مژه", 60, 650000), (5, "ترمیم والیوم", 75, 900000),
    (6, "ماسک آبرسان", 45, 650000), (6, "فیشیال روشن کننده", 75, 1200000),
    (7, "پروتئین تراپی", 120, 2200000), (7, "آبرسانی مو", 60, 800000),
    (8, "طراحی ابرو", 30, 350000), (8, "لیفت ابرو", 60, 650000),
    (9, "ترمیم ابرو", 90, 1200000), (9, "هاشور ابرو", 120, 2400000),
]

def synthetic_phone(salon, index):
    # Intentionally NOT a valid national/E.164 telephone number.
    # Unique per salon, cannot be dialled as an Iranian mobile.
    return "QA" + salon.pk.hex[:10] + f"{index:04d}"

def stamp(row, when):
    type(row).objects.filter(pk=row.pk).update(created_at=when, updated_at=when)
    return row

class Command(BaseCommand):
    help = "Seed an existing owner's local QA salon; refuses production and repeat runs."

    def add_arguments(self, parser):
        parser.add_argument("--phone", required=True)
        parser.add_argument("--customers", type=int, default=None)
        parser.add_argument("--profile", choices=["compact", "full"], default="compact")
        parser.add_argument("--appointments", type=int, default=None)
        parser.add_argument("--months", type=int, choices=[3], default=3)
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--validate-only", action="store_true", help="Run the complete seed inside a rolled-back transaction on a disposable local database")

    def handle(self, *args, **opts):
        module = os.environ.get("DJANGO_SETTINGS_MODULE", "")
        if (getattr(settings, "ALLOW_DEMO_SEED", False) is not True
                or not module.endswith(".local")
                or connection.vendor != "sqlite"
                or getattr(settings, "BEAUTYOS_AUTOMATION_SEND_ENABLED", False)
                or settings.BEAUTYOS_SMS_PROVIDER != "apps.accounts.sms.DevSMSProvider"):
            raise CommandError("Only local SQLite QA settings with outbound SMS disabled are supported.")
        compact = opts["profile"] == "compact"
        if opts["customers"] is None: opts["customers"] = 12 if compact else 200
        if opts["appointments"] is None: opts["appointments"] = 9 if compact else 1200
        if compact and (opts["customers"], opts["appointments"]) != (12,9):
            raise CommandError("Compact profile uses fixed counts to enforce the 500-row limit.")
        if not compact and (not 200 <= opts["customers"] <= 400 or not 1000 <= opts["appointments"] <= 1500):
            raise CommandError("Supported: 200–400 customers and 1000–1500 historical appointments.")
        try:
            phone = normalize_iran_mobile(opts["phone"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        with transaction.atomic():
            memberships = list(SalonMembership.objects.filter(user__phone=phone, role="owner", is_active=True, salon__is_active=True).select_related("user"))
            if len(memberships) != 1:
                raise CommandError("Exactly one active owned salon is required.")
            owner = memberships[0].user
            salon = Salon.objects.select_for_update().get(pk=memberships[0].salon_id)
            if salon.business_type != Salon.BusinessType.BEAUTY_WOMEN:
                raise CommandError("Target must be a women's beauty salon.")
            if opts['dry_run'] and opts['validate_only']:
                raise CommandError('Choose either --dry-run or --validate-only.')
            if CustomerTag.objects.filter(salon=salon, name=MARK).exists():
                raise CommandError("QA batch already exists; no changes made.")
            if any(model.objects.filter(salon=salon).exists() for model in (Customer, Appointment, Payment, Invoice, Expense, InventoryItem, StaffAgreement, FinancialAccount, AccountMovement, SalonDebt, CommissionEntry, CommissionSettlement, CashClose, Campaign, FollowUp, ServicePackage)):
                raise CommandError("Target contains operational records; use an empty QA salon.")
            if SalonMembership.objects.filter(salon=salon).exclude(pk=memberships[0].pk).exists():
                raise CommandError("Target already contains team members.")
            # Never seed on top of existing transactional data in unlisted modules.
            from apps.core.demo_seed.owner_batch import assert_empty_operational
            assert_empty_operational(salon)
            if opts["dry_run"]:
                self.stdout.write(f"QA salon {salon.pk}: {opts['customers']} customers, {opts['appointments']} historical + {4 if compact else 80} future appointments; no writes.")
                return
            from apps.core.demo_seed.owner_batch import capture_before, record_batch
            before = capture_before(salon)
            counts = self.seed(salon, owner, opts)
            batch = record_batch(salon, owner, before)
            total = sum(len(spec["ids"]) for spec in batch.metadata["created"].values()) + len(batch.metadata["users"]) + 1
            if compact and total > 500:
                raise CommandError(f"Compact batch would create {total} records; limit is 500. All changes rolled back.")
            self.stdout.write(f"Total new tracked records (including audit manifest and users): {total}")
            if opts['validate_only']:
                transaction.set_rollback(True)
                self.stdout.write(self.style.WARNING('Validation transaction rolled back; no records retained.'))
            self.stdout.write(self.style.SUCCESS(str(dict(counts))))

    def seed(self, salon, owner, opts):
        compact = opts["profile"] == "compact"
        def size(small, large): return small if compact else large
        def progress(message):
            self.stdout.write(message)
            self.stdout.flush() if hasattr(self.stdout, "flush") else None
        progress("QA: preparing team and catalog")
        rng = random.Random(opts["seed"])
        today = timezone.localdate()
        now = timezone.now()
        first, last = jalali_three_previous_months_bounds(today)
        def at(day, hour=9):
            return timezone.make_aware(datetime.combine(day, time(hour)))
        def key(label):
            return uuid.uuid5(salon.pk, MARK + ":" + str(label))
        counts = Counter()
        def add(model, when=None, **fields):
            row = model.objects.create(salon=salon, **fields)
            counts[model.__name__] += 1
            return stamp(row, when) if when else row

        # Keep synthetic contacts private and prevent scheduled sends.
        cfg, _ = SalonSettings.objects.get_or_create(salon=salon)
        cfg.sms_transactional_enabled = cfg.sms_marketing_enabled = False
        cfg.save(update_fields=["sms_transactional_enabled", "sms_marketing_enabled", "updated_at"])
        salon.is_accepting_bookings = False
        salon.save(update_fields=["is_accepting_bookings", "updated_at"])
        AutomationPolicy.objects.update_or_create(salon=salon, defaults={
            k: False for k in ("reminder_enabled", "birthday_enabled", "winback_enabled", "confirmation_enabled", "cancellation_enabled")})
        tag = add(CustomerTag, name=MARK)
        vip = add(CustomerTag, name="ویژه آزمایشی", color="#C9A227")
        inactive = add(CustomerTag, name='نیازمند بازگشت آزمایشی', color='#C47878')
        debtor = add(CustomerTag, name='دارای مانده آزمایشی', color='#D49D50')
        LoyaltyPolicy.objects.update_or_create(salon=salon, defaults={"enabled": True, "spend_per_point_toman": 100000, "visit_points": 5, "referral_points": 30})
        staff = []
        personas = [(s["full_name"], s["title"], "specialist") for s in SPECIALISTS]
        personas[9] = ("گلناز توکلی", "متخصص دوم ناخن", "specialist")
        personas += [("شادی زمانی", "منشی صبح", "receptionist"), ("رها ناصری", "منشی عصر", "receptionist"), ("مریم عزیزی", "خدمات و پذیرایی", "specialist")]
        # Compact preserves all 13 staff but limits shift and finance history.
        for i, (name, title, role) in enumerate(personas):
            phone = synthetic_phone(salon, 8000+i)
            if User.objects.filter(phone=phone).exists():
                raise CommandError("Synthetic identity collision.")
            user = User(phone=phone, full_name=name, is_active=False)
            user.set_unusable_password()
            user.save()
            member = add(SalonMembership, user=user, role=role, title=title)
            profile = add(StaffProfile, membership=member, display_name=name, title=title, bio=MARK, is_bookable=i<10, calendar_color=SPECIALISTS[i]['color'] if i<10 else '#8899AA')
            staff.append(profile)
            for weekday in range(size(0,7)):
                add(StaffWorkHours, staff=profile, weekday=weekday, start_time=time(9), end_time=time(20), is_closed=weekday==6)
            add(StaffAgreement, staff=profile, effective_month=first, mode="hybrid" if i<10 else "salary", monthly_toman=8000000+i*500000)
            if i<10:
                add(CommissionRule, staff=profile, percent=30+i%4*5, name=MARK)
        catalog = [[] for _ in range(10)]
        specialties = [s["specialty"] for s in SPECIALISTS]
        categories = [add(ServiceCategory, name=f"{name} (آزمایشی)", sort_order=i) for i,name in enumerate(specialties)]
        categories += [add(ServiceCategory, name=name) for name in ("مانیکور و پدیکور آزمایشی","خدمات عروس آزمایشی")]
        rows = [(specialties.index(s), n, d, p) for s,n,d,p in SERVICE_ROWS]+EXTRA
        if compact:
            rows = [next(row for row in rows if row[0]==i) for i in range(10)]
        for j,(i,name,duration,price) in enumerate(rows):
            category = categories[10] if i==2 and j%2==0 else categories[11] if i==3 and j%2==0 else categories[i]
            service = add(Service, category=category, name=name, duration_minutes=duration, price_toman=price, description=MARK, is_public=False)
            assigned = 8 if i == 9 else i
            staff[assigned].services.add(service)
            catalog[assigned].append(service)
            if i == 2:
                staff[9].services.add(service)
                catalog[9].append(service)
        customers = []
        for i in range(opts["customers"]):
            name = FIRST[i%20]+" "+LAST[i//20]
            customer = add(Customer, at(first), full_name=name, phone=synthetic_phone(salon,i), birth_date=date(1978+i%25,1+i%12,1+i%27), is_vip=i%9==0, marketing_consent=False)
            customer.tags.add(tag)
            if customer.is_vip: customer.tags.add(vip)
            customers.append(customer)
            add(CustomerActivity, at(first), customer=customer, actor=owner, activity_type='created', title='ثبت پرونده مشتری', metadata={'batch':MARK})
        for i in range(size(4,300)):
            c=customers[i%len(customers)]
            add(CustomerNote, at(first+timedelta(days=i%60)), customer=c, author=owner, body=["ترجیح نوبت عصر","پیگیری رضایت پس از خدمت","علاقه به خدمات مراقبتی","هماهنگی مراجعه بعدی"][i%4])
        for c in customers:
            Customer.objects.filter(pk=c.pk).update(notes_count=c.notes.count())
        items=[]
        ic=add(InventoryCategory,name="مواد مصرفی آزمایشی")
        for i in range(size(4,80)):
            name,unit,_,minimum,purchase,sale=PRODUCTS[i%len(PRODUCTS)]
            qty=3 if i%10==0 else 30
            item=add(InventoryItem,at(first),category=ic,name=f"{name} مدل {i//len(PRODUCTS)+1}",unit=unit,quantity=qty,minimum_quantity=minimum,purchase_price_toman=purchase,sale_price_toman=sale)
            add(StockMovement,at(first),item=item,kind="in",quantity=qty,note=MARK)
            items.append(item)
        cash_account = add(FinancialAccount, at(first), name='صندوق آزمایشی', kind='cash', opening_toman=5000000, opening_day=first)
        bank_account = add(FinancialAccount, at(first), name='بانک آزمایشی', kind='bank', opening_toman=150000000, opening_day=first)
        for method in Payment.Method.values:
            add(AccountDefault, method=method, account=cash_account if method=='cash' else bank_account)
        # A chronological, non-overlapping schedule. Each specialist has a cursor
        # per day and customers cannot occupy two appointments at the same time.
        past=[first+timedelta(days=i) for i in range((last-first).days+1) if (first+timedelta(days=i)).weekday()!=4]
        future=[today+timedelta(days=i) for i in range(1,31) if (today+timedelta(days=i)).weekday()!=4]
        progress("QA: generating appointments")
        slots={}
        busy={}
        completed=[]
        for historical, days, target in ((True,past,opts["appointments"]),(False,future,size(4,80))):
            made=0
            attempts=0
            while made<target and attempts<target*100:
                attempts+=1
                day=rng.choices(days,weights=list(range(len(days),len(days)*2)))[0]
                idx=rng.randrange(10)
                service=rng.choice(catalog[idx])
                start=slots.get((day,idx),at(day))
                end=start+timedelta(minutes=service.duration_minutes)
                if end>at(day,20): continue
                customer=rng.choice(customers[:-size(2,15)] if historical else customers)
                if any(start<b and end>a for a,b in busy.get(customer.pk,[])): continue
                slots[day,idx]=end+timedelta(minutes=10)
                busy.setdefault(customer.pk,[]).append((start,end))
                status=("cancelled" if made%17==0 else "no_show" if made%19==0 else "completed") if historical else ("pending" if made%4==0 else "confirmed")
                a=add(Appointment,min(start,now),customer=customer,staff=staff[idx],service=service,start_at=start,end_at=end,status=status,source="public" if made%5==0 else "internal",price_toman=service.price_toman,notes=MARK,completed_at=end if status=="completed" else None,cancelled_at=start if status=="cancelled" else None)
                if status=="completed": completed.append(a)
                made+=1
            if made!=target: raise CommandError("Could not fit requested appointments without overlaps.")
        # Today is intentionally separate from the three closed Jalali months.
        if today.weekday()!=4:
            for i in range(size(2,10)):
                service=min(catalog[i],key=lambda svc:svc.duration_minutes)
                start=at(today,9+i%8)
                end=start+timedelta(minutes=service.duration_minutes)
                status='completed' if end<=now else ('checked_in' if start<=now else ('pending' if i%3==0 else 'confirmed'))
                a=add(Appointment,min(start,now),customer=customers[i],staff=staff[i],service=service,start_at=start,end_at=end,status=status,price_toman=service.price_toman,notes=MARK,completed_at=end if status=='completed' else None,service_started_at=start if status in ('completed','checked_in') else None)
                if status=='completed': completed.append(a)
        packages = [add(ServicePackage,name=f'بسته مراقبتی {i+1}',price_toman=1500000+i*250000,session_count=3+i%4,validity_days=120,description=MARK) for i in range(size(2,10))]
        # Reserve completed visits before checkout: package sessions must never
        # receive a second invoice or appointment deposit.
        from collections import defaultdict
        visits = defaultdict(list)
        for a in sorted(completed,key=lambda a:a.start_at):
            visits[a.customer_id].append(a)
        # Historical referrals are imported before awarding their qualifying visit.
        ordered_visits = sorted((group[0] for group in visits.values()), key=lambda a:a.start_at)
        for i, first_visit in enumerate(ordered_visits[size(2,20):size(3,60)]):
            referrer = ordered_visits[i%size(2,20)]
            if referrer.end_at >= first_visit.start_at: continue
            add(Referral, first_visit.start_at-timedelta(minutes=1), referrer=referrer.customer, referred=first_visit.customer, points_snapshot=30)
            referral = award_referral(first_visit)
            if referral: stamp(referral,first_visit.end_at)
        for i, customer in enumerate(customers[-size(1,15):]):
            add(Referral, now, referrer=next(a.customer for a in ordered_visits if a.customer_id != customer.pk), referred=customer, points_snapshot=30)
        for i, customer in enumerate(customers[:size(2,40)]):
            add(LoyaltyVoucher, now, customer=customer,title='اعتبار هدیه آزمایشی',amount_toman=100000+i%4*50000,expires_on=today+timedelta(days=15+i%15))
        progress("QA: generating memberships and financial history")
        covered = {}
        for i, customer in enumerate([c for c in customers if visits[c.pk]][:size(2,60)]):
            plan = packages[i%len(packages)]
            appointments = visits[customer.pk][:1+i%plan.session_count]
            cycle = buy_membership(salon=salon,customer_id=customer.pk,package_id=plan.pk,request_key=key(f'package-{i}'),actor=owner)
            purchase = cycle.purchase
            purchased = max(at(first,0), appointments[0].start_at - timedelta(minutes=15))
            purchase.purchased_at = purchased
            purchase.expires_at = purchased + timedelta(days=plan.validity_days)
            # The domain service evaluates validity at the current clock.
            # Extend only when necessary for historical QA imports.
            if purchase.expires_at <= now:
                purchase.expires_at = now + timedelta(days=1)
            # All uses must fall inside the purchase validity period; the
            # service also checks that the package is valid at execution time.
            purchase.save(update_fields=['purchased_at','expires_at','updated_at'])
            stamp(purchase,purchased)
            stamp(cycle,purchased)
            for a in appointments:
                if a.end_at > purchase.expires_at: continue
                use = consume_package_session(purchase,a,actor=owner)
                stamp(use,a.end_at)
                covered[a.pk] = purchase.pk
        for i,a in enumerate(sorted(completed,key=lambda a:a.start_at)):
            entry=recognize_commission_for_appointment(a)
            if entry: stamp(entry,a.end_at)
            award_visit(a)
            if a.pk in covered:
                add(CustomerActivity,a.end_at,customer=a.customer,actor=owner,activity_type='appointment',title='مصرف جلسه پکیج',entity_type='appointment',entity_id=str(a.pk),metadata={'batch':MARK,'package_id':covered[a.pk]})
                continue
            discount=a.price_toman//10 if i%11==0 else 0
            deposit=0
            if i%5==0:
                deposit=a.price_toman//5
                receipt=create_appointment_deposit(salon=salon,customer=a.customer,appointment=a,amount_toman=deposit,method='card')
                stamp(receipt,a.start_at)
            balance=a.price_toman-discount-deposit
            received=balance//2 if i%13==0 else balance
            cash=received//3 if i%3==0 else 0
            transfer=received//4 if i%5==0 else 0
            invoice=issue_invoice(salon=salon,customer_id=a.customer_id,appointment_ids=[a.pk],request_key=key(f"invoice-{i}"),discount=discount,amounts={"cash":cash,"card":received-cash-transfer,"transfer":transfer},actor=owner)
            stamp(invoice,a.end_at)
            add(CustomerActivity,a.end_at,customer=a.customer,actor=owner,activity_type='appointment',title='مراجعه تکمیل شد',entity_type='appointment',entity_id=str(a.pk),metadata={'batch':MARK})
            add(CustomerActivity,a.end_at,customer=a.customer,actor=owner,activity_type='payment',title='ثبت فاکتور خدمت',entity_type='invoice',entity_id=str(invoice.pk),metadata={'batch':MARK,'received_toman':received+deposit})
            InvoiceLine.objects.filter(invoice=invoice).update(created_at=a.end_at,updated_at=a.end_at)
            Payment.objects.filter(invoice=invoice).update(created_at=a.end_at,updated_at=a.end_at)
            if i%2==0:
                item=items[(i//2)%len(items)]
                item.refresh_from_db()
                if item.quantity>=1:
                    material=consume_material(salon=salon,appointment_id=a.pk,item_id=item.pk,quantity=1,request_key=key(f"material-{i}"),actor=owner)
                    stamp(material,a.end_at)
                    stamp(material.movement,a.end_at)
            if i%47==0:
                receipt=Payment.objects.filter(invoice=invoice,paid_amount_toman__gt=0).first()
                if receipt and receipt.paid_amount_toman>=10:
                    refund=refund_payment(salon=salon,payment_id=receipt.pk,amount=receipt.paid_amount_toman//10,reason="اصلاح مبلغ آزمایشی",request_key=key(f"refund-{i}"),actor=owner)
                    stamp(refund,a.end_at)
        for i,a in enumerate(Appointment.objects.filter(salon=salon,status='confirmed',start_at__gt=now).order_by('start_at')[:size(1,25)]):
            receipt=create_appointment_deposit(salon=salon,customer=a.customer,appointment=a,amount_toman=a.price_toman//5,method='card')
            stamp(receipt,now)
        sellable=[item for item in items if item.sale_price_toman>0]
        for i in range(size(1,60)):
            item=sellable[i%len(sellable)]
            item.refresh_from_db()
            if item.quantity<1: continue
            when=at(past[i%len(past)],15)
            sale=sell_product(salon=salon,customer_id=customers[i%len(customers)].pk,item_id=item.pk,quantity=1,unit_price=item.sale_price_toman,method="card",request_key=key(f"sale-{i}"),actor=owner)
            for row in (sale,sale.payment,sale.movement): stamp(row,when)
            if i%15==0:
                ret=return_product(salon=salon,sale_id=sale.pk,reason="برگشت کالای آزمایشی",request_key=key(f"return-{i}"),actor=owner)
                for row in (ret,ret.refund,ret.movement): stamp(row,when)

        for i in range(size(3,150)):
            day=rng.choice(past)
            category,amount,title=rng.choice([("utilities",650000,"قبوض"),("supplies",1200000,"مصرفی"),("marketing",1800000,"تبلیغات"),("other",350000,"نظافت"),("equipment",2400000,"تعمیر تجهیزات")])
            add(Expense,at(day),category=category,amount_toman=amount+rng.randrange(10)*50000,expense_date=day,description=title+" آزمایشی")
        months=sorted({jalali_month_bounds(d)[0] for d in past})
        for month in months:
            _,month_end=jalali_month_bounds(month)
            add(Expense,at(month),category="rent",amount_toman=25000000,expense_date=month,description="اجاره آزمایشی")
            for profile in (staff[-1:] if compact else staff):
                agreement=StaffAgreement.objects.get(salon=salon,staff=profile)
                period=add(StaffPeriod,at(month),staff=profile,agreement=agreement,month=month,kind="salary",amount_toman=agreement.monthly_toman)
                paid = period.amount_toman if month != months[-1] else period.amount_toman * 3 // 4
                advance = paid // 4
                add(StaffPeriodPayment,at(month),period=period,kind="advance",amount_toman=advance,request_key=key(f"advance-{profile.pk}-{month}"),note=MARK)
                add(StaffPeriodPayment,at(month_end),period=period,kind="settlement",amount_toman=paid-advance,request_key=key(f"salary-{profile.pk}-{month}"),note=MARK)
        for i in range(size(2,12)):
            debt=add(SalonDebt,at(first),creditor_name=f"تامین کننده آزمایشی {i+1}",principal_toman=2000000+i*500000,paid_toman=0,due_date=today+timedelta(days=i))
            if i%2==0:
                row=record_salon_debt_payment(salon=salon,debt_id=debt.pk,amount_toman=debt.principal_toman//2,note=MARK)
                stamp(row,at(past[i]))
        for profile in staff[:10]:
            for month in months:
                _,end_day=jalali_month_bounds(month)
                entries=list(CommissionEntry.objects.filter(salon=salon,staff=profile,status="recognized",appointment__completed_at__date__lte=end_day).order_by("created_at","pk"))
                due=sum(e.commission_amount_toman-e.settled_amount_toman for e in entries)
                if due>0:
                    settlement=create_settlement(salon,profile,due if month!=months[-1] else due//2,note=MARK)
                    settlement.settled_at=at(end_day,20)
                    settlement.save(update_fields=["settled_at"])
                    stamp(settlement,settlement.settled_at)
        for kind,model in (("payment",Payment),("refund",Refund),("expense",Expense),("commission",CommissionSettlement),("staff_period",StaffPeriodPayment),("debt",SalonDebtPayment),("package",CustomerPackage)):
            for row in model.objects.filter(salon=salon).iterator():
                if kind=="payment" and row.paid_amount_toman<=0: continue
                method=row.method if kind=="payment" else row.payment.method if kind=="refund" else "card"
                account=cash_account if method=="cash" else bank_account
                move=post_movement(salon=salon,kind=kind,source_id=row.pk,to_id=account.pk if kind in ("payment","package") else None,from_id=None if kind in ("payment","package") else account.pk,request_key=key(f"movement-{kind}-{row.pk}"),note=MARK,actor=owner)
                stamp(move,at(move.day,20))
        opening=cash_account.opening_toman
        for day in past:
            totals=cash_totals(salon,day)
            if not any(totals.values()): continue
            # cash_totals already subtracts refunds; never subtract them twice.
            out=sum(AccountMovement.objects.filter(salon=salon,day=day,from_account=cash_account).exclude(source_kind='refund').values_list("amount_toman",flat=True))
            expected=opening+totals["cash"]-out
            if expected>=0:
                row=close_cash_day(salon=salon,day=day,opening=opening,other_in=0,cash_out=out,counted=expected,note=MARK,actor=owner)
                stamp(row,at(day,20))
                opening=expected
        for i in range(size(1,13)):
            day=today+timedelta(days=35+i)
            add(StaffTimeOff,staff=staff[i],start_date=day,end_date=day,reason='مرخصی برنامه ریزی شده آزمایشی')
            add(SpecialistRequest,staff=staff[i],kind='material' if i%2 else 'shift',status='pending',description='درخواست آزمایشی بررسی مدیر')
        for i in range(size(2,25)):
            add(WaitlistEntry,customer=customers[-1-i],service=catalog[i%10][0],preferred_staff=staff[i%10],preferred_date=today+timedelta(days=2+i%10),time_note='عصر' if i%2 else 'صبح',priority=3+i%7,status='open')
        for i in range(size(3,100)):
            add(SpecialistTask,staff=staff[i%13],title=["پیگیری مشتری","کنترل مواد","آماده سازی میز","بررسی نوبت"][i%4],due_date=today+timedelta(days=i%30-15),completed=i%3==0,kind="work",priority="high" if i%5==0 else "normal")
        for i,c in enumerate(customers[:size(3,100)]):
            add(FollowUp,customer=c,reason="پیگیری مراجعه آزمایشی",status="done" if i%3==0 else "open",next_follow_up_at=today+timedelta(days=i%14),assigned_to=staff[10+i%2])
        for i,segment in enumerate(Campaign.Segment.values[:size(2,6)]):
            add(Campaign,title=f"کمپین آزمایشی {i+1}",segment=segment,message="متن نمایشی؛ ارسال ممنوع",status="draft",request_key=key(f"campaign-{i}"))
        for i in range(size(1,3)):
            add(LoyaltyReward,title=f"هدیه آزمایشی {i+1}",points_cost=100+i*100)
        for c in customers:
            refresh_customer_stats(c)
            c.refresh_from_db()
            stale=bool(c.last_visit_at and c.last_visit_at<now-timedelta(days=45))
            Customer.objects.filter(pk=c.pk).update(status='inactive' if stale else 'vip' if c.is_vip else 'active' if c.total_visits else 'new')
            if stale: c.tags.add(inactive)
            if Invoice.objects.filter(salon=salon,customer=c,balance_at_issue_toman__gt=0).exists(): c.tags.add(debtor)
        for model in (AccountMovement, CashClose, CommissionSettlement, Refund, MaterialCost, ProductSale, StockMovement):
            counts[model.__name__]=model.objects.filter(salon=salon).count()
        counts["Invoice"]=Invoice.objects.filter(salon=salon).count()
        counts["Payment"]=Payment.objects.filter(salon=salon).count()
        counts['CustomerPackage']=CustomerPackage.objects.filter(salon=salon).count()
        counts['PackageSessionUse']=PackageSessionUse.objects.filter(salon=salon).count()
        counts['Referral']=Referral.objects.filter(salon=salon).count()
        counts['LoyaltyVoucher']=LoyaltyVoucher.objects.filter(salon=salon).count()
        from apps.core.demo_seed.owner_validation import validate_owner_seed
        progress('QA: validating records and preparing manifest')
        validate_owner_seed(salon, opts['customers'], opts['appointments'], future=size(4,80), packages=size(2,60))
        return counts
