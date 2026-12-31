"""The self-service activation pages (CORE.19), mounted at /account/activate/ without a prefix."""

from django.urls import path

from . import activation_views

app_name = "account_activation"

urlpatterns = [
    path("", activation_views.request_link, name="request"),
    path("sent/", activation_views.sent, name="sent"),
    path("set/", activation_views.set_password, name="set"),
    # The emailed link: its path must equal `activation.LINK_PATH`.
    path("<str:token>/", activation_views.open_link, name="link"),
]
