from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.customers.models import Customer, CustomerNote, CustomerTag
from apps.finance.models import Payment
from apps.salons.models import SalonMembership
from apps.services.models import Service
from apps.staff.models import StaffProfile


@pytest.mark.django_db
def test_customer_detail_hides_finance_for_receptionist(client, salon, owner_membership):
    reception = User.objects.create_user(phone="+989121111111", full_name="پذیرش")
    SalonMembership.objects.create(user=reception, salon=salon, role=SalonMembership.Role.RECEPTIONIST)
    customer = Customer.objects.create(
        salon=salon,
        full_name="مشتری تست",
        phone="+989121222222",
        total_spent_toman=1_500_000,
    )
    client.force_login(reception)
    session = client.session
    session["active_salon_id"] = str(salon.id)
    session.save()

    url = reverse("customers:detail", kwargs={"pk": customer.pk})
    response = client.get(url)
    assert response.status_code == 200
    body = response.content.decode()
    assert "مجموع خرید" not in body
    assert "پرداخت‌ها" not in body


@pytest.mark.django_db
def test_customer_detail_shows_finance_for_manager(client, salon, owner_membership):
    customer = Customer.objects.create(
        salon=salon,
        full_name="مشتری مالی",
        phone="+989121333333",
        total_spent_toman=2_000_000,
    )
    Payment.objects.create(
        salon=salon,
        customer=customer,
        paid_amount_toman=500_000,
        total_amount_toman=500_000,
    )
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.id)
    session.save()

    url = reverse("customers:detail", kwargs={"pk": customer.pk})
    response = client.get(url)
    body = response.content.decode()
    assert response.status_code == 200
    assert "مجموع خرید" in body
    assert "پرداخت‌ها" in body
    assert "سابقهٔ فعالیت" in body
    assert "Timeline" not in body


@pytest.mark.django_db
def test_customer_add_note_appears_on_detail(client, owner_membership, salon):
    customer = Customer.objects.create(salon=salon, full_name="یادداشت", phone="+989121444444")
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.id)
    session.save()

    note_url = reverse("customers:add_note", kwargs={"pk": customer.pk})
    client.post(note_url, {"body": "اولین یادداشت"})
    detail = client.get(reverse("customers:detail", kwargs={"pk": customer.pk}))
    assert "اولین یادداشت" in detail.content.decode()
    note = CustomerNote.objects.get(customer=customer)
    assert note.body == "اولین یادداشت"


@pytest.mark.django_db
def test_customer_detail_upcoming_appointment(client, owner_membership, salon):
    customer = Customer.objects.create(salon=salon, full_name="نوبت", phone="+989121555555")
    service = Service.objects.create(salon=salon, name="کوتاهی", duration_minutes=30, price_toman=200_000)
    membership = SalonMembership.objects.create(
        user=User.objects.create_user(phone="+989121555556", full_name="متخصص"),
        salon=salon,
        role=SalonMembership.Role.SPECIALIST,
    )
    staff = StaffProfile.objects.create(salon=salon, membership=membership, display_name="آرایشگر")
    start = timezone.now() + timedelta(days=2)
    Appointment.objects.create(
        salon=salon,
        customer=customer,
        staff=staff,
        service=service,
        start_at=start,
        end_at=start + timedelta(minutes=30),
        price_toman=200_000,
        status=Appointment.Status.CONFIRMED,
    )
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.id)
    session.save()

    response = client.get(reverse("customers:detail", kwargs={"pk": customer.pk}))
    body = response.content.decode()
    assert "نوبت‌های پیش‌رو" in body
    assert "کوتاهی" in body
    assert "آرایشگر" in body


@pytest.mark.django_db
def test_customer_detail_premium_profile_uses_real_customer_attributes(client, salon, owner_membership):
    customer = Customer.objects.create(
        salon=salon,
        full_name="مشتری ویژه تست",
        phone="+989121555557",
        is_vip=True,
        status=Customer.Status.VIP,
    )
    tag = CustomerTag.objects.create(salon=salon, name="رنگ مو")
    customer.tags.add(tag)
    service = Service.objects.create(salon=salon, name="کراتین تخصصی", duration_minutes=60, price_toman=900_000)
    staff_user = User.objects.create_user(phone="+989121555558", full_name="متخصص تست")
    membership = SalonMembership.objects.create(
        user=staff_user, salon=salon, role=SalonMembership.Role.SPECIALIST
    )
    staff = StaffProfile.objects.create(salon=salon, membership=membership, display_name="متخصص کراتین")
    start = timezone.now() - timedelta(days=2)
    Appointment.objects.create(
        salon=salon,
        customer=customer,
        staff=staff,
        service=service,
        start_at=start,
        end_at=start + timedelta(minutes=60),
        price_toman=900_000,
        status=Appointment.Status.COMPLETED,
    )
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.id)
    session.save()

    response = client.get(reverse("customers:detail", kwargs={"pk": customer.pk}))
    assert response.status_code == 200
    body = response.content.decode()
    assert 'customer-detail-premium.css' in body
    assert 'customer-detail-header__ornament' in body
    assert 'customer-detail-header__illustration' in body
    header = body.split('<header class="customer-detail-header"', 1)[1].split('</header>', 1)[0]
    assert 'مشتری ویژه تست' in header
    assert 'ویرایش اطلاعات' in header
    assert 'ثبت نوبت' not in header
    assert 'customer-detail-hero-title' not in header
    assert 'customer-detail-header__avatar--icon' in body
    assert 'customer-detail-header__avatar--initials' not in body
    assert 'customer-detail-workspace__primary' in body
    assert 'customer-detail-workspace__aside' in body
    assert 'customer-detail-history' in body

    assert 'customer-detail-breadcrumbs' not in header
    assert 'عضو سالن از' not in header
    assert "مشتری ویژه" in body
    assert "خدمات پرتکرار" in body
    assert "کراتین تخصصی" in body
    assert "رنگ مو" in body
    assert "ویرایش اطلاعات" in body
    assert "سابقهٔ فعالیت" in body


