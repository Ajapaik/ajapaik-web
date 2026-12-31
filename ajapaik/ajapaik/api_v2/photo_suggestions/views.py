from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.photo_suggestions.serializers import (
    CategoryChangesSerializer,
    CategorySuggestionResultsSerializer,
    PhotoCategoriesSerializer,
    PhotoTransformationsSerializer,
    TransformationChangesSerializer,
    TransformationSuggestionResultsSerializer,
)
from ajapaik.ajapaik.models import Photo
from ajapaik.ajapaik.photo_suggestion_service import (
    get_photo_categories,
    get_photo_transformations,
    suggest_photo_categories,
    suggest_photo_transformations,
)


def _get_photo(photo_id: int) -> Photo:
    photo = Photo.objects.filter(pk=photo_id).first()
    if photo is None:
        raise NotFound
    return photo


class PhotoCategoriesView(V2APIMixin, APIView):
    """Scene and viewpoint elevation of a photo. PUT records the current user's suggestion."""

    @extend_schema(responses=PhotoCategoriesSerializer)
    def get(self, request: Request, photo_id: int) -> Response:
        return Response(PhotoCategoriesSerializer(get_photo_categories(_get_photo(photo_id), request.user.profile)).data)

    @extend_schema(request=CategoryChangesSerializer, responses=CategorySuggestionResultsSerializer)
    def put(self, request: Request, photo_id: int) -> Response:
        photo = _get_photo(photo_id)
        serializer = CategoryChangesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        results = suggest_photo_categories(request.user.profile, photo, serializer.to_changes())
        return Response(CategorySuggestionResultsSerializer(results).data)


class PhotoTransformationsView(V2APIMixin, APIView):
    """Flip, invert and rotation of a photo's image. PUT records the current user's suggestion.

    The stored image is changed when the majority of users agree, which gives the image a new version.
    """

    @extend_schema(responses=PhotoTransformationsSerializer)
    def get(self, request: Request, photo_id: int) -> Response:
        transformations = get_photo_transformations(_get_photo(photo_id), request.user.profile)
        return Response(PhotoTransformationsSerializer(transformations).data)

    @extend_schema(request=TransformationChangesSerializer, responses=TransformationSuggestionResultsSerializer)
    def put(self, request: Request, photo_id: int) -> Response:
        photo = _get_photo(photo_id)
        serializer = TransformationChangesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        results = suggest_photo_transformations(request.user.profile, photo, serializer.to_changes())
        return Response(TransformationSuggestionResultsSerializer(results).data)
