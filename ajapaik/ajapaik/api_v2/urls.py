from django.urls import path, re_path
from drf_spectacular.views import SpectacularAPIView
from rest_framework.permissions import IsAdminUser

from ajapaik.ajapaik.api_v2.albums.views import AlbumListView
from ajapaik.ajapaik.api_v2.auth.views import (
    LoginView,
    LogoutView,
    MeView,
    MySettingsView,
    PasswordResetView,
    RegistrationView,
)
from ajapaik.ajapaik.api_v2.base import V2SessionAuthentication, v2_not_found
from ajapaik.ajapaik.api_v2.comments.views import (
    CommentDetailView,
    CommentReactionView,
    PhotoCommentListView,
)
from ajapaik.ajapaik.api_v2.csv_import.views import CsvImportView
from ajapaik.ajapaik.api_v2.curator.views import (
    CuratorSearchView,
    CuratorUploadView,
    MyAlbumDetailView,
    MyAlbumListView,
    MyImportListView,
    ParentAlbumCandidateListView,
    SelectableAlbumListView,
)
from ajapaik.ajapaik.api_v2.datings.views import DatingConfirmationView, PhotoDatingListView
from ajapaik.ajapaik.api_v2.geotags.views import PhotoGeotagConfirmationView, PhotoGeotagListView
from ajapaik.ajapaik.api_v2.leaderboard.views import AlbumLeaderboardView, LeaderboardView
from ajapaik.ajapaik.api_v2.photos.views import (
    GalleryView,
    PhotoDetailView,
    PhotoLikeView,
    PhotoRephotoListView,
)

app_name = "api_v2"

urlpatterns = [
    path(
        "schema/",
        SpectacularAPIView.as_view(
            authentication_classes=[V2SessionAuthentication],
            permission_classes=[IsAdminUser],
        ),
        name="schema",
    ),
    path("me/", MeView.as_view(), name="me"),
    path("me/settings/", MySettingsView.as_view(), name="my_settings"),
    path("auth/login/", LoginView.as_view(), name="auth_login"),
    path("auth/logout/", LogoutView.as_view(), name="auth_logout"),
    path("auth/registrations/", RegistrationView.as_view(), name="auth_registrations"),
    path("auth/password-resets/", PasswordResetView.as_view(), name="auth_password_resets"),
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
    path("photos/", GalleryView.as_view(), name="gallery"),
    path("albums/", AlbumListView.as_view(), name="albums"),
    path(
        "albums/<int:album_id>/leaderboard/",
        AlbumLeaderboardView.as_view(),
        name="album_leaderboard",
    ),
    path("leaderboard/", LeaderboardView.as_view(), name="leaderboard"),
    path("photos/<int:photo_id>/", PhotoDetailView.as_view(), name="photo_detail"),
    path("photos/<int:photo_id>/like/", PhotoLikeView.as_view(), name="photo_like"),
    path(
        "photos/<int:photo_id>/rephotos/",
        PhotoRephotoListView.as_view(),
        name="photo_rephotos",
    ),
    path(
        "photos/<int:photo_id>/datings/",
        PhotoDatingListView.as_view(),
        name="photo_datings",
    ),
    path(
        "datings/<int:dating_id>/confirmations/",
        DatingConfirmationView.as_view(),
        name="dating_confirmations",
    ),
    path(
        "photos/<int:photo_id>/geotags/",
        PhotoGeotagListView.as_view(),
        name="photo_geotags",
    ),
    path(
        "photos/<int:photo_id>/geotag-confirmations/",
        PhotoGeotagConfirmationView.as_view(),
        name="photo_geotag_confirmations",
    ),
    path(
        "photos/<int:photo_id>/comments/",
        PhotoCommentListView.as_view(),
        name="photo_comments",
    ),
    path("comments/<int:comment_id>/", CommentDetailView.as_view(), name="comment_detail"),
    path(
        "comments/<int:comment_id>/reaction/",
        CommentReactionView.as_view(),
        name="comment_reaction",
    ),
    # Must stay last: unknown /api/v2/ paths get a JSON 404 instead of the HTML page.
    re_path(r"^.*$", v2_not_found),
]