@pytest.mark.django_db
def test_customer_detail_frequent_services_excludes_other_customers(client, salon, owner_membership):
    customer = Customer.objects.create(salon=salon, full_name="مراجعه کننده", phone="+989121555559")
    other_customer = Customer.objects.create(salon=salon, full_name="دیگری", phone="+989121555560")
    other_service = Service.objects.create(
        salon=salon, name="خدمت مخصوص مشتری دیگر", duration_minutes=30, price_toman=100_000
    )
    membership = SalonMembership.objects.create(
        salon=salon,
        user=User.objects.create_user(phone="+989121555561", full_name="متخصص دیگر"),
        role=SalonMembership.Role.SPECIALIST,
    )
    staff = StaffProfile.objects.create(salon=salon, membership=membership, display_name="متخصص")
    start = timezone.now() - timedelta(days=1)
    Appointment.objects.create(
        salon=salon,
        customer=other_customer,
        staff=staff,
        service=other_service,
        start_at=start,
        end_at=start + timedelta(minutes=30),
        price_toman=100_000,
        status=Appointment.Status.COMPLETED,
    )
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.id)
    session.save()
    response = client.get(reverse("customers:detail", kwargs={"pk": customer.pk}))
    assert response.status_code == 200
    body = response.content.decode()
    preferences = body.split('aria-label="علایق و برچسب‌های مشتری"', 1)[1].split("</section>", 1)[0]
    assert "خدمت مخصوص مشتری دیگر" not in preferences
    assert "پس از ثبت خدمات انجام‌شده نمایش داده می‌شود." in body


@pytest.mark.django_db
def test_customer_detail_compact_notes_keep_all_records_accessible(client, salon, owner_membership):
    customer = Customer.objects.create(
        salon=salon, full_name="مشتری با یادداشت‌های متعدد", phone="+989121555562"
    )
    for index in range(3):
        CustomerNote.objects.create(
            salon=salon,
            customer=customer,
            author=owner_membership.user,
            body=f"یادداشت شماره {index + 1}",
        )

    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.id)
    session.save()
    response = client.get(reverse("customers:detail", kwargs={"pk": customer.pk}))
    assert response.status_code == 200
    body = response.content.decode()
    for index in range(3):
        assert f"یادداشت شماره {index + 1}" in body
    assert 'x-show="showAllNotes" x-cloak' in body
    assert 'showAllNotes = !showAllNotes' in body
    assert 'مشاهده همه یادداشت‌ها' in body


@pytest.mark.django_db
def test_customer_detail_booking_cta_loads_modal_with_customer_locked(client, salon, owner_membership):
    """Both booking CTAs must have a real modal on the initial profile."""
    customer = Customer.objects.create(
        salon=salon, full_name="مشتری جهت رزرو", phone="+989121555563"
    )
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.id)
    session.save()

    path = reverse("customers:detail", kwargs={"pk": customer.pk})
    initial = client.get(path)
    assert initial.status_code == 200
    initial_html = initial.content.decode()
    assert f'href="{path}?book=1"' in initial_html
    assert "appointments/partials/appointment_booking_modal.html" not in initial_html
    assert initial.context['appointment_form'] is not None
    assert initial.context['customer_locked'] == customer
    assert 'bookOpen: false' in initial_html
    assert initial_html.count('data-customer-booking-host]') == 1
    # Match the rendered form attribute, not the JavaScript selector string.
    assert '\n  data-appt-booking-form\n' in initial_html

    opened = client.get(path + "?book=1")
    assert opened.status_code == 200
    body = opened.content.decode()
    assert "bookOpen: true" in body
    assert 'x-show="bookOpen"' in body
    assert 'data-appt-booking-form' in body
    assert "مشتری جهت رزرو" in body
    assert 'name="from_customer_detail"' in body
    assert f'value="{customer.pk}"' in body
    assert 'customer-detail-booking-lock' in body


@pytest.mark.django_db
def test_customer_edit_preserves_existing_tags_and_email(salon):
    from apps.customers.forms import CustomerForm
    customer = Customer.objects.create(salon=salon, full_name="مشتری", phone="+989121555564", email="customer@example.com")
    tag = CustomerTag.objects.create(salon=salon, name="ویژه")
    customer.tags.add(tag)
    form = CustomerForm(data={"full_name": "مشتری ویرایش شده", "phone_input": "09121555564", "status": customer.status, "tags": [], "email": "ignored@example.com"}, instance=customer, salon=salon)
    assert "email" not in form.fields
    assert "tags" not in form.fields
    assert form.is_valid(), form.errors
    form.save()
    customer.refresh_from_db()
    assert customer.email == "customer@example.com"
    assert list(customer.tags.all()) == [tag]


@pytest.mark.django_db
@pytest.mark.parametrize("query", ["احمدی مهسا", "مهسا احمدي", "مهسااحمدی", "۰۹۱۲ ۵۵۵ ۵۵۶۵", "00989125555565", "۵۵۵۵۶۵"])
def test_directory_smart_search(salon, query):
    from apps.customers.queries import filter_customers

    wanted = Customer.objects.create(salon=salon, full_name="مهسا احمدي", phone="+989125555565")
    Customer.objects.create(salon=salon, full_name="مریم رضایی", phone="+989121234567")
    assert list(filter_customers(salon, q=query)) == [wanted]
