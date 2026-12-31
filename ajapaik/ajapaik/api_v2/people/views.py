from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.request import Request
from rest_framework.response import Response

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.people.serializers import (
    NewPersonSerializer,
    PersonDetailSerializer,
    PersonSearchQuerySerializer,
)
from ajapaik.ajapaik.models import Album
from ajapaik.ajapaik_face_recognition.services import create_person, search_people


class PersonListView(V2APIMixin, ListAPIView):
    """People who can be tagged on faces, by name. Registered users may search and add people."""

    serializer_class = PersonDetailSerializer
    pagination_class = LimitOffsetPagination

    def get_queryset(self) -> QuerySet[Album]:
        query = PersonSearchQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        return search_people(query.validated_data["search"]).order_by("name", "id")

    @extend_schema(operation_id="people_list", parameters=[PersonSearchQuerySerializer])
    def get(self, request: Request) -> Response:
        return super().get(request)

    @extend_schema(request=NewPersonSerializer, responses={201: PersonDetailSerializer})
    def post(self, request: Request) -> Response:
        serializer = NewPersonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        person = create_person(request.user.profile, serializer.to_new_person())
        return Response(PersonDetailSerializer(person).data, status=status.HTTP_201_CREATED)
