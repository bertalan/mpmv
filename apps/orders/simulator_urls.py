"""SHP.7: the staff cart simulator route, mounted at `/_shipping/`."""

from django.urls import path

from . import simulator_views

urlpatterns = [
    path("simulate/", simulator_views.simulator_page, name="shipping_simulator"),
]
