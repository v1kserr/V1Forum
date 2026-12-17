from django.urls import path

from apps.gamification import views

app_name = "gamification"

urlpatterns = [
    path("", views.quests_view, name="quests"),
    path("leaderboard/", views.leaderboard_view, name="leaderboard"),
    path("shop/", views.shop_view, name="shop"),
    path("shop/buy/", views.buy_premium_view, name="buy_premium"),
    path("shop/promote/", views.promote_post_view, name="promote_post"),
    path("shop/legend/", views.buy_legend_badge_view, name="buy_legend"),
]
