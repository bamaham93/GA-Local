from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils.html import format_html
from inventory.services.operational_notifications import (
    resend_sold_shed_email_from_attempt,
    send_sold_shed_ntfy_test,
    shed_for_sold_email_attempt,
)
from inventory.set_tag_forms import SetTagItemForm
from leadtime.models import Manufacturer

# from .models.shed_option import ShedOption, ShedOptionAssignment
from maintenance.ca_certificate import CaCertificateError, load_public_ca_certificate
from maintenance.forms import CaCertificateEmailForm, DatabaseBackupEmailForm
from maintenance.services import send_ca_certificate_email, send_sqlite_backup_email
from notifications.models import RecipientList
from stores.helpers import is_admin, is_management

from .forms import ExtraLoadItemForm
from .models import (
    BuildsheetLayout,
    BuildsheetLayoutAuditLog,
    ChecklistItemState,
    ChecklistTemplate,
    ChecklistTemplateAssignment,
    ChecklistTemplateItem,
    ExtraLoadItem,
    FloorplanPlacement,
    HistoricalInventoryItem,
    NotificationDelivery,
    OperationalEmailAttempt,
    OrderVerification,
    PalletEstimate,
    POLineItem,
    POShippingShedLink,
    SetTagCollection,
    SetTagEmailRecipient,
    SetTagItem,
    SetTagPhotoRoot,
    SetTagSale,
    ShadeStructure,
    Shed,
    ShedHeightProfile,
    ShedOption,
    ShedOptionAssignment,
    ShedShipmentPart,
    ShedStatusLog,
    SoldShedEmailRecipient,
    TruckLoad,
    TruckLoadDriver,
)


@admin.register(NotificationDelivery)
class NotificationDeliveryAdmin(admin.ModelAdmin):
    change_list_template = "admin/inventory/notificationdelivery/change_list.html"
    list_display = (
        "event_type",
        "channel",
        "rule_key",
        "status",
        "priority",
        "target",
        "actor",
        "error",
        "created_at",
    )
    list_select_related = ("actor",)
    list_filter = ("event_type", "channel", "status", "rule_key", "priority")
    search_fields = ("event_key", "target", "error")
    readonly_fields = (
        "event_key",
        "event_type",
        "channel",
        "rule_key",
        "status",
        "target",
        "recipients",
        "actor",
        "priority",
        "error",
        "created_at",
        "updated_at",
    )

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                "send-ntfy-test/",
                self.admin_site.admin_view(self.send_ntfy_test_view),
                name="inventory_notificationdelivery_send_ntfy_test",
            ),
        ]
        return custom + urls

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        if self.has_send_ntfy_test_permission(request):
            extra_context["send_ntfy_test_url"] = reverse(
                "admin:inventory_notificationdelivery_send_ntfy_test"
            )
        return super().changelist_view(request, extra_context=extra_context)

    def has_send_ntfy_test_permission(self, request):
        return bool(
            request.user and request.user.is_active and request.user.is_superuser
        )

    def send_ntfy_test_view(self, request):
        if not self.has_send_ntfy_test_permission(request):
            raise PermissionDenied

        changelist_url = reverse("admin:inventory_notificationdelivery_changelist")
        if request.method == "POST":
            delivery = send_sold_shed_ntfy_test()
            if delivery.status == NotificationDelivery.Status.SENT:
                self.message_user(
                    request,
                    f"TEST ntfy notification sent to {delivery.target}.",
                    level=messages.SUCCESS,
                )
                return redirect(changelist_url)
            if delivery.status == NotificationDelivery.Status.SKIPPED:
                self.message_user(
                    request,
                    (
                        "TEST ntfy notification was skipped. Verify the ntfy "
                        "feature flag and settings."
                    ),
                    level=messages.ERROR,
                )
                return redirect(changelist_url)
            self.message_user(
                request,
                (
                    f"TEST ntfy notification failed for {delivery.target}: "
                    f"{delivery.error or 'unknown error'}"
                ),
                level=messages.ERROR,
            )
            return redirect(changelist_url)

        context = {
            **self.admin_site.each_context(request),
            "title": "Send TEST ntfy notification",
            "opts": self.model._meta,
            "changelist_url": changelist_url,
        }
        return render(
            request,
            "admin/inventory/notificationdelivery/send_ntfy_test.html",
            context,
        )


