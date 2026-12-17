from django.urls import path

from apps.blog import views

app_name = "blog"

urlpatterns = [
    path("", views.post_list_view, name="list"),
    path("new/", views.post_create_view, name="create"),
    path("comment/<int:comment_id>/edit/", views.comment_edit_view, name="comment_edit"),
    path("comment/<int:comment_id>/delete/", views.comment_delete_view, name="comment_delete"),
    path("<slug:slug>/", views.post_detail_view, name="detail"),
    path("<slug:slug>/edit/", views.post_edit_view, name="edit"),
    path("<slug:slug>/delete/", views.post_delete_view, name="delete"),
    path("<slug:slug>/like/", views.post_like_toggle_api, name="like"),
    path("<slug:slug>/bookmark/", views.post_bookmark_toggle_api, name="bookmark"),
    path("<slug:slug>/poll/vote/", views.poll_vote_view, name="poll_vote"),
    path("<slug:slug>/comment/", views.comment_create_view, name="comment"),
    path("<slug:slug>/comment/<int:comment_id>/solution/", views.comment_solution_view, name="comment_solution"),
]
