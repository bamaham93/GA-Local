from django.urls import path
from inventory.views import add_extra_load_item

from . import views
from .brief_views import loading_brief, save_brief_pictures
from .clipboard_views import clipboard_lookup
from .load_email_views import load_ordered_email

urlpatterns = [
    path("clipboard-lookup/", clipboard_lookup, name="clipboard_lookup"),
    path(
        "extra-load-items/actions/", views.extra_item_action, name="extra_item_action"
    ),
    path(
        "extra-load-items/<int:item_id>/",
        views.extra_item_detail,
        name="extra_item_detail",
    ),
    path(
        "extra-load-items/<int:item_id>/edit/",
        add_extra_load_item,
        name="edit_extra_load_item",
    ),
    path("", views.index, name="load_index"),
    path("index", views.index, name="load_index"),
    path("make_load", views.make_load, name="make_load"),
    path("loads/contents/", views.load_contents, name="loads"),
    path("dashboard/", views.load_planning_dashboard, name="load_planning_dashboard"),
    path(
        "extra-load-items/",
        views.extra_load_items_dashboard,
        name="extra_load_items_dashboard",
    ),
    path(
        "extra-load-items/<int:item_id>/assign/",
        views.assign_extra_load_item,
        name="assign_extra_load_item",
    ),
    path(
        "logistics-graph/",
        views.logistics_graph_dashboard,
        name="logistics_graph_dashboard",
    ),
    path(
        "logistics-graph/data/", views.logistics_graph_data, name="logistics_graph_data"
    ),
    path(
        "dashboard/calendar-events/",
        views.load_planning_calendar_events,
        name="load_planning_calendar_events",
    ),
    path("loads/next-number/", views.next_load_number, name="next_load_number"),
    path("loads/create-next/", views.create_next_load, name="create_next_load"),
    path("loads/<int:load_id>/review/", views.review_load, name="review_load"),
    path(
        "loads/<int:load_id>/shed-models/",
        views.load_shed_models,
        name="load_shed_models",
    ),
    path(
        "loads/<int:load_id>/loading-guide.pdf",
        views.loading_guide_pdf,
        name="loading_guide_pdf",
    ),
    path("loads/<int:load_id>/loading-brief/", loading_brief, name="loading_brief"),
    path(
        "loads/<int:load_id>/loading-brief/pictures/",
        save_brief_pictures,
        name="save_brief_pictures",
    ),
    path(
        "loads/<int:load_id>/trailer/", views.set_load_trailer, name="set_load_trailer"
    ),
    path(
        "loads/<int:load_id>/visualization-defaults/",
        views.update_load_visualization_defaults,
        name="update_load_visualization_defaults",
    ),
    path(
        "loads/<int:load_id>/items/<int:shed_id>/toggle-clamps/",
        views.toggle_item_clamps,
        name="toggle_item_clamps",
    ),
    path(
        "sheds/<int:shed_id>/height/",
        views.update_shed_height_override,
        name="update_shed_height_override",
    ),
    path(
        "shed-height-profiles/update/",
        views.update_shed_height_profile,
        name="update_shed_height_profile",
    ),
    path(
        "shed-height-alert-settings/update/",
        views.update_height_alert_settings,
        name="update_height_alert_settings",
    ),
    path(
        "loads/<int:load_id>/dates/", views.update_load_dates, name="update_load_dates"
    ),
    path(
        "loads/<int:load_id>/driver/",
        views.update_load_driver,
        name="update_load_driver",
    ),
    path(
        "loads/<int:load_id>/mark-ordered/",
        views.mark_load_ordered,
        name="mark_load_ordered",
    ),
    path(
        "loads/<int:load_id>/ordered-email/",
        load_ordered_email,
        name="load_ordered_email",
    ),
    path(
        "loads/<int:load_id>/advance-lane/",
        views.advance_load_logistics_lane,
        name="advance_load_logistics_lane",
    ),
    path("assign/<int:shed_id>/<str:deck>/", views.reassign_shed, name="reassign_shed"),
    path(
        "loads/<int:load_id>/items/<int:shed_id>/move/",
        views.move_load_shed,
        name="move_load_shed",
    ),
]