@admin.register(OperationalEmailAttempt)
class OperationalEmailAttemptAdmin(admin.ModelAdmin):
    change_list_template = "admin/inventory/operationalemailattempt/change_list.html"
    list_display = (
        "attempted_at",
        "log_label",
        "status",
        "recipient",
        "from_email",
        "smtp_username",
        "sent_count",
        "error",
        "resend_sold_shed_email",
    )
    list_filter = ("status", "log_label", "attempted_at")
    search_fields = (
        "log_label",
        "subject",
        "from_email",
        "recipient",
        "smtp_username",
        "error",
        "smtp_error",
    )
    readonly_fields = (
        "attempted_at",
        "log_label",
        "status",
        "subject",
        "from_email",
        "recipient",
        "smtp_username",
        "sent_count",
        "error",
        "error_type",
        "smtp_code",
        "smtp_error",
        "details",
    )

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                "email-database-backup/",
                self.admin_site.admin_view(self.email_database_backup_view),
                name="inventory_operationalemailattempt_email_database_backup",
            ),
            path(
                "email-ca-certificate/",
                self.admin_site.admin_view(self.email_ca_certificate_view),
                name="inventory_operationalemailattempt_email_ca_certificate",
            ),
            path(
                "<int:attempt_id>/resend-sold-shed-email/",
                self.admin_site.admin_view(self.resend_sold_shed_email_view),
                name="inventory_operationalemailattempt_resend_sold_shed_email",
            ),
        ]
        return custom + urls

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        if self.has_database_backup_permission(request):
            extra_context["email_database_backup_url"] = reverse(
                "admin:inventory_operationalemailattempt_email_database_backup"
            )
            extra_context["email_ca_certificate_url"] = reverse(
                "admin:inventory_operationalemailattempt_email_ca_certificate"
            )
        return super().changelist_view(request, extra_context=extra_context)

    def has_database_backup_permission(self, request):
        return bool(
            request.user and request.user.is_active and request.user.is_superuser
        )

    def has_resend_sold_shed_email_permission(self, request):
        return bool(
            request.user and request.user.is_active and request.user.is_superuser
        )

    @admin.display(description="Sold-shed email")
    def resend_sold_shed_email(self, obj):
        shed = shed_for_sold_email_attempt(obj)
        if not shed:
            return "-"
        url = reverse(
            "admin:inventory_operationalemailattempt_resend_sold_shed_email",
            args=[obj.pk],
        )
        return format_html('<a class="button" href="{}">Resend</a>', url)

    def email_database_backup_view(self, request):
        if not self.has_database_backup_permission(request):
            raise PermissionDenied

        changelist_url = reverse("admin:inventory_operationalemailattempt_changelist")
        if request.method == "POST":
            form = DatabaseBackupEmailForm(request.POST)
            if form.is_valid():
                recipient = form.cleaned_data["recipient"]
                try:
                    (
                        accepted,
                        _sent_count,
                        error_message,
                        metadata,
                    ) = send_sqlite_backup_email(
                        actor=request.user,
                        recipient=recipient,
                    )
                except Exception as exc:
                    accepted = False
                    error_message = str(exc)
                    metadata = {}
                if accepted:
                    self.message_user(
                        request,
                        "SQLite database backup emailed to "
                        f"{recipient}. Attachment: {metadata['size_bytes']} bytes.",
                        level=messages.SUCCESS,
                    )
                    return redirect(changelist_url)
                self.message_user(
                    request,
                    f"SQLite database backup email failed: {error_message}",
                    level=messages.ERROR,
                )
        else:
            form = DatabaseBackupEmailForm()

        context = {
            **self.admin_site.each_context(request),
            "title": "Email SQLite database backup",
            "form": form,
            "opts": self.model._meta,
            "changelist_url": changelist_url,
        }
        return render(
            request,
            "admin/inventory/operationalemailattempt/email_database_backup.html",
            context,
        )

    def email_ca_certificate_view(self, request):
        """Email the PUBLIC root certificate so a phone can trust gaga.local."""
        if not self.has_database_backup_permission(request):
            raise PermissionDenied

        changelist_url = reverse("admin:inventory_operationalemailattempt_changelist")
        try:
            certificate = load_public_ca_certificate()
            certificate_error = ""
        except CaCertificateError as exc:
            certificate = None
            certificate_error = str(exc)

        if request.method == "POST" and certificate is not None:
            form = CaCertificateEmailForm(request.POST)
            if form.is_valid():
                recipient = form.cleaned_data["recipient"]
                try:
                    accepted, _sent_count, error_message, _details = (
                        send_ca_certificate_email(
                            actor=request.user, recipient=recipient
                        )
                    )
                except Exception as exc:
                    accepted = False
                    error_message = str(exc)
                if accepted:
                    self.message_user(
                        request,
                        f"Root certificate emailed to {recipient}.",
                        level=messages.SUCCESS,
                    )
                    return redirect(changelist_url)
                self.message_user(
                    request,
                    f"Root certificate email failed: {error_message}",
                    level=messages.ERROR,
                )
        else:
            form = CaCertificateEmailForm()

        context = {
            **self.admin_site.each_context(request),
            "title": "Email root certificate",
            "form": form,
            "certificate": certificate,
            "certificate_error": certificate_error,
            "opts": self.model._meta,
            "changelist_url": changelist_url,
        }
        return render(
            request,
            "admin/inventory/operationalemailattempt/email_ca_certificate.html",
            context,
        )

    def resend_sold_shed_email_view(self, request, attempt_id):
        if not self.has_resend_sold_shed_email_permission(request):
            raise PermissionDenied

        attempt = get_object_or_404(OperationalEmailAttempt, pk=attempt_id)
        shed = shed_for_sold_email_attempt(attempt)
        changelist_url = reverse("admin:inventory_operationalemailattempt_changelist")
        if not shed:
            self.message_user(
                request,
                "Could not find a CrossCut shed for this sold-shed email attempt.",
                level=messages.ERROR,
            )
            return redirect(changelist_url)

        if request.method == "POST":
            result = resend_sold_shed_email_from_attempt(attempt, user=request.user)
            if result.get("accepted"):
                self.message_user(
                    request,
                    "Sold-shed email resent to " f"{result.get('target', '')}.",
                    level=messages.SUCCESS,
                )
            else:
                self.message_user(
                    request,
                    f"Sold-shed email resend failed: {result.get('message', '')}",
                    level=messages.ERROR,
                )
            return redirect(changelist_url)

        context = {
            **self.admin_site.each_context(request),
            "title": "Resend sold-shed email",
            "attempt": attempt,
            "shed": shed,
            "opts": self.model._meta,
            "changelist_url": changelist_url,
        }
        return render(
            request,
            "admin/inventory/operationalemailattempt/resend_sold_shed_email.html",
            context,
        )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(SoldShedEmailRecipient)
