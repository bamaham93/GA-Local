import logging
from datetime import datetime

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import models
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from schedule.services import sync_events_for_truckload

from .models import Shed, ShedStatusLog, TruckLoad

logger = logging.getLogger(__name__)


@receiver(pre_save, sender=Shed)
def log_status_change(sender, instance, **kwargs):
    if not instance.pk:
        return  # New shed, no old status to compare

    try:
        old_instance = Shed.objects.get(pk=instance.pk)
    except Shed.DoesNotExist:
        return

    if old_instance.status != instance.status:
        # Store old status for post_save signal
        instance._old_status = old_instance.status

        # Use a custom attribute to pass the user who made the change
        ShedStatusLog.objects.create(
            shed=instance,
            changed_by=getattr(instance, "_status_changed_by", None),
            old_status=old_instance.status,
            new_status=instance.status,
        )


@receiver(post_save, sender=Shed)
def notify_marketing_on_sale(sender, instance, created, **kwargs):
    """
    Send email to marketing team when shed status changes to 'sold'.
    Suppresses email when receiving customer sheds (ORDERED -> SOLD transition)
    since this is just logistics, not an actual sale.
    """
    # Only send email if status changed to 'sold' (not on creation)
    if not created and hasattr(instance, "_old_status"):
        old_status = instance._old_status
        if instance.status == Shed.Status.SOLD and old_status != Shed.Status.SOLD:
            # Skip email if this is a receive workflow (ORDERED -> SOLD)
            # This happens when customer sheds arrive; it's not a new sale
            if old_status == Shed.Status.ORDERED:
                return
            
            try:
                # Send HTML Email
                html_content = render_to_string(
                    "emails/base_email.html",
                    {
                        "sender_name": "Jacob",
                        "serial_number": instance.serial,
                        "year": f"{datetime.now().year}",
                        "customer_code": instance.customer_code or "N/A",
                        "website_url": instance.website_url,
                    },
                )
                text_content = strip_tags(html_content)
                msg = EmailMultiAlternatives(
                    subject=f"We've sold {instance.serial}",
                    body=text_content,
                    from_email="jacob@greenacres.info",
                    to=[settings.SHED_NOTIFICATION_EMAIL],
                )
                msg.attach_alternative(html_content, "text/html")
                msg.extra_headers = {"X-PM-Message-Stream": "shed-updates"}
                msg.send()
            except Exception as e:
                # Log error but don't prevent shed from being saved
                logger.error(f"Failed to send email for shed {instance.serial}: {e}")


@receiver(pre_save, sender=TruckLoad)
def _capture_old_pickup_date(sender, instance: TruckLoad, **kwargs):
    """
    Store the prior pickup_date on the instance so post_save can compare.
    """
    if not instance.pk:
        instance.__old_pickup_date = None
        return
    try:
        old = sender.objects.only("pickup_date").get(pk=instance.pk)
        instance.__old_pickup_date = old.pickup_date
    except sender.DoesNotExist:
        instance.__old_pickup_date = None


@receiver(post_save, sender=TruckLoad)
def _propagate_pickup_date(sender, instance: TruckLoad, created, **kwargs):
    """
    When a TruckLoad's pickup_date is set/changed, push it to its sheds:
    - If load date is set/changed: update sheds whose pickup_date is NULL or equals the old load date.
    - If load date is cleared: clear sheds that exactly matched the old load date (don’t touch custom dates).
    """
    new_date = instance.pickup_date
    old_date = getattr(instance, "__old_pickup_date", None)

    # load date set or changed
    if new_date and new_date != old_date:
        (
            Shed.objects.filter(load=instance)
            .filter(models.Q(pickup_date__isnull=True) | models.Q(pickup_date=old_date))
            .update(pickup_date=new_date)
        )
        return

    # load date cleared
    if new_date is None and old_date is not None:
        Shed.objects.filter(load=instance, pickup_date=old_date).update(
            pickup_date=None
        )


@receiver(post_save, sender=TruckLoad)
def truckload_saved(sender, instance: TruckLoad, **kwargs):
    sync_events_for_truckload(instance)


# @receiver(post_save, sender=TruckLoad)
# def sync_calendar_events_on_truckload_save(sender, instance: TruckLoad, **kwargs):
#     sync_events_for_truckload(instance)
