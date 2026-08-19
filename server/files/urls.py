"""URL routing for the files app."""

from django.urls import path

from files.views import (
    FileUploadView,
    FileListView,
    FileDownloadView,
    FileDeleteView,
)

urlpatterns = [
    path("", FileUploadView.as_view(), name="file-upload"),
    path("list/", FileListView.as_view(), name="file-list"),
    path("<int:pk>/download/", FileDownloadView.as_view(), name="file-download"),
    path("<int:pk>/", FileDeleteView.as_view(), name="file-delete"),
]