class SoldShedEmailRecipientAdmin(admin.ModelAdmin):
    """Old bookmark. Sold-shed recipients are now a shared recipient list."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        recipient_list = RecipientList.objects.filter(slug="sold-shed").first()
        self.message_user(
            request,
            "Sold-shed email recipients are now managed here, as a recipient list.",
            level=messages.INFO,
        )
        if recipient_list:
            return redirect(
                "admin:notifications_recipientlist_change", recipient_list.pk
            )
        return redirect("admin:notifications_recipientlist_changelist")


@admin.register(SetTagEmailRecipient)
class SetTagEmailRecipientAdmin(admin.ModelAdmin):
    list_display = ("email",)
    search_fields = ("email", "name")
    readonly_fields = ("created_at", "updated_at")


@admin.register(SetTagCollection)
class SetTagCollectionAdmin(admin.ModelAdmin):
    list_display = ("name", "active", "source_link")
    search_fields = ("name",)


@admin.register(SetTagItem)
class SetTagItemAdmin(admin.ModelAdmin):
    form = SetTagItemForm
    actions = ("send_test_email",)
    list_display = (
        "description",
        "item_number",
        "ebms_po_number",
        "ebms_invoice_number",
        "quantity_available",
        "quantity_confirmed",
        "notification_mode",
        "collection",
    )
    list_filter = ("collection", "notification_mode", "quantity_confirmed")
    search_fields = (
        "description",
        "item_number",
        "ebms_po_number",
        "ebms_invoice_number",
    )
    readonly_fields = ("created_at", "updated_at")

    def save_model(self, request, obj, form, change):
        form.save()

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except ValidationError as exc:
            self.message_user(request, "; ".join(exc.messages), level=messages.ERROR)
            return redirect(request.path)

    @admin.action(description="Send TEST email (test recipient and topic only)")
    def send_test_email(self, request, queryset):
        from inventory.services.set_tags import send_item_test_email

        for item in queryset.select_related("collection"):
            send_item_test_email(item, user=request.user)
        self.message_user(
            request, "Processed test sends; see Notification deliveries for results."
        )


@admin.register(SetTagSale)
class SetTagSaleAdmin(admin.ModelAdmin):
    list_display = ("item", "quantity", "remaining_quantity", "sold_by", "sold_at")
    list_filter = ("sold_at",)
    search_fields = (
        "item__description",
        "item__item_number",
        "item__ebms_po_number",
        "item__ebms_invoice_number",
    )
    actions = ("retry_failed_email", "send_test_email")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_notify_permission(self, request):
        return request.user.has_perm("inventory.change_settagsale")

    @admin.action(
        description="Retry failed / pending sale emails", permissions=["notify"]
    )
    def retry_failed_email(self, request, queryset):
        from inventory.services.set_tags import deliver_sale_safely

        for sale in queryset:
            deliver_sale_safely(sale.pk)
        self.message_user(
            request,
            "Processed selected sales; see Notification deliveries for results.",
        )

    @admin.action(
        description="Send TEST email (test recipient and topic only)",
        permissions=["notify"],
    )
    def send_test_email(self, request, queryset):
        from inventory.services.set_tags import send_sale_notification

        for sale in queryset.select_related("sold_by"):
            send_sale_notification(sale, is_test=True)
        self.message_user(
            request, "Processed test sends; see Notification deliveries for results."
        )


class ShedOptionAdminForm(forms.ModelForm):
    class Meta:
        model = ShedOption
        fields = "__all__"

    def clean_code(self):
        code = (self.cleaned_data.get("code") or "").strip().upper()
        if not code:
            return None
        old_code = (self.instance.code or "").strip().upper()
        if self.instance.pk and code == old_code:
            return self.instance.code
        if (
            ShedOption.objects.filter(code__iexact=code)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError(
                "Another Shed Option already uses this EBMS product code."
            )
        return code


@admin.register(ShedOption)
class ShedOptionAdmin(admin.ModelAdmin):
    form = ShedOptionAdminForm
    list_display = (
        "name",
        "code",
        "default_note",
        "designer_feature",
        "is_locatable",
        "floorplan_width_ft",
        "floorplan_depth_ft",
    )
    list_filter = ("is_locatable", "designer_mapping")
    search_fields = ("name", "code", "default_note")
    ordering = ("name",)

    @admin.display(description="Designer feature")
    def designer_feature(self, obj):
        from .designer_option_mapping import feature_label, option_mapping

        key, priority = option_mapping(obj)
        if not key:
            return "Not mapped"
        source = {0: "legacy name", 1: "manual", 2: "EBMS code"}[priority]
        return f"{feature_label(key)} ({source})"

    fieldsets = (
        (None, {"fields": ("name", "code", "default_note", "designer_mapping")}),
        (
            "Floorplan",
            {
                "fields": ("is_locatable", "floorplan_width_ft", "floorplan_depth_ft"),
                "description": (
                    "Mark 'Is locatable' to require placement on the per-shed floorplan editor. "
                    "Width is the dimension along the wall; Depth is the dimension from the wall inward."
                ),
            },
        ),
    )


class ShedOptionAssignmentInline(admin.TabularInline):
    model = ShedOptionAssignment
    extra = 0
    autocomplete_fields = ("option",)
    fields = ("option", "quantity", "color", "window_grid_color", "note")
    verbose_name_plural = "Applied Options"


@admin.register(HistoricalInventoryItem)
class HistoricalInventoryItemAdmin(admin.ModelAdmin):
    list_display = [
        "serial_number",
        "vendor_code",
        "customer_code",
        "status",
        "product_category",
        "material",
        "date_purchased_from_vendor",
    ]
    search_fields = [
        "serial_number",
        "customer_code",
        "vendor_code",
        "raw_description",
    ]
    list_filter = ["vendor_code", "status", "product_category", "material"]
    readonly_fields = ["imported_at", "updated_at"]
    ordering = ["serial_number"]


# Register your models here.
class ActiveManufacturerAdminForm(forms.ModelForm):
    """Prevent assigning inactive vendors while leaving historical records editable."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "manufacturer" in self.fields:
            self.fields["manufacturer"].queryset = Manufacturer.selectable(
                getattr(self.instance, "manufacturer_id", None)
            )


