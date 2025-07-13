from django.db.models.signals import pre_save
from django.dispatch import receiver
from django.utils.timezone import now
from .models import Shed, ShedStatusLog

@receiver(pre_save, sender=Shed)
def log_status_change(sender, instance, **kwargs):
    if not instance.pk:
        return  # New shed, no old status to compare

    try:
        old_instance = Shed.objects.get(pk=instance.pk)
    except Shed.DoesNotExist:
        return

    if old_instance.status != instance.status:
        # Use a custom attribute to pass the user who made the change
        ShedStatusLog.objects.create(
            shed=instance,
            changed_by=getattr(instance, '_status_changed_by', None),
            old_status=old_instance.status,
            new_status=instance.status,
        )
