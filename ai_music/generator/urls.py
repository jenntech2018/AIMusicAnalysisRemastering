from django.urls import path
from . import views

urlpatterns = [
    path("upload/", views.upload_track, name="upload_track"),
    path("tracks/", views.track_list, name="track_list"),
    path("tracks/<int:track_id>/", views.track_detail, name="track_detail"),
    path("vote/<int:track_id>/", views.vote_track, name="vote_track"),
]