@admin.register(Shed)
class ShedAdmin(admin.ModelAdmin):
    """ """

    list_display = [
        "serial",
        "manufacturer",
        "width",
        "length",
        "style",
        "status",
        "checklist_type",
        "store",
    ]
    exclude = ("reviewed_at_1", "reviewed_at_2")
    readonly_fields = (
        "reviewed_by_1",
        "reviewed_at_1",
        "reviewed_by_2",
        "reviewed_at_2",
    )
    inlines = [ShedOptionAssignmentInline]
    form = ActiveManufacturerAdminForm
    autocomplete_fields = ["contained_in_shed", "manufacturer"]
    search_fields = ["serial", "customer_code"]
    list_filter = ["store", "manufacturer", "status", "style"]


@admin.register(ShedHeightProfile)
class ShedHeightProfileAdmin(admin.ModelAdmin):
    list_display = ("style", "width", "base_height_ft")
    list_filter = ("style", "width")
    search_fields = ("style", "width")
    ordering = ("style", "width")


@admin.register(ShadeStructure)
class ShadeStructureAdmin(admin.ModelAdmin):
    """
    Admin for ShadeStructure model.
    Much simpler than Shed - no options, no status tracking.
    """

    change_list_template = "admin/inventory/shadestructure_changelist.html"
    form = ActiveManufacturerAdminForm
    autocomplete_fields = ["manufacturer"]

    list_display = [
        "serial",
        "customer_code",
        "structure_style",
        "shape",
        "width",
        "length",
        "kit",
        "order_date",
        "load",
        "checklist_type",
        "manufacturer",
        "store",
    ]
    list_filter = [
        "store",
        "manufacturer",
        "structure_style",
        "shape",
        "kit",
        "checklist_type",
        "load",
    ]
    search_fields = [
        "serial",
        "customer_code",
        "structure_style",
        "shape",
        "width",
        "length",
    ]
    fieldsets = (
        (
            "Serial & Customer",
            {"fields": ("serial", "customer_code", "order_date")},
        ),
        (
            "Structure Details",
            {
                "fields": (
                    "structure_style",
                    "shape",
                    "width",
                    "length",
                    "checklist_type",
                    "manufacturer",
                )
            },
        ),
        (
            "Kit Information",
            {
                "fields": ("kit", "kit_width", "kit_length"),
                "description": "Kit dimensions (if different from structure dimensions)",
            },
        ),
        (
            "Container Relationship",
            {
                "fields": ("contained_in_shed",),
                "description": "If this structure is shipped inside another shed, select the container shed",
            },
        ),
        (
            "Truck Load",
            {"fields": ("load",)},
        ),
        (
            "Store",
            {"fields": ("store",)},
        ),
    )


