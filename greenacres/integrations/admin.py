from django.contrib import admin, messages
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect
from django.urls import path, reverse
from django.utils import timezone

from .models import TwentySyncEvent
from .services.twenty import (
    TwentySyncConfigurationError,
    deliver_due_twenty_sync_events,
)


@admin.register(TwentySyncEvent)
class TwentySyncEventAdmin(admin.ModelAdmin):
    change_list_template = "admin/integrations/twentysyncevent/change_list.html"
    list_display = (
        "source_model",
        "source_object_id",
        "action",
        "status",
        "attempts",
        "created_at",
        "next_attempt_at",
        "sent_at",
    )
    list_filter = ("status", "action", "source_model")
    search_fields = ("event_id", "source_object_id", "source_label", "last_error")
    readonly_fields = (
        "event_id",
        "source_content_type",
        "source_model",
        "source_object_id",
        "source_label",
        "action",
        "payload",
        "status",
        "attempts",
        "last_error",
        "last_attempt_at",
        "next_attempt_at",
        "sent_at",
        "created_at",
        "updated_at",
    )
    ordering = ("-created_at",)

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                "retry-failed/",
                self.admin_site.admin_view(self.retry_failed_view),
                name="integrations_twentysyncevent_retry_failed",
            ),
        ]
        return custom + urls

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context["retry_failed_url"] = reverse(
            "admin:integrations_twentysyncevent_retry_failed"
        )
        return super().changelist_view(request, extra_context=extra_context)

    def retry_failed_view(self, request):
        changelist_url = reverse("admin:integrations_twentysyncevent_changelist")
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])

        failed_events = TwentySyncEvent.objects.filter(
            status=TwentySyncEvent.Status.FAILED
        )
        failed_count = failed_events.count()
        if failed_count == 0:
            self.message_user(
                request,
                "No failed Twenty sync events need retrying.",
                level=messages.INFO,
            )
            return redirect(changelist_url)

        failed_events.update(next_attempt_at=timezone.now())
        retry_limit = TwentySyncEvent.objects.filter(
            status__in=[
                TwentySyncEvent.Status.PENDING,
                TwentySyncEvent.Status.FAILED,
            ]
        ).count()

        try:
            stats = deliver_due_twenty_sync_events(limit=retry_limit)
        except TwentySyncConfigurationError as exc:
            self.message_user(
                request,
                f"Twenty sync was not run: {exc}",
                level=messages.ERROR,
            )
            return redirect(changelist_url)

        level = messages.SUCCESS if stats["failed"] == 0 else messages.WARNING
        self.message_user(
            request,
            "Made "
            f"{failed_count} failed Twenty sync event(s) due and ran the sync worker: "
            f"{stats['sent']} sent, {stats['failed']} failed, "
            f"{stats['skipped']} skipped.",
            level=level,
        )
        return redirect(changelist_url)
