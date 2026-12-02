from datetime import timedelta
import pytest
from django.utils import timezone
from django.core.exceptions import ValidationError
from apps.platform_admin.models import PlatformMessageTemplate
from apps.platform_admin.communications import set_preference, queue_message


@pytest.mark.django_db
def test_revocation_blocks_queue_and_no_replay(user,admin_user):
    pref=set_preference(user=user,channel="sms",destination=user.phone,opted_in=True,evidence="documented consent",actor=admin_user)
    template=PlatformMessageTemplate.objects.create(title="test",channel="sms",body="test")
    when=timezone.now()+timedelta(days=1)
    msg,created=queue_message(preference=pref,template=template,scheduled_at=when,actor=admin_user)
    assert created
    assert not queue_message(preference=pref,template=template,scheduled_at=when,actor=admin_user)[1]
    set_preference(user=user,channel="sms",destination=user.phone,opted_in=False,evidence="withdrawn",actor=admin_user)
    msg.refresh_from_db()
    assert msg.status=="blocked"
    with pytest.raises(ValidationError):
        queue_message(preference=pref,template=template,scheduled_at=when,actor=admin_user)
