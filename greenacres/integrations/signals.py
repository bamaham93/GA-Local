from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import receiver

from integrations.models import TwentySyncEvent
from integrations.services.twenty import queue_twenty_sync_on_commit
from inventory.models import ExtraLoadItem, ShadeStructure, Shed, TruckLoad


@receiver(post_save, sender=TruckLoad)
@receiver(post_save, sender=Shed)
@receiver(post_save, sender=ShadeStructure)
@receiver(post_save, sender=ExtraLoadItem)
def queue_twenty_save(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    action = (
        TwentySyncEvent.Action.CREATED
        if created
        else TwentySyncEvent.Action.UPDATED
    )
    queue_twenty_sync_on_commit(instance, action)


@receiver(post_delete, sender=TruckLoad)
@receiver(post_delete, sender=Shed)
@receiver(post_delete, sender=ShadeStructure)
@receiver(post_delete, sender=ExtraLoadItem)
def queue_twenty_delete(sender, instance, **kwargs):
    queue_twenty_sync_on_commit(instance, TwentySyncEvent.Action.DELETED)


@receiver(m2m_changed, sender=ExtraLoadItem.contained_in_sheds.through)
def queue_twenty_extra_load_item_containment_change(
    sender, instance, action, reverse, **kwargs
):
    if reverse:
        return
    if action not in {"post_add", "post_remove", "post_clear"}:
        return
    queue_twenty_sync_on_commit(instance, TwentySyncEvent.Action.UPDATED)