@admin.register(TruckLoadDriver)
class TruckLoadDriverAdmin(admin.ModelAdmin):
    list_display = ("display_name", "active")
    list_filter = ("active",)
    search_fields = ("display_name",)

    def _can_manage(self, request):
        user = request.user
        return (
            user.is_active
            and user.is_staff
            and (user.is_superuser or is_management(user) or is_admin(user))
        )

    def has_module_permission(self, request):
        return self._can_manage(request)

    def has_view_permission(self, request, obj=None):
        return self._can_manage(request)

    def has_add_permission(self, request):
        return self._can_manage(request)

    def has_change_permission(self, request, obj=None):
        return self._can_manage(request)

    def has_delete_permission(self, request, obj=None):
        # Deactivate drivers instead of deleting historical roster entries.
        return False


@admin.register(TruckLoad)
class AdminTruckLoad(admin.ModelAdmin):
    list_display = [
        "__str__",
        "year",
        "load_number",
        "ordered",
        "order_date",
        "pickup_date",
        "received_date",
        "driver",
        "current_lane",
        "lane_updated_at",
        "shed_count",
        "shade_structure_count",
    ]
    readonly_fields = ["lane_updated_at", "driver"]
    autocomplete_fields = ["current_lane"]

    # REQUIRED for autocomplete_fields on CalendarEventAdmin
    search_fields = (
        "load_number",
        "year",
        "id",
    )

    def shed_count(self, obj):
        return obj.shed_set.count()

    shed_count.short_description = "Shed Count"

    def shade_structure_count(self, obj):
        return obj.shade_structures.count()

    shade_structure_count.short_description = "Shade Structure Count"


