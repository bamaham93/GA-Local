from delivery import views as delivery_views
from django.urls import path
from reports import views as report_views

from . import set_tag_audit_views, set_tag_views, views
from .designer_create import designer_create
from .designer_import import designer_import_preview, designer_open
from .designer_layout import designer_layout, floorplan_route
from .designer_update import designer_update
from .order_packet_views import (
    load_buildsheets_pdf,
    order_gap_edit,
    order_gaps,
    order_note,
    order_note_withdraw,
    shed_sheet_pdf,
    shed_sheet_remove,
    shed_sheets,
)
from .order_release_views import (
    load_order,
    load_order_retry,
    load_release,
    load_release_pdf,
)
from .order_views import load_order_readiness, order_readiness, order_verification
from .views_search import search_sheds

urlpatterns = [
    path("order-readiness/", order_readiness, name="order_readiness"),
    path(
        "order-readiness/loads/<int:load_id>/",
        load_order_readiness,
        name="load_order_readiness",
    ),
    path(
        "sheds/<int:shed_id>/compare-order/",
        order_verification,
        name="order_verification",
    ),
    path(
        "order-readiness/loads/<int:load_id>/buildsheets.pdf",
        load_buildsheets_pdf,
        name="load_buildsheets_pdf",
    ),
    path(
        "order-readiness/loads/<int:load_id>/release/",
        load_release,
        name="load_release",
    ),
    path("order-releases/<int:pk>/order/", load_order, name="load_order"),
    path(
        "order-releases/<int:pk>/emails/<int:delivery_id>/retry/",
        load_order_retry,
        name="load_order_retry",
    ),
    path(
        "order-releases/<int:pk>/packet.pdf", load_release_pdf, name="load_release_pdf"
    ),
    path("order-readiness/gaps/", order_gaps, name="order_gaps"),
    path("order-readiness/gaps/<int:pk>/", order_gap_edit, name="order_gap_edit"),
    path("order-readiness/<str:subject>/<int:pk>/note/", order_note, name="order_note"),
    path(
        "order-readiness/notes/<int:pk>/withdraw/",
        order_note_withdraw,
        name="order_note_withdraw",
    ),
    path("sheds/<int:shed_id>/sheets/", shed_sheets, name="shed_sheets"),
    path("sheds/sheets/<int:pk>/pdf/", shed_sheet_pdf, name="shed_sheet_pdf"),
    path("sheds/sheets/<int:pk>/remove/", shed_sheet_remove, name="shed_sheet_remove"),
    path("set-tags/audit/", set_tag_audit_views.audit, name="set_tag_audit"),
    path(
        "set-tags/audit/pdf/", set_tag_audit_views.audit_pdf, name="set_tag_audit_pdf"
    ),
    path("set-tags/", set_tag_views.set_tag_list, name="set_tag_list"),
    path("set-tags/add/", set_tag_views.set_tag_edit, name="set_tag_add"),
    path("set-tags/<int:pk>/", set_tag_views.set_tag_detail, name="set_tag_detail"),
    path("set-tags/<int:pk>/edit/", set_tag_views.set_tag_edit, name="set_tag_edit"),
    path("", views.home, name="home"),
    path("search", search_sheds, name="search_sheds"),
    path("add_shed", views.add_shed, name="add_shed"),
    path("designer/create/", designer_create, name="designer_create"),
    path("wishlist", views.wishlist, name="wishlist"),
    path(
        "sheds/<int:shed_id>/designer-preview/",
        designer_import_preview,
        name="designer_import_preview",
    ),
    path("sheds/<int:shed_id>/designer/", designer_open, name="designer_open"),
    path(
        "sheds/<int:shed_id>/designer/update/",
        designer_update,
        name="designer_update",
    ),
    path(
        "sheds/<int:shed_id>/designer/layout/",
        designer_layout,
        name="designer_layout",
    ),
    # Keep the old URL working while load contents is owned by the delivery app.
    path("loads", delivery_views.load_contents, name="legacy_inventory_loads"),
    path(
        "po_shipping_pdf_import/",
        views.po_shipping_pdf_import,
        name="po_shipping_pdf_import",
    ),
    path(
        "po_shipping_pdf_import/create-extra-load-item/",
        views.po_extra_load_item_create,
        name="po_extra_load_item_create",
    ),
    path(
        "po_shipping_pdf_import/link-shed/",
        views.po_shed_link_create,
        name="po_shed_link_create",
    ),
    path("add_extra_load_item/", views.add_extra_load_item, name="add_extra_load_item"),
    path(
        "config-validation-lab/",
        views.config_validation_lab,
        name="config_validation_lab",
    ),
    path("checklists", views.checklists, name="checklists"),
    path(
        "checklists/<str:target_type>/<int:object_id>/detail/",
        views.checklist_detail,
        name="checklist_detail",
    ),
    path(
        "checklists/<str:target_type>/<int:object_id>/assign/",
        views.checklist_assign_template,
        name="checklist_assign_template",
    ),
    path(
        "checklists/<str:target_type>/<int:object_id>/templates/<int:template_id>/remove/",
        views.checklist_remove_template,
        name="checklist_remove_template",
    ),
    path(
        "checklists/<str:target_type>/<int:object_id>/row/",
        views.checklist_row,
        name="checklist_row",
    ),
    path(
        "checklists/<str:target_type>/<int:object_id>/<int:template_item_id>/set/",
        views.checklist_set_item,
        name="checklist_set_item",
    ),
    path(
        "checklists/bulk-update/",
        views.checklist_bulk_update,
        name="checklist_bulk_update",
    ),
    path(
        "checklists/<str:target_type>/<int:object_id>/",
        views.checklist_data,
        name="checklist_data",
    ),
    path(
        "checklists/<str:target_type>/<int:object_id>/<int:template_item_id>/toggle/",
        views.checklist_toggle,
        name="checklist_toggle",
    ),
    path(
        "checklists/<str:target_type>/<int:object_id>/panel/",
        views.checklist_panel_fragment,
        name="checklist_panel_fragment",
    ),
    path(
        "checklists/<str:target_type>/<int:object_id>/<int:template_item_id>/panel-toggle/",
        views.checklist_panel_toggle,
        name="checklist_panel_toggle",
    ),
    path("edit_shed/<int:shed_id>", views.edit_shed, name="edit_shed"),
    path("delete_shed/<int:shed_id>", views.delete_shed, name="delete_shed"),
    path("to_order/<int:shed_id>", views.to_order, name="to_order"),
    path(
        "to_order/<int:shed_id>/load/",
        views.update_to_order_load,
        name="update_to_order_load",
    ),
    path("ordered_shed/<int:shed_id>", views.ordered_shed, name="ordered_shed"),
    path(
        "copy_shed_to_order/<int:shed_id>",
        views.copy_shed_to_order,
        name="copy_shed_to_order",
    ),
    path("sold_sheds", views.sold_sheds, name="sold_sheds"),
    path("sell_shed/<int:shed_id>", views.sell_shed, name="sell_shed"),
    # path('create_buildsheet/<int:shed_id>', views.create_shed_buildsheet, name='create_buildsheet'),
    path("filled_form/<int:shed_id>", views.filled_form, name="filled_form"),
    # path('filled_form', views.filled_form, name='filled_form')
    path("shed_report", views.shed_report, name="shed_report"),
    path(
        "shed_signs/pdf",
        report_views.shed_signs_pdf,
        name="inventory_shed_signs_pdf",
    ),
    path("shed_signs/pdf/", report_views.shed_signs_pdf),
    path(
        "inventory/review/<int:shed_id>/",
        views.mark_shed_reviewed,
        name="mark_shed_reviewed",
    ),
    path("sheds/<int:shed_id>/receive/", views.receive_shed, name="receive_shed"),
    path("loads/<int:load_id>/receive/", views.receive_load, name="receive_load"),
    # Shade Structure URLs
    path("shade_structures/", views.shade_structures, name="shade_structures"),
    path("add_shade_structure/", views.add_shade_structure, name="add_shade_structure"),
    path(
        "edit_shade_structure/<int:structure_id>/",
        views.edit_shade_structure,
        name="edit_shade_structure",
    ),
    path(
        "delete_shade_structure/<int:structure_id>/",
        views.delete_shade_structure,
        name="delete_shade_structure",
    ),
    # Buildsheet Layout Editor URLs
    path(
        "buildsheet/layouts/",
        views.buildsheet_layout_list,
        name="buildsheet_layout_list",
    ),
    path(
        "buildsheet/layouts/create/",
        views.buildsheet_layout_create,
        name="buildsheet_layout_create",
    ),
    path(
        "buildsheet/layouts/<int:pk>/editor/",
        views.buildsheet_layout_editor,
        name="buildsheet_layout_editor",
    ),
    path(
        "buildsheet/layouts/<int:pk>/pdf-preview/",
        views.buildsheet_layout_pdf_preview,
        name="buildsheet_layout_pdf_preview",
    ),
    path(
        "buildsheet/layouts/<int:pk>/preview/",
        views.native_buildsheet_preview,
        name="native_buildsheet_preview",
    ),
    path(
        "buildsheet/layouts/<int:pk>/duplicate/",
        views.duplicate_native_buildsheet,
        name="duplicate_native_buildsheet",
    ),
    path(
        "buildsheet/layouts/<int:pk>/save/",
        views.buildsheet_layout_save,
        name="buildsheet_layout_save",
    ),
    path(
        "buildsheet/layouts/<int:pk>/delete/",
        views.buildsheet_layout_delete,
        name="buildsheet_layout_delete",
    ),
    # Floorplan Editor URLs. The 3D Designer replaces the editor (#616): old
    # bookmarks open the Designer. The legacy editor stays reachable for
    # rollback (FLOORPLAN_LEGACY_EDITOR) until deployed-data checks pass.
    path(
        "sheds/<int:shed_id>/floorplan/",
        floorplan_route,
        name="floorplan_editor",
    ),
    path(
        "sheds/<int:shed_id>/floorplan/legacy/",
        views.floorplan_editor,
        name="floorplan_editor_legacy",
    ),
    path(
        "sheds/<int:shed_id>/floorplan/save/",
        views.floorplan_save,
        name="floorplan_save",
    ),
]
