from django.urls import path

from apps.gamification import views

app_name = "gamification"

urlpatterns = [
    path("", views.quests_view, name="quests"),
    path("shop/", views.shop_view, name="shop"),
    path("shop/buy/", views.buy_premium_view, name="buy_premium"),
]
