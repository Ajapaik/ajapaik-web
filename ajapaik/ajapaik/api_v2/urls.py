from django.urls import path, re_path
from drf_spectacular.views import SpectacularAPIView
from rest_framework.permissions import IsAdminUser

from ajapaik.ajapaik.api_v2.albums.views import AlbumDetailView, AlbumListView, AlbumPhotoAdditionView
from ajapaik.ajapaik.api_v2.annotations.views import (
    FaceAnnotationDetailView,
    FaceAnnotationFeedbackView,
    ObjectAnnotationDetailView,
    ObjectAnnotationFeedbackView,
    PhotoAnnotationsView,
    PhotoFaceAnnotationListView,
    PhotoObjectAnnotationListView,
)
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
from ajapaik.ajapaik.api_v2.geotagging.views import (
    NextPhotoToGeotagView,
    PhotoDifficultyFeedbackView,
    PhotoGeotaggingSkipView,
    PhotoGeotaggingStateView,
)
from ajapaik.ajapaik.api_v2.geotags.views import PhotoGeotagConfirmationView, PhotoGeotagListView
from ajapaik.ajapaik.api_v2.leaderboard.views import AlbumLeaderboardView, LeaderboardView
from ajapaik.ajapaik.api_v2.people.views import PersonListView
from ajapaik.ajapaik.api_v2.photo_map.views import MapPhotoListView
from ajapaik.ajapaik.api_v2.photo_selection.views import PhotoSelectionPhotoListView, PhotoSelectionView
from ajapaik.ajapaik.api_v2.photo_suggestions.views import PhotoCategoriesView, PhotoTransformationsView
from ajapaik.ajapaik.api_v2.photos.views import (
    GalleryView,
    PhotoDetailView,
    PhotoLikeView,
    PhotoRephotoListView,
)
from ajapaik.ajapaik.api_v2.similar_photos.views import (
    NextSimilarPhotoPairView,
    PhotoSimilarityReviewView,
    PhotoSimilarPhotoListView,
)
from ajapaik.ajapaik.api_v2.statistics.views import GeneralStatisticsView
from ajapaik.ajapaik.api_v2.users.views import UserProfileView
from ajapaik.ajapaik.api_v2.videos.views import VideoDetailView, VideoStillView
from ajapaik.ajapaik.api_v2.transcriptions.views import PhotoTranscriptionListView, TranscriptionConfirmationView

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
    path("me/photo-selection/", PhotoSelectionView.as_view(), name="my_photo_selection"),
    path(
        "me/photo-selection/photos/",
        PhotoSelectionPhotoListView.as_view(),
        name="my_photo_selection_photos",
    ),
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
    path("map/photos/", MapPhotoListView.as_view(), name="map_photos"),
    path("statistics/", GeneralStatisticsView.as_view(), name="statistics"),
    path("albums/", AlbumListView.as_view(), name="albums"),
    path("albums/<int:album_id>/", AlbumDetailView.as_view(), name="album_detail"),
    path("album-photo-additions/", AlbumPhotoAdditionView.as_view(), name="album_photo_additions"),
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
    path("geotagging/next-photo/", NextPhotoToGeotagView.as_view(), name="geotagging_next_photo"),
    path(
        "photos/<int:photo_id>/geotagging/",
        PhotoGeotaggingStateView.as_view(),
        name="photo_geotagging",
    ),
    path(
        "photos/<int:photo_id>/geotagging-skips/",
        PhotoGeotaggingSkipView.as_view(),
        name="photo_geotagging_skips",
    ),
    path(
        "photos/<int:photo_id>/difficulty-feedback/",
        PhotoDifficultyFeedbackView.as_view(),
        name="photo_difficulty_feedback",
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
    path(
        "photos/<int:photo_id>/annotations/",
        PhotoAnnotationsView.as_view(),
        name="photo_annotations",
    ),
    path(
        "photos/<int:photo_id>/face-annotations/",
        PhotoFaceAnnotationListView.as_view(),
        name="photo_face_annotations",
    ),
    path(
        "face-annotations/<int:annotation_id>/",
        FaceAnnotationDetailView.as_view(),
        name="face_annotation_detail",
    ),
    path(
        "face-annotations/<int:annotation_id>/feedback/",
        FaceAnnotationFeedbackView.as_view(),
        name="face_annotation_feedback",
    ),
    path(
        "photos/<int:photo_id>/object-annotations/",
        PhotoObjectAnnotationListView.as_view(),
        name="photo_object_annotations",
    ),
    path(
        "object-annotations/<int:annotation_id>/",
        ObjectAnnotationDetailView.as_view(),
        name="object_annotation_detail",
    ),
    path(
        "object-annotations/<int:annotation_id>/feedback/",
        ObjectAnnotationFeedbackView.as_view(),
        name="object_annotation_feedback",
    ),
    path("people/", PersonListView.as_view(), name="people"),
    path("users/<int:user_id>/", UserProfileView.as_view(), name="user_profile"),
    path(
        "photos/<int:photo_id>/similar-photos/",
        PhotoSimilarPhotoListView.as_view(),
        name="photo_similar_photos",
    ),
    path("similar-photo-pairs/next/", NextSimilarPhotoPairView.as_view(), name="similar_photo_pairs_next"),
    path("photo-similarities/", PhotoSimilarityReviewView.as_view(), name="photo_similarities"),
    path("videos/<int:video_id>/", VideoDetailView.as_view(), name="video_detail"),
    path("videos/<int:video_id>/stills/", VideoStillView.as_view(), name="video_stills"),
    path(
        "photos/<int:photo_id>/transcriptions/",
        PhotoTranscriptionListView.as_view(),
        name="photo_transcriptions",
    ),
    path(
        "transcriptions/<int:transcription_id>/confirmations/",
        TranscriptionConfirmationView.as_view(),
        name="transcription_confirmations",
    ),
    path(
        "photos/<int:photo_id>/categories/",
        PhotoCategoriesView.as_view(),
        name="photo_categories",
    ),
    path(
        "photos/<int:photo_id>/transformations/",
        PhotoTransformationsView.as_view(),
        name="photo_transformations",
    ),
    # Must stay last: unknown /api/v2/ paths get a JSON 404 instead of the HTML page.
    re_path(r"^.*$", v2_not_found),
]