class POLineItemInline(admin.TabularInline):
    model = POLineItem
    extra = 0
    fields = ("sku", "quantity", "vendor", "description")
    readonly_fields = ("sku", "quantity", "vendor", "description")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


class PalletEstimateInline(admin.TabularInline):
    model = PalletEstimate
    extra = 0
    max_num = 1
    fields = (
        "center_estimate",
        "low_bound",
        "high_bound",
        "confidence",
        "pallets_received",
    )
    readonly_fields = ("center_estimate", "low_bound", "high_bound", "confidence")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ExtraLoadItem)
class ExtraLoadItemAdmin(admin.ModelAdmin):
    readonly_fields = [
        "received_quantity",
        "received_at",
        "received_by",
        "cancelled",
        "imported_text",
    ]

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        from .services.extra_items import snapshot

        form.before = (
            snapshot(ExtraLoadItem.objects.select_for_update().get(pk=obj.pk))
            if change
            else {}
        )
        obj.revision += 1
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        from .services.extra_items import log_change

        super().save_related(request, form, formsets, change)
        form.instance.refresh_from_db()
        log_change(
            form.instance,
            form.before,
            request.user,
            "Edited" if change else "Created",
            "Admin",
        )

    list_display = [
        "name",
        "serial",
        "customer_code",
        "category",
        "checklist_type",
        "estimate_summary",
        "received_quantity",
        "width",
        "length",
        "load",
        "on_deck",
        "manufacturer",
        "store",
    ]
    list_filter = ["store", "manufacturer", "load", "category", "checklist_type"]
    search_fields = ["name", "serial", "customer_code", "notes"]
    filter_horizontal = ["contained_in_sheds"]
    autocomplete_fields = ["manufacturer"]
    form = ExtraLoadItemForm
    inlines = [PalletEstimateInline, POLineItemInline]

    def estimate_summary(self, obj):
        estimate = getattr(obj, "pallet_estimate", None)
        if estimate:
            return (
                f"{estimate.center_estimate} "
                f"({estimate.low_bound}-{estimate.high_bound})"
            )
        return "-"

    estimate_summary.short_description = "Pallets"


@admin.register(POShippingShedLink)
class POShippingShedLinkAdmin(admin.ModelAdmin):
    list_display = [
        "po_number",
        "shed",
        "shipping_date",
        "received_quantity",
        "created_by",
        "created_at",
        "updated_at",
    ]
    list_filter = ["shipping_date", "created_at"]
    search_fields = ["po_number", "normalized_po_number", "shed__serial", "source_text"]
    readonly_fields = ["created_at", "updated_at"]


@admin.register(ShedShipmentPart)
class ShedShipmentPartAdmin(admin.ModelAdmin):
    list_display = ["serial", "shed", "part_name", "width", "length", "load", "on_deck"]
    list_filter = ["load"]
    search_fields = ["shed__serial", "part_name"]
    autocomplete_fields = ["shed", "load"]
    filter_horizontal = ["contained_in_sheds"]


class ShedStatusLogInline(admin.TabularInline):
    model = ShedStatusLog
    extra = 0
    readonly_fields = ("old_status", "new_status", "changed_by", "timestamp")
    can_delete = False


@admin.register(ShedStatusLog)
class ShedStatusLogAdmin(admin.ModelAdmin):
    list_display = (
        "shed",
        "get_old_status_display",
        "get_new_status_display",
        "changed_by",
        "timestamp",
    )
    readonly_fields = (
        "shed",
        "get_old_status_display",
        "get_new_status_display",
        "changed_by",
        "timestamp",
    )


class ChecklistTemplateItemInline(admin.TabularInline):
    model = ChecklistTemplateItem
    extra = 1


