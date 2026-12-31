from django.db import transaction
from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.similar_photos.serializers import (
    NextPairQuerySerializer,
    NextSimilarPhotoPairSerializer,
    PhotoSimilarityReviewResultSerializer,
    PhotoSimilarityReviewSerializer,
    SimilarPhotoSerializer,
)
from ajapaik.ajapaik.models import ImageSimilarity, Photo
from ajapaik.ajapaik_similar_photos.services import (
    get_next_similarity_to_review,
    get_similar_photos,
    review_photo_similarity,
)


class PhotoSimilarPhotoListView(V2APIMixin, ListAPIView):
    """Photos similar to or duplicates of a photo; pairs marked different are left out."""

    permission_classes = [AllowAny]
    serializer_class = SimilarPhotoSerializer
    pagination_class = LimitOffsetPagination

    def get_queryset(self) -> QuerySet[ImageSimilarity]:
        photo = Photo.objects.filter(pk=self.kwargs["photo_id"]).first()
        if photo is None:
            raise NotFound
        return get_similar_photos(photo)


class NextSimilarPhotoPairView(V2APIMixin, APIView):
    """An unconfirmed pair of possibly similar photos that the current user has not reviewed; null when none."""

    @extend_schema(parameters=[NextPairQuerySerializer], responses=NextSimilarPhotoPairSerializer)
    def get(self, request: Request) -> Response:
        query = NextPairQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        pair = get_next_similarity_to_review(request.user.profile, query.validated_data["photo"])
        return Response(NextSimilarPhotoPairSerializer({"pair": pair}).data)


class PhotoSimilarityReviewView(V2APIMixin, APIView):
    """Mark photos as different, similar or duplicates of each other; a user earns points once per pair."""

    @extend_schema(request=PhotoSimilarityReviewSerializer, responses={201: PhotoSimilarityReviewResultSerializer})
    def post(self, request: Request) -> Response:
        serializer = PhotoSimilarityReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            points = review_photo_similarity(
                request.user.profile, serializer.validated_data["photo_ids"], serializer.to_similarity_type()
            )
        return Response(PhotoSimilarityReviewResultSerializer({"points": points}).data, status=status.HTTP_201_CREATED)
