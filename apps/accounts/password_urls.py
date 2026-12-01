"""The account's password change (CORE.28) and the customer reset (CORE.33), mounted at
/account/password/ without a prefix."""

from django.urls import path

from . import password_reset_views, password_views

app_name = "password"

urlpatterns = [
    path("change/", password_views.change, name="change"),
    path("reset/", password_reset_views.reset, name="reset"),
    path("reset/sent/", password_reset_views.reset_sent, name="reset_sent"),
    path("reset/set/", password_reset_views.reset_set, name="reset_set"),
    # The emailed link: its path must equal `password_reset.RESET_LINK_PATH`.
    path("reset/<str:token>/", password_reset_views.reset_link, name="reset_link"),
]
