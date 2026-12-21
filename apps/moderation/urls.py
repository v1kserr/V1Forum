from django.urls import path

from apps.moderation import views

app_name = "moderation"

urlpatterns = [
    path("", views.panel_dashboard_view, name="panel"),
    path("report/", views.submit_report_view, name="submit_report"),
    path("reports/<int:report_id>/resolve/", views.resolve_report_view, name="resolve_report"),
    path("users/<int:user_id>/ban/", views.toggle_ban_view, name="toggle_ban"),
    path("users/<int:user_id>/mute/", views.mute_user_view, name="mute_user"),
    path("users/<int:user_id>/role/", views.change_role_view, name="change_role"),
    path("users/<int:user_id>/coins/", views.grant_coins_view, name="grant_coins"),
    path("users/<int:user_id>/premium/", views.grant_premium_view, name="grant_premium"),
    path("posts/<int:post_id>/toggle/", views.toggle_post_hidden_view, name="toggle_post"),
    path("posts/<int:post_id>/pin/", views.toggle_post_pinned_view, name="toggle_post_pin"),
    path("posts/<int:post_id>/creator/", views.toggle_post_creator_view, name="toggle_post_creator"),
    path("pages/<slug:slug>/edit/", views.edit_site_page_view, name="edit_site_page"),
    path("comments/<int:comment_id>/toggle/", views.toggle_comment_hidden_view, name="toggle_comment"),
    path("chat/<int:msg_id>/delete/", views.delete_chat_message_view, name="delete_chat"),
    path("quests/create/", views.create_quest_view, name="create_quest"),
    path("quests/<int:quest_id>/toggle/", views.toggle_quest_view, name="toggle_quest"),
    path("spam-rules/create/", views.create_spam_rule_view, name="create_spam_rule"),
    path("spam-rules/<int:rule_id>/toggle/", views.toggle_spam_rule_view, name="toggle_spam_rule"),
    path("banner/", views.manage_banner_view, name="manage_banner"),
]
