from django.contrib.auth.views import LogoutView
from django.urls import path

from .views import SignUpView, account_profile

urlpatterns = [
    path("profile/", account_profile, name="account_profile"),
    path("signup", SignUpView.as_view(), name="signup"),
    path("logout", LogoutView.as_view(), name="logout"),
]
