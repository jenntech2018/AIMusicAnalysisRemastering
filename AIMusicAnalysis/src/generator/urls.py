# generator/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path("", views.dashboard_view, name="dashboard"),
    path("track/<int:track_id>/", views.track_detail, name="track_detail"),
    path("rankings/", views.rankings_page, name="rankings"),
    path("api/rankings/", views.rankings_data, name="rankings_data"),
]
