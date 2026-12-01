"""The Google feed route (SEO.3), outside the language prefixes."""

from django.urls import path

from . import feed_views

urlpatterns = [
    path("feeds/google-<slug:language>.xml", feed_views.google_feed, name="google_feed"),
]
