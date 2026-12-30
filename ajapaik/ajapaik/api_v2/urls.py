from django.urls import path
from drf_spectacular.views import SpectacularAPIView
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAdminUser

from ajapaik.ajapaik.api_v2.csv_import import CsvImportView
from ajapaik.ajapaik.api_v2.curator import (
    CuratorSearchView,
    CuratorUploadView,
    MyAlbumDetailView,
    MyAlbumListView,
    MyImportListView,
    ParentAlbumCandidateListView,
    SelectableAlbumListView,
)

app_name = "api_v2"

urlpatterns = [
    path(
        "schema/",
        SpectacularAPIView.as_view(
            authentication_classes=[SessionAuthentication],
            permission_classes=[IsAdminUser],
        ),
        name="schema",
    ),
    path("curator/my-albums/", MyAlbumListView.as_view(), name="curator_my_albums"),
    path(
        "curator/my-albums/<int:album_id>/",
        MyAlbumDetailView.as_view(),
        name="curator_my_album_detail",
    ),
    path("curator/my-imports/", MyImportListView.as_view(), name="curator_my_imports"),
    path(
        "curator/selectable-albums/",
        SelectableAlbumListView.as_view(),
        name="curator_selectable_albums",
    ),
    path(
        "curator/parent-albums/",
        ParentAlbumCandidateListView.as_view(),
        name="curator_parent_albums",
    ),
    path("curator/search/", CuratorSearchView.as_view(), name="curator_search"),
    path("curator/uploads/", CuratorUploadView.as_view(), name="curator_uploads"),
    path("csv-imports/", CsvImportView.as_view(), name="csv_import"),
]