@admin.register(ChecklistTemplate)
class ChecklistTemplateAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "target_type",
        "category_key",
        "checklist_type",
        "is_active",
    ]
    list_filter = ["target_type", "checklist_type", "is_active"]
    search_fields = ["name", "category_key", "checklist_type"]
    inlines = [ChecklistTemplateItemInline]


@admin.register(ChecklistItemState)
class ChecklistItemStateAdmin(admin.ModelAdmin):
    list_display = [
        "template_item",
        "content_type",
        "object_id",
        "is_completed",
        "completed_by",
        "completed_at",
    ]
    list_filter = ["content_type", "is_completed"]
    search_fields = ["template_item__label", "object_id"]


@admin.register(ChecklistTemplateAssignment)
class ChecklistTemplateAssignmentAdmin(admin.ModelAdmin):
    list_display = ["template", "content_type", "object_id", "created_by", "created_at"]
    list_filter = ["content_type", "template"]
    search_fields = ["template__name", "object_id"]


class BuildsheetLayoutAuditLogInline(admin.TabularInline):
    model = BuildsheetLayoutAuditLog
    extra = 0
    readonly_fields = ("action", "layout_name", "changed_by", "timestamp", "note")
    can_delete = False
    fields = ("action", "layout_name", "changed_by", "timestamp", "note")


@admin.register(BuildsheetLayout)
class BuildsheetLayoutAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "is_default",
        "template_source",
        "created_by",
        "created_at",
        "updated_at",
        "open_editor_link",
    )
    list_filter = ("is_default",)
    search_fields = ("name", "description")
    readonly_fields = ("created_at", "updated_at", "open_editor_link")
    fields = (
        "name",
        "description",
        "is_default",
        "background_pdf",
        "background_image",
        "open_editor_link",
        "created_at",
        "updated_at",
    )
    inlines = [BuildsheetLayoutAuditLogInline]

    def open_editor_link(self, obj):
        if obj.pk:
            from django.urls import reverse
            from django.utils.html import format_html

            url = reverse("buildsheet_layout_editor", kwargs={"pk": obj.pk})
            return format_html(
                '<a class="button" href="{}" target="_blank">🎨 Open Visual Editor</a>',
                url,
            )
        return "—"

    open_editor_link.short_description = "Visual Editor"

    def template_source(self, obj):
        if obj.background_pdf:
            return "PDF"
        if obj.background_image:
            return "Image"
        return "Default"

    template_source.short_description = "Template"


@admin.register(BuildsheetLayoutAuditLog)
class BuildsheetLayoutAuditLogAdmin(admin.ModelAdmin):
    list_display = ("layout_name", "action", "changed_by", "timestamp")
    list_filter = ("action",)
    readonly_fields = (
        "layout",
        "layout_name",
        "action",
        "changed_by",
        "timestamp",
        "previous_data",
        "new_data",
        "note",
    )


class FloorplanPlacementInline(admin.TabularInline):
    model = FloorplanPlacement
    extra = 0
    readonly_fields = ("placed_at", "updated_at", "placed_by")
    fields = (
        "option_assignment",
        "placement_index",
        "pos_x",
        "pos_y",
        "wall",
        "placed_by",
        "placed_at",
    )


@admin.register(FloorplanPlacement)
class FloorplanPlacementAdmin(admin.ModelAdmin):
    list_display = (
        "shed",
        "option_assignment",
        "placement_index",
        "pos_x",
        "pos_y",
        "wall",
        "placed_by",
        "placed_at",
    )
    list_filter = ("wall",)
    search_fields = ("shed__serial", "option_assignment__option__name")
    readonly_fields = ("placed_at", "updated_at")


@admin.register(SetTagPhotoRoot)
class SetTagPhotoRootAdmin(admin.ModelAdmin):
    list_display = ("name", "folder_id", "collection", "active")
    list_filter = ("active", "collection")


@admin.register(OrderVerification)
class OrderVerificationAdmin(admin.ModelAdmin):
    """Read-only audit. Comparisons are recorded from the shed's compare page."""

    list_display = ("shed", "basis", "result", "invoice_number", "verified_by", "verified_at")
    list_filter = ("basis", "result")
    search_fields = ("shed__serial", "invoice_number")
    list_select_related = ("shed", "verified_by")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
