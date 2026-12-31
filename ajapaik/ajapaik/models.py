import hashlib
import json
import logging
import os
import re
from contextlib import closing
from copy import deepcopy
from datetime import datetime
from functools import cached_property
from io import StringIO
from json import loads
from math import degrees
from typing import Any, Iterable
from urllib.request import urlopen

import numpy
import requests
from PIL import Image, ImageOps
from bulk_update.manager import BulkUpdateManager
from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.gis.db.models import (
    BigIntegerField,
    FloatField,
    ImageField,
    IntegerField,
    Manager,
    ManyToManyField,
    Model,
    PointField,
    PositiveSmallIntegerField,
    SlugField,
    URLField,
)
from django.contrib.gis.geos import Point
from django.contrib.postgres.fields import ArrayField
from django.core.cache import cache
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.files.uploadedfile import InMemoryUploadedFile
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db.models import (
    CASCADE,
    BooleanField,
    CharField,
    Count,
    DateField,
    DateTimeField,
    Exists,
    F,
    FileField,
    ForeignKey,
    Index,
    JSONField,
    Lookup,
    Model,
    OneToOneField,
    OuterRef,
    PositiveIntegerField,
    Q,
    Sum,
    TextField,
    Transform,
)
from django.db.models.fields import Field
from django.db.models.functions import Coalesce
from django.db.models.query import QuerySet
from django.db.models.signals import post_save
from django.template.defaultfilters import slugify
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext as _
from django_comments_xtd.models import DISLIKEDIT_FLAG, LIKEDIT_FLAG, XtdComment
from geopy.distance import great_circle
from haystack import connections
from pandas import DataFrame, Series
from sklearn.cluster import DBSCAN
from sorl.thumbnail import delete, get_thumbnail

from ajapaik.ajapaik.iiif_utils import calculate_contained_size
from ajapaik.ajapaik.phash import phash
from ajapaik.ajapaik_comments.utils import convert_raw_urls_to_markdown
from ajapaik.utils import angle_diff, average_angle

logger = logging.getLogger(__name__)


# Implement count estimate as custom function per
# https://wiki.postgresql.org/wiki/Count_estimate
# https://stackoverflow.com/questions/41467751/how-to-override-queryset-count-method-in-djangos-admin-list


class EstimatedCountQuerySet(QuerySet):
    # Get count from cache if it is available
    def cached_count(self, query):
        key = "query:" + str(hashlib.md5(query.encode()).hexdigest())
        cached_count = cache.get(key, 0)

        # not in cache or small then query exact value
        if cached_count < 100000:
            real_count = self.query.get_count(using=self.db)

            # if real_count is big then update it to cache
            if real_count > 100000:
                cache.set(key, real_count, 300)
            return real_count

        return cached_count

    def estimated_count(self):
        estimated_count = 0

        # Check that we are using Postgres
        postgres_engines = ("postgis", "postgresql", "django_postgrespool")
        engine = settings.DATABASES[self.db]["ENGINE"].split(".")[-1]
        is_postgres = engine.startswith(postgres_engines)

        # Get estimated count
        if is_postgres:
            explain = self.only("pk").explain()
            m = re.match(r".*? rows=(\d+)", explain)
            if m:
                estimated_count = int(m[1])

        # If return exact count for small result numbers
        if estimated_count < 100000:
            return self.query.get_count(using=self.db)
        else:
            return estimated_count


class EstimatedCountManager(Manager):
    """
    Custom db manager
    """

    def get_queryset(self):
        return EstimatedCountQuerySet(self.model)


# For doing multicolumn bitmap index queries
#
# Input
# object.filter(LeftField__bool=True)
#
# Output
# SELECT * FROM foo WHERE CAST(LeftField AS bool) = CAST(RightField AS bool);


class BooleanValue(Transform):
    lookup_name = "bool"
    bilateral = True

    def as_sql(self, compiler, connection):
        sql, params = compiler.compile(self.lhs)
        sql = f"CAST({sql} AS BOOL)"
        return sql, params


Field.register_lookup(BooleanValue)


# For filtering empty user first and last name, actually, can be done with ~Q, but this is prettier?
class NotEqual(Lookup):
    lookup_name = "ne"

    def __init__(self, lhs, rhs):
        super().__init__(lhs, rhs)

    def as_sql(self, qn, connection):
        lhs, lhs_params = self.process_lhs(qn, connection)
        rhs, rhs_params = self.process_rhs(qn, connection)
        params = lhs_params + rhs_params
        return "%s <> %s" % (lhs, rhs), params


Field.register_lookup(NotEqual)


def _calc_trustworthiness(user_id):
    user_unique_latest_geotags = (
        GeoTag.objects.filter(user=user_id, origin=GeoTag.GAME)
        .distinct("photo_id")
        .order_by("photo_id", "-created")
    )
    total_tries = user_unique_latest_geotags.count()
    correct_tries = user_unique_latest_geotags.filter(is_correct=True).count()

    if not correct_tries:
        return 0.001

    trust = (
            float(1 - 0.9 ** float(correct_tries))
            * float(correct_tries)
            / float(total_tries)
    )
    trust = max(trust, 0.01)

    return trust


def _make_fullscreen(photo):
    return {
        "url": reverse("image_full", args=(photo.pk, photo.get_pseudo_slug)),
        "size": [photo.width, photo.height],
    }


# TODO: Somehow this fires from Sift too...also, it fires at least 3 times on user registration, wasteful
def _user_post_save(sender, instance, **kwargs):
    profile = Profile.objects.get_or_create(user=instance)
    if profile and profile[0].user.first_name and profile[0].user.last_name:
        profile[0].first_name = profile[0].user.first_name
        profile[0].last_name = profile[0].user.last_name
        profile[0].save()


post_save.connect(_user_post_save, sender=User)


# Pretty much unused
class Area(Model):
    name = CharField(max_length=255)
    lat = FloatField(null=True)
    lon = FloatField(null=True)

    class Meta:
        db_table = "project_area"
        app_label = "ajapaik"

    def __str__(self):
        return self.name


class AlbumPhoto(Model):
    CURATED, RECURATED, MANUAL, STILL, UPLOADED, FACE_TAGGED, COLLECTION = range(7)
    TYPE_CHOICES = (
        (CURATED, "Curated"),
        (RECURATED, "Re-curated"),
        (MANUAL, "Manual"),
        (STILL, "Still"),
        (UPLOADED, "Uploaded"),
        (FACE_TAGGED, "Face tagged"),
        (COLLECTION, "Collection"),
    )

    album = ForeignKey("Album", on_delete=CASCADE)
    photo = ForeignKey("Photo", related_name="albumphoto", on_delete=CASCADE)
    profile = ForeignKey(
        "Profile",
        blank=True,
        null=True,
        related_name="album_photo_links",
        on_delete=CASCADE,
    )
    type = PositiveSmallIntegerField(
        choices=TYPE_CHOICES, default=MANUAL, db_index=True
    )
    created = DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "project_albumphoto"

        # FIXME: May be causing bugs elsewhere
        # ordering = ['-created']

    def __str__(self):
        if self.profile:
            profile_name = self.profile.get_display_name
            return f"{self.album_id} - {self.photo_id} - {self.TYPE_CHOICES[self.type][1]} - {profile_name}"

        return f"{self.album_id} - {self.photo_id} - {self.TYPE_CHOICES[self.type][1]}"

    def delete(self, *args, **kwargs):
        if self.album.atype == Album.CURATED:
            self.photo.area = None
            self.photo.light_save()

        super().delete()


class Album(Model):
    CURATED, FAVORITES, AUTO, PERSON, COLLECTION = range(5)
    TYPE_CHOICES = (
        (CURATED, "Curated"),
        (FAVORITES, "Favorites"),
        (AUTO, "Auto"),
        (PERSON, "Person"),
        (COLLECTION, "Collection"),
    )

    FEMALE, MALE = range(2)
    GENDER_CHOICES = ((MALE, _("Male")), (FEMALE, _("Female")))

    name = CharField(_("Name"), max_length=255, db_index=True)
    slug = SlugField(null=True, blank=True, max_length=255)
    description = TextField(_("Description"), null=True, blank=True, max_length=2047)
    subalbum_of = ForeignKey(
        "self", blank=True, null=True, related_name="subalbums", on_delete=CASCADE
    )
    atype = PositiveSmallIntegerField(choices=TYPE_CHOICES)
    profile = ForeignKey(
        "Profile", related_name="albums", blank=True, null=True, on_delete=CASCADE
    )
    is_public = BooleanField(_("Is public"), default=True)
    open = BooleanField(_("Is open"), default=False)
    ordered = BooleanField(default=False)
    photos = ManyToManyField("Photo", through="AlbumPhoto", related_name="albums")
    videos = ManyToManyField("Video", related_name="albums", blank=True)
    # Why do albums have coordinates anyway?
    lat = FloatField(null=True, blank=True, db_index=True)
    lon = FloatField(null=True, blank=True, db_index=True)
    geography = PointField(
        srid=4326, null=True, blank=True, geography=True, spatial_index=True
    )
    cover_photo = ForeignKey("Photo", null=True, blank=True, on_delete=CASCADE)
    cover_photo_flipped = BooleanField(default=False)
    photo_count_with_subalbums = IntegerField(default=0)
    rephoto_count_with_subalbums = IntegerField(default=0)
    geotagged_photo_count_with_subalbums = IntegerField(default=0)
    comments_count_with_subalbums = IntegerField(default=0)
    is_film_still_album = BooleanField(default=False)
    date_of_birth = DateField(blank=True, null=True)
    gender = PositiveSmallIntegerField(
        _("Gender"), choices=GENDER_CHOICES, blank=True, null=True
    )
    is_public_figure = BooleanField(default=False)
    wikidata_qid = CharField(
        _("Wikidata identifier"), max_length=255, blank=True, null=True
    )
    face_encodings = TextField(blank=True, null=True)
    created = DateTimeField(auto_now_add=True, db_index=True)
    modified = DateTimeField(auto_now=True)
    similar_photo_count_with_subalbums = IntegerField(default=0)
    confirmed_similar_photo_count_with_subalbums = IntegerField(default=0)
    source = ForeignKey("Source", null=True, blank=True, on_delete=CASCADE)
    name_original_language = CharField(
        _("Name original language"), max_length=255, blank=True, null=True
    )
    muis_person_ids = ArrayField(
        IntegerField(blank=True), default=list, null=True, blank=True
    )

    original_lat = None
    original_lon = None

    as_json = None

    class Meta:
        db_table = "project_album"

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        # Snapshot original coordinate values without triggering any ORM lookups or descriptors.
        instance.original_lat = (
            instance.__dict__.get("lat") if "lat" in field_names else None
        )
        instance.original_lon = (
            instance.__dict__.get("lon") if "lon" in field_names else None
        )
        return instance

    def __str__(self):
        if self.as_json:
            return json.dumps({"name": self.name, "gender": self.gender})

        if self.atype == Album.PERSON and self.date_of_birth:
            return f"{self.name} ({_('b.')} {self.date_of_birth!s})"

        return self.name

    def get_absolute_url(self):
        return f"{reverse('frontpage')}?album={self.id}"

    def save(self, *args, update_fields=None, force_insert=False, **kwargs):
        # We should not have such complex logic in save methods, because currently we perform save multiple times
        # which results in objects.create not working, since we can only save with `force_insert=True` only once
        # but our complicated save method calls it multiple times.
        if not self.id or force_insert:
            super().save(
                *args, update_fields=update_fields, force_insert=force_insert, **kwargs
            )

        elif update_fields:
            super().save(*args, update_fields=update_fields, **kwargs)
            return

        self.set_calculated_fields()
        if not self.cover_photo and self.photo_count_with_subalbums > 0:
            random_photo = self.photos.order_by("?").first()
            self.cover_photo = random_photo
            if random_photo and random_photo.flip:
                self.cover_photo_flipped = random_photo.flip

        if not self.lat and not self.lon:
            random_photo_with_location = (
                self.get_geotagged_historic_photo_queryset_with_subalbums().first()
            )
            if random_photo_with_location:
                self.lat = random_photo_with_location.lat
                self.lon = random_photo_with_location.lon

        if (
                self.lat
                and self.lon
                and self.lat != self.original_lat
                and self.lon != self.original_lon
        ):
            self.geography = Point(x=float(self.lon), y=float(self.lat), srid=4326)

        self.original_lat = self.lat
        self.original_lon = self.lon
        super().save(*args, **kwargs)

        if self.subalbum_of:
            self.subalbum_of.save()
        connections["default"].get_unified_index().get_index(Album).update_object(self)

    def get_historic_photos_queryset_with_subalbums(self):
        sa_ids = [self.id] + list(
            self.subalbums.filter(atype__in=[Album.CURATED, Album.PERSON]).values_list(
                "id", flat=True
            )
        )
        return Photo.objects.filter(
            rephoto_of__isnull=True,
            albumphoto__album_id__in=sa_ids,
        ).distinct("id")

    def get_geotagged_historic_photo_queryset_with_subalbums(self):
        return self.get_historic_photos_queryset_with_subalbums().filter(
            lat__isnull=False, lon__isnull=False
        )

    def get_rephotos_queryset_with_subalbums(self):
        historic_photos = self.get_historic_photos_queryset_with_subalbums().filter(
            id=OuterRef("rephoto_of_id")
        )
        return Photo.objects.filter(rephoto_of__isnull=False).filter(
            Exists(historic_photos)
        )

    # All photos = historical photos + rephotos
    def get_all_photos_queryset_with_subalbums(self):
        sa_ids = [self.id] + list(
            self.subalbums.filter(atype__in=[Album.CURATED, Album.PERSON]).values_list(
                "id", flat=True
            )
        )
        historic_ids = Photo.objects.filter(
            rephoto_of__isnull=True,
            albumphoto__album_id__in=sa_ids,
        ).values_list("id", flat=True)
        rephoto_ids = Photo.objects.filter(
            rephoto_of__isnull=False,
            rephoto_of__in=historic_ids,
        ).values_list("id", flat=True)
        all_ids = historic_ids.union(rephoto_ids)
        return Photo.objects.filter(id__in=all_ids)

    def get_comment_count_with_subalbums(self):
        historic = (
            self.get_historic_photos_queryset_with_subalbums()
            .filter(Q(comment_count__gt=0) | Q(first_rephoto__isnull=False))
            .values("pk")
        )  # subquery of IDs
        historic_sum = Photo.objects.filter(
            pk__in=historic,
            comment_count__gt=0,
        ).aggregate(total=Coalesce(Sum("comment_count"), 0))["total"]
        rephoto_sum = Photo.objects.filter(
            comment_count__gt=0,
            rephoto_of__isnull=False,
            rephoto_of_id__in=historic,
        ).aggregate(total=Coalesce(Sum("comment_count"), 0))["total"]
        return historic_sum + rephoto_sum

    def get_confirmed_similar_photo_count_with_subalbums(self):
        qs = self.get_all_photos_queryset_with_subalbums()
        photo_ids = qs.values_list("pk", flat=True)
        count = (
            ImageSimilarity.objects.filter(from_photo__in=photo_ids, confirmed=True)
            .only("pk")
            .distinct("pk")
            .count()
        )
        return count

    def get_similar_photo_count_with_subalbums(self):
        qs = self.get_all_photos_queryset_with_subalbums()
        photo_ids = qs.values_list("pk", flat=True)
        count = (
            ImageSimilarity.objects.filter(from_photo__in=photo_ids)
            .only("pk")
            .distinct("pk")
            .count()
        )
        return count

    def set_calculated_fields_new(self):
        self.photo_count_with_subalbums = (
            self.get_historic_photos_queryset_with_subalbums().order_by().count()
        )
        self.geotagged_photo_count_with_subalbums = (
            self.get_geotagged_historic_photo_queryset_with_subalbums()
            .order_by()
            .count()
        )
        self.rephoto_count_with_subalbums = (
            self.get_rephotos_queryset_with_subalbums().order_by().count()
        )
        self.comments_count_with_subalbums = self.get_comment_count_with_subalbums()
        self.confirmed_similar_photo_count_with_subalbums = (
            self.get_confirmed_similar_photo_count_with_subalbums()
        )
        self.similar_photo_count_with_subalbums = (
            self.get_similar_photo_count_with_subalbums()
        )

    def set_calculated_fields(self):
        historic_photo_qs = self.get_historic_photos_queryset_with_subalbums()
        # Avoid building a list just to count
        self.photo_count_with_subalbums = historic_photo_qs.count()
        self.geotagged_photo_count_with_subalbums = historic_photo_qs.filter(
            lat__isnull=False, lon__isnull=False
        ).count()
        # Materialize historic IDs once
        historic_ids = list(historic_photo_qs.values_list("id", flat=True))
        # Materialize rephoto IDs in one go (no Python loop over dicts)
        rephoto_ids = list(
            Photo.objects.filter(rephoto_of__in=historic_ids).values_list(
                "id", flat=True
            )
        )
        all_ids = historic_ids + rephoto_ids
        self.rephoto_count_with_subalbums = len(rephoto_ids)
        self.comments_count_with_subalbums = Photo.objects.filter(
            id__in=all_ids, comment_count__gt=0
        ).aggregate(total=Coalesce(Sum("comment_count"), 0))["total"]
        # Similar photos: total + confirmed in one query
        sim_aggs = ImageSimilarity.objects.filter(from_photo__in=all_ids).aggregate(
            total=Count("pk", distinct=True),
            confirmed=Count("pk", filter=Q(confirmed=True), distinct=True),
        )
        self.similar_photo_count_with_subalbums = sim_aggs["total"]
        self.confirmed_similar_photo_count_with_subalbums = sim_aggs["confirmed"]

    def light_save(self, *args, **kwargs):
        super().save(*args, **kwargs)

    @classmethod
    def sync_parent_calculated_fields_for(cls, albums: Iterable["Album"]) -> None:
        parent_ids = {
            album.subalbum_of_id
            for album in albums
            if album.subalbum_of_id is not None
        }
        for parent in cls.objects.filter(pk__in=parent_ids):
            parent.set_calculated_fields()
            parent.light_save()

    def fill_untranslated_fields(self):
        # Find filled field to base translation off
        translation_source = None
        original_languages = []
        for each in settings.TARTUNLP_LANGUAGES:
            key = f"name_{each}"
            if getattr(self, key):
                translation_source = key
                original_languages.append(each)
        self.name_original_language = ",".join(original_languages)
        if translation_source:
            translation_done = False
            for each in settings.TARTUNLP_LANGUAGES:
                key = f"name_{each}"
                current_value = getattr(self, key)
                if not current_value:
                    headers = {
                        "Content-Type": "application/json",
                        "x-api-key": "public",
                        "application": "ajapaik",
                    }
                    _json = {"text": getattr(self, translation_source), "tgt": each}
                    response = requests.post(
                        settings.TARTUNLP_API_URL, headers=headers, json=_json
                    ).json()
                    setattr(self, key, response["result"])
                    translation_done = True

            if translation_done:
                self.light_save()

    @property
    def get_album_type(self):
        if self.is_film_still_album:
            return "Film"
        return Album.TYPE_CHOICES[self.atype][1]


# Ugly hack for takedown notices and parties who regret their past actions
class PhotoManager(EstimatedCountManager):
    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .exclude(source_key__startswith="ERM Fk 2903")
            .exclude(source_key__startswith="TLM F 10198:")
            .exclude(soft_deleted=True)
        )


class Photo(Model):
    objects = PhotoManager()

    @staticmethod
    def photo_ids_from_session(request):
        if "photo_selection" in request.session:
            return list(request.session["photo_selection"])
        return []

    @staticmethod
    def selection_ids_from_session(request):
        if "selection_ids" in request.session:
            return request.session["selection_ids"]
        return []

    # Removed sorl ImageField because of https://github.com/mariocesar/sorl-thumbnail/issues/295
    image = ImageField(
        _("Image"),
        upload_to="uploads",
        blank=True,
        null=True,
        max_length=255,
        height_field="height",
        width_field="width",
    )
    image_unscaled = ImageField(
        upload_to="uploads", blank=True, null=True, max_length=255
    )
    image_no_watermark = ImageField(
        upload_to="uploads", blank=True, null=True, max_length=255
    )
    height = IntegerField(null=True, blank=True)
    width = IntegerField(null=True, blank=True)
    aspect_ratio = FloatField(null=True, blank=True)
    flip = BooleanField(null=True)
    invert = BooleanField(null=True)
    stereo = BooleanField(null=True)
    # In degrees
    rotated = IntegerField(null=True, blank=True)
    date = DateTimeField(null=True, blank=True)
    date_text = CharField(max_length=255, blank=True, null=True)
    title = TextField(_("Title"), null=True, blank=True)
    description = TextField(_("Description"), null=True, blank=True)
    muis_title = TextField(_("MUIS title"), null=True, blank=True)
    muis_comment = TextField(_("MUIS comment"), null=True, blank=True)
    muis_event_description_set_note = TextField(
        _("MUIS event description set note"), null=True, blank=True
    )
    muis_text_on_object = TextField(_("MUIS text on object"), null=True, blank=True)
    muis_legends_and_descriptions = TextField(
        _("MUIS legends and descriptions"), null=True, blank=True
    )
    muis_update_time = DateTimeField(null=True, blank=True)
    author = CharField(_("Author"), null=True, blank=True, max_length=255)
    uploader_is_author = BooleanField(default=False)
    licence = ForeignKey("Licence", null=True, blank=True, on_delete=CASCADE)
    # Basically keywords describing medium
    types = CharField(max_length=255, blank=True, null=True)
    keywords = TextField(null=True, blank=True)
    # Legacy field name, actually profile
    user = ForeignKey(
        "Profile", related_name="photos", blank=True, null=True, on_delete=CASCADE
    )
    # Unused, was set manually for some of the very earliest photos
    level = PositiveSmallIntegerField(default=0)
    suggestion_level = FloatField(default=3)
    lat = FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(-85.05115), MaxValueValidator(85)],
        db_index=True,
    )
    lon = FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
        db_index=True,
    )
    geography = PointField(
        srid=4326, null=True, blank=True, geography=True, spatial_index=True
    )
    # Should effectively lock the location
    bounding_circle_radius = FloatField(null=True, blank=True)
    address = CharField(max_length=255, blank=True, null=True)
    azimuth = FloatField(null=True, blank=True)
    confidence = FloatField(default=0, null=True, blank=True)
    azimuth_confidence = FloatField(default=0, null=True, blank=True)
    source_key = CharField(max_length=100, null=True, blank=True)
    external_id = CharField(max_length=100, null=True, blank=True)
    external_sub_id = CharField(max_length=100, null=True, blank=True)
    source_url = URLField(null=True, blank=True, max_length=1023)
    source = ForeignKey("Source", null=True, blank=True, on_delete=CASCADE)
    device = ForeignKey("Device", null=True, blank=True, on_delete=CASCADE)
    # Useless
    area = ForeignKey(
        "Area", related_name="areas", null=True, blank=True, on_delete=CASCADE
    )
    rephoto_of = ForeignKey(
        "self", blank=True, null=True, related_name="rephotos", on_delete=CASCADE
    )
    first_rephoto = DateTimeField(null=True, blank=True)
    latest_rephoto = DateTimeField(null=True, blank=True)
    rephoto_count = IntegerField(default=0, db_index=True)
    fb_object_id = CharField(max_length=255, null=True, blank=True)
    comment_count = IntegerField(default=0, null=True, blank=True, db_index=True)
    first_comment = DateTimeField(null=True, blank=True)
    latest_comment = DateTimeField(null=True, blank=True)
    view_count = PositiveIntegerField(default=0)
    first_view = DateTimeField(null=True)
    latest_view = DateTimeField(null=True)
    like_count = IntegerField(default=0, db_index=True)
    first_like = DateTimeField(null=True, blank=True)
    latest_like = DateTimeField(null=True, blank=True)
    geotag_count = IntegerField(default=0, db_index=True)
    first_geotag = DateTimeField(null=True, blank=True)
    latest_geotag = DateTimeField(null=True, blank=True)
    dating_count = IntegerField(default=0, db_index=True)
    first_dating = DateTimeField(null=True, blank=True)
    latest_dating = DateTimeField(null=True, blank=True)
    transcription_count = IntegerField(default=0, db_index=True)
    first_transcription = DateTimeField(null=True, blank=True)
    latest_transcription = DateTimeField(null=True, blank=True)
    annotation_count = IntegerField(default=0, db_index=True)
    first_annotation = DateTimeField(null=True, blank=True)
    latest_annotation = DateTimeField(null=True, blank=True)
    created = DateTimeField(auto_now_add=True, db_index=True)
    modified = DateTimeField(auto_now=True)
    gps_accuracy = FloatField(null=True, blank=True)
    gps_fix_age = FloatField(null=True, blank=True)
    # Old picture's zoom level (float [0.5, 4.0])
    cam_scale_factor = FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0.5), MaxValueValidator(4.0)],
    )
    # yaw, pitch, roll: phone orientation (float radians)
    cam_yaw = FloatField(null=True, blank=True)
    cam_pitch = FloatField(null=True, blank=True)
    cam_roll = FloatField(null=True, blank=True)
    video = ForeignKey(
        "Video", null=True, blank=True, related_name="stills", on_delete=CASCADE
    )
    video_timestamp = IntegerField(null=True, blank=True)
    face_detection_attempted_at = DateTimeField(null=True, blank=True, db_index=True)
    perceptual_hash = BigIntegerField(null=True, blank=True)
    has_similar = BooleanField(default=False)
    similar_photos = ManyToManyField(
        "self", through="ImageSimilarity", symmetrical=False
    )
    back_of = ForeignKey(
        "self", blank=True, null=True, related_name="back", on_delete=CASCADE
    )
    front_of = ForeignKey(
        "self", blank=True, null=True, related_name="front", on_delete=CASCADE
    )
    INTERIOR, EXTERIOR = range(2)
    SCENE_CHOICES = ((INTERIOR, _("Interior")), (EXTERIOR, _("Exterior")))
    scene = PositiveSmallIntegerField(
        _("Scene"), choices=SCENE_CHOICES, blank=True, null=True
    )
    GROUND_LEVEL, RAISED, AERIAL = range(3)
    VIEWPOINT_ELEVATION_CHOICES = (
        (GROUND_LEVEL, _("Ground")),
        (RAISED, _("Raised")),
        (AERIAL, _("Aerial")),
    )
    viewpoint_elevation = PositiveSmallIntegerField(
        _("Viewpoint elevation"),
        choices=VIEWPOINT_ELEVATION_CHOICES,
        blank=True,
        null=True,
    )
    description_original_language = CharField(
        _("Description original language"), max_length=255, blank=True, null=True
    )
    # TODO: Migrate to use proxy model for admin
    soft_deleted = BooleanField(
        default=False, help_text=_("Hide image from being accessed, even in ADMIN!")
    )

    class Meta:
        ordering = ["-id"]
        db_table = "project_photo"
        indexes = [
            Index(
                F("latest_annotation").desc(nulls_last=True),
                name="latest_annotation_idx",
            ),
            Index(
                F("first_annotation").asc(nulls_last=True), name="first_annotation_idx"
            ),
            Index(
                F("latest_transcription").desc(nulls_last=True),
                name="latest_transcription_idx",
            ),
            Index(
                F("first_transcription").asc(nulls_last=True),
                name="first_transcription_idx",
            ),
            Index(F("latest_dating").desc(nulls_last=True), name="latest_dating_idx"),
            Index(F("first_dating").asc(nulls_last=True), name="first_dating_idx"),
            Index(F("latest_geotag").desc(nulls_last=True), name="latest_geotag_idx"),
            Index(F("first_geotag").asc(nulls_last=True), name="first_geotag_idx"),
            Index(F("latest_like").desc(nulls_last=True), name="latest_like_idx"),
            Index(F("first_like").asc(nulls_last=True), name="first_like_idx"),
            Index(F("latest_view").desc(nulls_last=True), name="latest_view_idx"),
            Index(F("first_view").asc(nulls_last=True), name="first_view_idx"),
            Index(F("latest_comment").desc(nulls_last=True), name="latest_comment_idx"),
            Index(F("first_comment").asc(nulls_last=True), name="first_comment_idx"),
            Index(F("latest_rephoto").desc(nulls_last=True), name="latest_rephoto_idx"),
            Index(F("first_rephoto").asc(nulls_last=True), name="first_rephoto_idx"),
        ]

    @property
    def get_display_text(self):
        if self.title:
            return self.title
        elif self.description:
            return self.description
        elif self.muis_title:
            return self.muis_title
        elif self.muis_comment:
            return self.muis_comment
        elif self.muis_event_description_set_note:
            return self.muis_event_description_set_note
        else:
            return None

    @property
    def people(self):
        people_albums = []
        rectangles = (
            apps.get_model("ajapaik_face_recognition.FaceRecognitionRectangle")
            .objects.filter(photo=self, deleted__isnull=True)
            .filter(
                Q(subject_consensus__isnull=False)
                | Q(subject_ai_suggestion__isnull=False)
            )
            .all()
        )
        for rectangle in rectangles:
            if rectangle.subject_consensus:
                people_albums.append(rectangle.subject_consensus)
            elif rectangle.subject_ai_suggestion:
                people_albums.append(rectangle.subject_ai_suggestion)

        return set(people_albums)

    @staticmethod
    def get_game_json_format_photo(photo):
        if photo is None:
            return {}
        # TODO: proper JSON serialization
        if getattr(settings, "IIIF_THUMBNAILS_ENABLED", False):
            big_size = list(calculate_contained_size(photo.width, photo.height, 1024))
        else:
            image = get_thumbnail(photo.image, "1024x1024", upscale=False)
            big_size = [image.width, image.height]
        source_str = ""
        if photo.source:
            source_str = photo.source.description
        geotags = photo.geotags.distinct("user")
        ret = {
            "id": photo.id,
            "description": photo.get_display_text,
            "sourceKey": photo.source_key,
            "sourceURL": photo.source_url,
            "sourceName": source_str,
            "lat": photo.lat,
            "lon": photo.lon,
            "azimuth": photo.azimuth,
            "big": {
                "url": reverse("image_thumb", args=(photo.pk, 800)),
                "size": big_size,
            },
            "flip": photo.flip,
            "large": _make_fullscreen(photo),
            "totalGeotags": geotags.count(),
            "geotagsWithAzimuth": geotags.filter(azimuth__isnull=False).count(),
            "userAlreadyConfirmed": photo.user_already_confirmed,
            "userAlreadyGeotagged": photo.user_already_geotagged,
            "userLikes": photo.user_likes,
            "userLoves": photo.user_loves,
            "userLikeCount": photo.user_like_count,
        }

        return ret

    @staticmethod
    def get_next_photo_to_geotag(qs, request):
        profile = request.get_user().profile
        trustworthiness = _calc_trustworthiness(profile.pk)

        all_photos_set = qs
        photo_ids = frozenset(all_photos_set.values_list("id", flat=True))

        user_geotags_for_set = GeoTag.objects.filter(
            user=profile, photo_id__in=photo_ids
        )
        user_skips_for_set = Skip.objects.filter(user=profile, photo_id__in=photo_ids)

        user_geotagged_photo_ids = list(
            user_geotags_for_set.distinct("photo_id").values_list("photo_id", flat=True)
        )
        user_skipped_photo_ids = list(
            user_skips_for_set.distinct("photo_id").values_list("photo_id", flat=True)
        )
        user_has_seen_photo_ids = set(user_geotagged_photo_ids + user_skipped_photo_ids)
        user_skipped_less_geotagged_photo_ids = set(user_skipped_photo_ids) - set(
            user_geotagged_photo_ids
        )

        user_seen_all = False
        nothing_more_to_show = False

        if "user_skip_array" not in request.session:
            request.session["user_skip_array"] = []

        if trustworthiness < 0.25:
            # Novice users should only receive the easiest images to prove themselves
            ret_qs = all_photos_set.exclude(id__in=user_has_seen_photo_ids).order_by(
                "suggestion_level", "-confidence"
            )
            if ret_qs.count() == 0:
                # If the user has seen all the photos, offer at random
                user_seen_all = True
                ret_qs = all_photos_set.order_by("?")
        else:
            # Let's try to show the more experienced users photos they have not yet seen at all
            ret_qs = all_photos_set.exclude(id__in=user_has_seen_photo_ids).order_by(
                "?"
            )
            if ret_qs.count() == 0:
                # If the user has seen them all, let's try showing her photos she
                # has skipped (but not in this session) or not marked an azimuth on
                user_seen_all = True
                ret_qs = (
                    all_photos_set.filter(id__in=user_skipped_less_geotagged_photo_ids)
                    .exclude(id__in=request.session["user_skip_array"])
                    .order_by("?")
                )
                if ret_qs.count() == 0:
                    # This user has skipped them in this session, show her photos that
                    # don't have a correct geotag from her
                    user_incorrect_geotags = user_geotags_for_set.filter(
                        is_correct=False
                    )
                    user_correct_geotags = user_geotags_for_set.filter(is_correct=True)
                    user_incorrectly_geotagged_photo_ids = set(
                        user_incorrect_geotags.distinct("photo_id").values_list(
                            "photo_id", flat=True
                        )
                    )
                    user_correctly_geotagged_photo_ids = set(
                        user_correct_geotags.distinct("photo_id").values_list(
                            "photo_id", flat=True
                        )
                    )
                    user_no_correct_geotags_photo_ids = list(
                        user_incorrectly_geotagged_photo_ids
                        - user_correctly_geotagged_photo_ids
                    )
                    ret_qs = all_photos_set.filter(
                        id__in=user_no_correct_geotags_photo_ids
                    ).order_by("?")
                    if ret_qs.count() == 0:
                        ret_qs = all_photos_set.order_by("?")
                        nothing_more_to_show = True
        ret = ret_qs.first()
        ret_last_confirm_geotag_by_this_user = None
        if ret:
            ret_last_confirm_geotag_by_this_user = (
                ret.geotags.filter(user_id=profile.id, type=GeoTag.CONFIRMATION)
                .order_by("-created")
                .first()
            )
            ret.user_already_confirmed = False
        if ret_last_confirm_geotag_by_this_user and (
                ret.lat == ret_last_confirm_geotag_by_this_user.lat
                and ret.lon == ret_last_confirm_geotag_by_this_user.lon
        ):
            ret.user_already_confirmed = True
        if ret:
            ret.user_already_geotagged = ret.geotags.filter(user_id=profile.id).exists()
            ret.user_likes = PhotoLike.objects.filter(
                profile=profile, photo=ret, level=1
            ).exists()
            ret.user_loves = PhotoLike.objects.filter(
                profile=profile, photo=ret, level=2
            ).exists()
            ret.user_like_count = (
                PhotoLike.objects.filter(photo=ret).distinct("profile").count()
            )
            ret.view_count += 1
            ret.light_save()

        return [
            Photo.get_game_json_format_photo(ret),
            user_seen_all,
            nothing_more_to_show,
        ]

    def __str__(self):
        return f"{self.id} - {self.get_display_text} {self.date_text} {self.source_key}"

    def get_detail_url(self):
        # Legacy URL needs to stay this way for now for Facebook
        return reverse("photo", args=(self.pk,))

    def _generate_thumbnail_and_apply_action(self, size, action, parameter=None):
        if getattr(settings, "IIIF_THUMBNAILS_ENABLED", False):
            return
        thumb_path = f"{settings.MEDIA_ROOT}/{get_thumbnail(self.image, f'{size}x{size}', upscale=False).name}"
        img_thumb = Image.open(thumb_path)

        if isinstance(action, str):
            img_thumb = getattr(img_thumb, action)(parameter)
        else:
            img_thumb = action(img_thumb)

        img_thumb.save(thumb_path)
        img_thumb.close()

    def _delete_legacy_thumbnails(self):
        if getattr(settings, "IIIF_THUMBNAILS_ENABLED", False):
            return
        if self.image_unscaled != "":
            delete(self.image_unscaled, delete_file=False)
        if self.image_no_watermark != "":
            delete(self.image_no_watermark, delete_file=False)

    def do_flip(self):
        photo_path = f"{settings.MEDIA_ROOT}/{self.image!s}"
        img = Image.open(photo_path)
        flipped_image = img.transpose(Image.FLIP_LEFT_RIGHT)
        flipped_image.save(photo_path)
        img.close()
        flipped_image.close()
        self.flip = not self.flip
        self._generate_thumbnail_and_apply_action(
            400, "transpose", Image.FLIP_LEFT_RIGHT
        )
        self._generate_thumbnail_and_apply_action(
            1024, "transpose", Image.FLIP_LEFT_RIGHT
        )

        self._delete_legacy_thumbnails()

        face_recognition_rectangles = apps.get_model(
            "ajapaik_face_recognition.FaceRecognitionRectangle"
        ).objects.filter(photo_id=self.id)
        if face_recognition_rectangles is not None:
            for rectangle in face_recognition_rectangles:
                top, right, bottom, left = (
                    rectangle.coordinates.strip("[").strip("]").split(", ")
                )
                rectangle.coordinates = f"[{top}, {self.width - int(left)!s}, {bottom}, {self.width - int(right)!s}]"
                rectangle.save()

        object_recognition_rectangles = apps.get_model(
            "ajapaik_object_recognition.ObjectDetectionAnnotation"
        ).objects.filter(photo_id=self.id)
        if object_recognition_rectangles is not None:
            for object_recognition_rectangle in object_recognition_rectangles:
                top, right, bottom, left = (
                    object_recognition_rectangle.y1,
                    object_recognition_rectangle.x2,
                    object_recognition_rectangle.y2,
                    object_recognition_rectangle.x1,
                )
                object_recognition_rectangle.x2 = self.width - left
                object_recognition_rectangle.x1 = self.width - right
                object_recognition_rectangle.save()

        self.light_save()

    def do_invert(self):
        photo_path = f"{settings.MEDIA_ROOT}/{self.image!s}"
        img = Image.open(photo_path)
        inverted_image = ImageOps.invert(img)
        inverted_image.save(photo_path)
        img.close()
        self.perceptual_hash = phash(inverted_image)
        inverted_image.close()
        self.invert = not self.invert
        self._generate_thumbnail_and_apply_action(400, ImageOps.invert)
        self._generate_thumbnail_and_apply_action(1024, ImageOps.invert)

        self._delete_legacy_thumbnails()

        self.light_save()

    def do_rotate(self, rotation_degrees: int):
        photo_path = f"{settings.MEDIA_ROOT}/{self.image!s}"
        img = Image.open(photo_path)
        original_degrees = self.rotated or 0

        rotation_degrees = rotation_degrees - original_degrees
        rotated_image = img.rotate(rotation_degrees, expand=True)
        rotated_image.save(photo_path)
        img.close()
        self.perceptual_hash = phash(rotated_image)
        rotated_image.close()
        self.rotated = (original_degrees + rotation_degrees) % 360
        self._generate_thumbnail_and_apply_action(400, "rotate", rotation_degrees)
        self._generate_thumbnail_and_apply_action(1024, "rotate", rotation_degrees)

        self._delete_legacy_thumbnails()

        if rotation_degrees % 360 == 90 or rotation_degrees % 360 == 270:
            original_height = self.height
            self.height = self.width
            self.width = original_height

            if self.aspect_ratio is not None:
                self.aspect_ratio = 1 / self.aspect_ratio
            else:
                self.set_aspect_ratio()

        # TODO: align facerecognitionrectangle and objectannotation, so that this code could be reused for both
        face_recognition_rectangles = apps.get_model(
            "ajapaik_face_recognition.FaceRecognitionRectangle"
        ).objects.filter(photo_id=self.id)
        if face_recognition_rectangles is None:
            return

        for face_recognition_rectangle in face_recognition_rectangles:
            top, right, bottom, left = (
                face_recognition_rectangle.coordinates.strip("[").strip("]").split(", ")
            )

            if rotation_degrees == 0:
                return

            elif rotation_degrees == 90 or rotation_degrees == -270:
                face_recognition_rectangle.coordinates = f"[{self.height - int(right)!s}, {bottom}, {self.height - int(left)!s}, {top}]"

            elif rotation_degrees == 180 or rotation_degrees == -180:
                face_recognition_rectangle.coordinates = (
                        f"[{self.height - int(bottom)!s}, {self.width - int(left)!s},"
                        + f"{self.height - int(top)!s}, {self.width - int(right)!s}]"
                )

            elif rotation_degrees == 270 or rotation_degrees == -90:
                face_recognition_rectangle.coordinates = f"[{left}, {self.width - int(top)!s}, {right}, {self.width - int(bottom)!s}]"

            face_recognition_rectangle.save()

        object_recognition_rectangles = apps.get_model(
            "ajapaik_object_recognition.ObjectDetectionAnnotation"
        ).objects.filter(photo_id=self.id)

        if object_recognition_rectangles is None:
            return
        for object_recognition_rectangle in object_recognition_rectangles:
            top = object_recognition_rectangle.y1
            right = object_recognition_rectangle.x2
            bottom = object_recognition_rectangle.y2
            left = object_recognition_rectangle.x1

            if rotation_degrees == 0:
                return

            elif rotation_degrees == 90 or rotation_degrees == -270:
                object_recognition_rectangle.y1 = self.height - right
                object_recognition_rectangle.x2 = bottom
                object_recognition_rectangle.y2 = self.height - left
                object_recognition_rectangle.x1 = top

            elif rotation_degrees == 180 or rotation_degrees == -180:
                object_recognition_rectangle.y1 = self.height - bottom
                object_recognition_rectangle.x2 = self.width - left
                object_recognition_rectangle.y2 = self.height - top
                object_recognition_rectangle.x1 = self.width - right

            elif rotation_degrees == 270 or rotation_degrees == -90:
                object_recognition_rectangle.y1 = left
                object_recognition_rectangle.x2 = self.width - top
                object_recognition_rectangle.y2 = right
                object_recognition_rectangle.x1 = self.width - bottom

            object_recognition_rectangle.save()

        self.light_save()

    def set_aspect_ratio(self):
        if self.height and self.width:
            self.aspect_ratio = self.width / self.height
            self.save(update_fields=["aspect_ratio"])

    def calculate_phash(self):
        img = Image.open(f"{settings.MEDIA_ROOT}/{self.image!s}")
        self.perceptual_hash = phash(img)
        self.save(update_fields=["perceptual_hash"])

    def find_similar(self):
        if not settings.DEBUG:
            self.calculate_phash()
            query = (
                "SELECT * FROM project_photo WHERE rephoto_of_id IS NULL AND perceptual_hash <@ (%s, 8) "
                "AND NOT id=%s AND aspect_ratio > %s AND aspect_ratio < %s"
            )

            if not self.aspect_ratio:
                self.set_aspect_ratio()

            photos = Photo.objects.raw(
                query,
                [
                    str(self.perceptual_hash),
                    self.id,
                    self.aspect_ratio * 0.8,
                    self.aspect_ratio * 1.25,
                ],
            )
            for similar in photos:
                ImageSimilarity.add_or_update(self, similar)
                similar.light_save()

            self.save(update_fields=["perceptual_hash"])

    def find_similar_for_existing_photo(self):
        if self.rephoto_of_id is not None:
            return

        if not self.aspect_ratio:
            self.set_aspect_ratio()

        if self.lat and self.lon:
            query = (
                "SELECT * FROM project_photo WHERE perceptual_hash <@ (%s, 8) AND rephoto_of_id IS NULL "
                "AND NOT id=%s AND lat < %s AND lon < %s AND lat > %s AND lon > %s AND aspect_ratio > %s "
                "AND aspect_ratio < %s"
            )
            photos = Photo.objects.raw(
                query,
                [
                    str(self.perceptual_hash),
                    self.id,
                    (self.lat + 0.0001),
                    (self.lon + 0.0001),
                    (self.lat - 0.0001),
                    (self.lon - 0.0001),
                    self.aspect_ratio * 0.8,
                    self.aspect_ratio * 1.25,
                ],
            )
        else:
            query = (
                "SELECT * FROM project_photo WHERE perceptual_hash <@ (%s, 8) AND NOT id=%s AND rephoto_of_id "
                "IS NULL AND aspect_ratio > %s AND aspect_ratio < %s"
            )
            photos = Photo.objects.raw(
                query,
                [
                    str(self.perceptual_hash),
                    self.id,
                    self.aspect_ratio * 0.8,
                    self.aspect_ratio * 1.25,
                ],
            )
        for similar in photos:
            list1 = ImageSimilarity.objects.filter(
                Q(from_photo=self) & Q(to_photo=similar)
            )
            list2 = ImageSimilarity.objects.filter(
                Q(from_photo=similar) & Q(to_photo=self)
            )

            if not list1 or not list2:
                ImageSimilarity.add_or_update(self, similar)

    def watermark(self):
        # For ETERA
        padding = 20
        img = Image.open(self.image_no_watermark)
        img = img.convert("RGBA")
        mark = Image.open(
            os.path.join(settings.STATIC_ROOT, "images/tluar-watermark.png")
        )
        longest_side = max(img.size[0], img.size[1])
        coeff = float(longest_side) / 1600.00
        w = int(mark.size[0] * coeff)
        h = int(mark.size[1] * coeff)
        mark = mark.resize((w, h))
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        position = (img.size[0] - mark.size[0] - padding, padding)
        layer.paste(mark, position)
        img = Image.composite(layer, img, layer)
        tempfile_io = StringIO()
        img.save(tempfile_io, format="JPEG")
        image_file = InMemoryUploadedFile(
            tempfile_io, None, "watermarked.jpg", "image/jpeg", tempfile_io.len, None
        )

        self.image.save("watermarked.jpg", image_file)

    @property
    def absolute_url(self):
        return reverse("photo", args=(self.id, self.get_pseudo_slug))

    def get_absolute_url(self):
        return self.absolute_url

    @cached_property
    def get_pseudo_slug(self):
        slug = get_pseudo_slug_for_photo(
            self.get_display_text, self.source_key, self.id, self.created
        )
        return slug

    def get_heatmap_points(self):
        valid_geotags = self.geotags.distinct("user_id").order_by("user_id", "-created")
        data = []

        for each in valid_geotags:
            serialized = [each.lat, each.lon]

            if each.azimuth:
                serialized.append(each.azimuth)

            data.append(serialized)

        return data

    def reverse_geocode_location(self):
        lat = None
        lon = None

        if self.lat and self.lon:
            lat = self.lat
            lon = self.lon
        else:
            for a in self.albums.all():
                if a.lat and a.lon:
                    lat = a.lat
                    lon = a.lon
                    break

        if lat and lon:
            try:
                cached_response = GoogleMapsReverseGeocode.objects.filter(
                    lat=f"{lat:.5f}", lon=f"{lon:.5f}"
                ).first()
                if cached_response and cached_response.response:
                    resp = cached_response.response
                    if isinstance(resp, str):
                        try:
                            resp = json.loads(resp)
                        except Exception:
                            resp = {}
                    if isinstance(resp, dict) and resp.get("status") == "OK":
                        results = resp.get("results", [])
                        if len(results) > 0:
                            most_accurate_result = results[0]
                            self.address = most_accurate_result.get("formatted_address")
            except Exception:
                pass

    def set_backside(self, opposite):
        self.front_of = opposite
        self.save()
        opposite.back_of = self
        opposite.save()

    def save(self, *args, **kwargs):
        photo = Photo.objects.filter(id=self.id).only("flip").first()
        if photo:
            original_flip = photo.flip or False
        else:
            original_flip = False

        update_fields = kwargs.get("update_fields")
        super().save(*args, **kwargs)

        if update_fields:
            return

        kwargs = {**kwargs, "force_insert": False}

        if (
                self.lat
                and self.lon
                and (
                self.geography is None
                or self.geography.x != float(self.lon)
                or self.geography.y != float(self.lat)
        )
        ):
            self.geography = Point(x=float(self.lon), y=float(self.lat), srid=4326)
            self.reverse_geocode_location()

        if self.flip is None:
            self.flip = False

        if self.flip != original_flip:
            self.do_flip()

        if not self.first_rephoto:
            first_rephoto = self.rephotos.order_by("created").first()
            if first_rephoto:
                self.first_rephoto = first_rephoto.created
        last_rephoto = self.rephotos.order_by("-created").first()

        if last_rephoto:
            self.latest_rephoto = last_rephoto.created
            self.rephoto_count = self.rephotos.count()

        super().save(*args, **kwargs)

        if not settings.DEBUG:
            connections["default"].get_unified_index().get_index(Photo).update_object(
                self
            )

        if self.aspect_ratio is None:
            self.set_aspect_ratio()

    def add_to_source_album(self):
        if self.source_id is not None and self.source_id > 0:
            source_album = Album.objects.filter(source_id=self.source_id).first()

            if not source_album:
                source_album = Album(
                    name=self.source.name,
                    slug=self.source.name,
                    atype=Album.COLLECTION,
                    cover_photo=self,
                    source=self.source,
                )
                source_album.save()

            AlbumPhoto(
                type=AlbumPhoto.COLLECTION, photo=self, album=source_album
            ).save()
            source_album.set_calculated_fields_new()
            source_album.light_save()

    def light_save(self, *args, **kwargs):
        super().save(*args, **kwargs)

    @staticmethod
    def get_centroid(points):
        # FIXME: Really need numpy for this?
        n = points.shape[0]
        sum_lon = numpy.sum(points[:, 1])
        sum_lat = numpy.sum(points[:, 0])

        return sum_lon / n, sum_lat / n

    @staticmethod
    def get_nearest_point(set_of_points, point_of_reference):
        closest_point = None
        closest_dist = None
        for point in set_of_points:
            point = (point[1], point[0])
            dist = great_circle(point_of_reference, point).meters

            if (closest_dist is None) or (dist < closest_dist):
                closest_point = point
                closest_dist = dist

        return closest_point

    def fill_untranslated_fields(self):
        # Find filled field to base translation off
        translation_source = None
        original_languages = []
        for each in settings.TARTUNLP_LANGUAGES:
            key = f"description_{each}"
            if getattr(self, key):
                translation_source = key
                original_languages.append(each)

        self.description_original_language = ",".join(original_languages)
        if translation_source:
            translation_done = False

            for each in settings.TARTUNLP_LANGUAGES:
                key = f"description_{each}"
                current_value = getattr(self, key)

                if not current_value:
                    headers = {
                        "Content-Type": "application/json",
                        "x-api-key": "public",
                        "application": "ajapaik",
                    }
                    _json = {"text": getattr(self, translation_source), "tgt": each}
                    response = requests.post(
                        settings.TARTUNLP_API_URL, headers=headers, json=_json
                    ).json()
                    setattr(self, key, response["result"])
                    translation_done = True

            if translation_done:
                self.light_save()

    # TODO: Cut down on the science library use
    def set_calculated_fields(self):
        photo_difficulty_feedback = DifficultyFeedback.objects.filter(photo_id=self.id)
        weighed_level_sum, total_weight = 0, 0
        for each in photo_difficulty_feedback:
            weighed_level_sum += float(each.level) * each.trustworthiness
            total_weight += each.trustworthiness
        if total_weight != 0:
            self.suggestion_level = round((weighed_level_sum / total_weight), 2)

        if not self.bounding_circle_radius:
            geotags = GeoTag.objects.filter(photo_id=self.id)
            unique_user_geotag_ids = (
                geotags.distinct("user_id")
                .order_by("user_id", "-created")
                .values_list("id", flat=True)
            )
            self.geotag_count = unique_user_geotag_ids.count()
            unique_user_geotags = geotags.filter(
                pk__in=unique_user_geotag_ids, user_id__isnull=False
            )
            geotag_coord_map = {}
            for g in unique_user_geotags:
                key = str(g.lat)[:5] + str(g.lon)[:5]
                if key in geotag_coord_map:
                    geotag_coord_map[key].append(g)
                else:
                    geotag_coord_map[key] = [g]
            if unique_user_geotags:
                df = DataFrame(
                    data=[[x.lon, x.lat] for x in unique_user_geotags],
                    columns=["lon", "lat"],
                )
                coordinates = df[["lon", "lat"]].values
                db = DBSCAN(eps=0.0003, min_samples=1).fit(coordinates)
                labels = db.labels_
                num_clusters = len(set(labels)) - (1 if -1 in labels else 0)
                clusters = Series(
                    [coordinates[labels == i] for i in range(num_clusters)]
                )
                lon = []
                lat = []
                members = []
                for i, cluster in clusters.items():
                    if len(cluster) < 3:
                        representative_point = (cluster[0][1], cluster[0][0])
                    else:
                        representative_point = self.get_nearest_point(
                            cluster, self.get_centroid(cluster)
                        )
                    lat.append(representative_point[0])
                    lon.append(representative_point[1])
                    members.append(cluster)
                rs = DataFrame({"lat": lat, "lon": lon, "members": members})
                max_trust = 0
                point = None
                selected_geotags = None
                for a in rs.itertuples():
                    trust_sum = 0
                    current_geotags = []
                    for each in a[3]:
                        # TODO: This :5 slice randomly became necessary after a pip update...probably a deeper flaw here
                        g = geotag_coord_map[str(each[1])[:5] + str(each[0])[:5]]
                        for gg in g:
                            current_geotags.append(gg)
                            trust_sum += gg.trustworthiness
                    if trust_sum >= max_trust:
                        max_trust = trust_sum
                        point = {"lat": a[1], "lon": a[2]}
                        selected_geotags = current_geotags
                if point:
                    self.lat = point["lat"]
                    self.lon = point["lon"]
                    self.confidence = float(len(selected_geotags)) / float(len(geotags))
                geotags.update(is_correct=False, azimuth_correct=False)
                if selected_geotags:
                    GeoTag.objects.filter(
                        pk__in=[x.id for x in selected_geotags]
                    ).update(is_correct=True)
                    # TODO: Solution for few very different suggestions e.g. (0, 90, 180) => 90
                    filter_indices = []
                    contains_outliers = True
                    arr = [x.azimuth for x in selected_geotags if x.azimuth]
                    initial_arr_length = len(arr)
                    deg_avg = None
                    if initial_arr_length > 0:
                        while contains_outliers:
                            avg = average_angle(arr)
                            deg_avg = degrees(avg)
                            diff_arr = [angle_diff(x, deg_avg) for x in arr]
                            contains_outliers = False
                            for i, e in enumerate(diff_arr):
                                if e > 60:
                                    filter_indices.append(i)
                                    contains_outliers = True
                            arr = [
                                i for j, i in enumerate(arr) if j not in filter_indices
                            ]
                    correct_azimuth_geotags = [
                        i
                        for j, i in enumerate(selected_geotags)
                        if j not in filter_indices
                    ]
                    GeoTag.objects.filter(
                        pk__in=[x.id for x in correct_azimuth_geotags]
                    ).update(azimuth_correct=True)
                    if deg_avg is not None:
                        self.azimuth = deg_avg
                        self.azimuth_confidence = float(len(arr)) / float(
                            initial_arr_length
                        )
                    else:
                        self.azimuth = None
                        self.azimuth_confidence = None


class ImageSimilarity(Model):
    from_photo = ForeignKey(Photo, on_delete=CASCADE, related_name="from_photo")
    to_photo = ForeignKey(Photo, on_delete=CASCADE, related_name="to_photo")
    confirmed = BooleanField(default=False)
    DIFFERENT, SIMILAR, DUPLICATE = range(3)
    SIMILARITY_TYPES = (
        (DIFFERENT, _("Different")),
        (SIMILAR, _("Similar")),
        (DUPLICATE, _("Duplicate")),
    )
    similarity_type = PositiveSmallIntegerField(
        choices=SIMILARITY_TYPES, blank=True, null=True
    )
    user_last_modified = ForeignKey(
        "Profile", related_name="user_last_modified", null=True, on_delete=CASCADE
    )
    created = DateTimeField(auto_now_add=True, db_index=True)
    modified = DateTimeField(auto_now=True)

    def __add__(self):
        self.save()
        if self.user_last_modified is not None:
            suggestion = ImageSimilaritySuggestion(
                image_similarity=self,
                proposer=self.user_last_modified,
                similarity_type=self.similarity_type,
            )
            suggestion.save()
            return 10, suggestion
        else:
            return 0, None

    def __update__(self, qs):
        image_similarity = qs.first()
        image_similarity.confirmed = self.confirmed
        image_similarity.user_last_modified = self.user_last_modified
        qs.exclude(id=image_similarity.id).delete()
        suggestion = ImageSimilaritySuggestion(
            image_similarity=image_similarity,
            proposer=self.user_last_modified,
            similarity_type=self.similarity_type,
        )
        suggestions = (
            ImageSimilaritySuggestion.objects.filter(
                image_similarity_id=image_similarity.id
            )
            .order_by("proposer_id", "-created")
            .all()
            .distinct("proposer_id")
        )

        if self.similarity_type is not None:
            first_suggestion = 0 if self.similarity_type == 1 else 1
            second_suggestion = 0 if self.similarity_type == 2 else 2

            if suggestions.filter(similarity_type=self.similarity_type).count() >= (
                    suggestions.filter(similarity_type=second_suggestion).count() - 1
            ) and suggestions.filter(similarity_type=self.similarity_type).count() >= (
                    suggestions.filter(similarity_type=first_suggestion).count() - 1
            ):
                suggestion.proposer = self.user_last_modified
                image_similarity.similarity_type = self.similarity_type

                if self.similarity_type == 0:
                    has_similar = (
                            ImageSimilarity.objects.filter(
                                Q(from_photo_id=image_similarity.from_photo_id)
                                & Q(to_photo_id=image_similarity.to_photo_id)
                                & Q(similarity_type__gt=0)
                            ).first()
                            is not None
                    )
                    image_similarity.from_photo.has_similar = has_similar
                    image_similarity.to_photo.has_similar = has_similar

        image_similarity.save()
        image_similarity.to_photo.has_similar = (
                ImageSimilarity.objects.filter(from_photo_id=image_similarity.from_photo_id)
                .exclude(similarity_type=0)
                .first()
                is not None
        )
        image_similarity.from_photo.has_similar = (
                ImageSimilarity.objects.filter(from_photo_id=image_similarity.to_photo_id)
                .exclude(similarity_type=0)
                .first()
                is not None
        )
        image_similarity.from_photo.save()
        image_similarity.to_photo.save()
        suggestion.save()

        if suggestions.filter(proposer=self.user_last_modified).count() < 1:
            return 10, suggestion
        else:
            return 0, suggestion

    def __add_or_update__(self):
        qs = ImageSimilarity.objects.filter(
            from_photo=self.from_photo, to_photo=self.to_photo
        )
        if len(qs) == 0:
            points, suggestion = self.__add__()
        else:
            points, suggestion = self.__update__(qs)

        if points:
            Points(
                user=self.user_last_modified,
                action=Points.CONFIRM_IMAGE_SIMILARITY,
                points=points,
                image_similarity_confirmation=suggestion,
                created=timezone.now(),
            ).save()

        return points

    @staticmethod
    def add_or_update(
            photo_obj, photo_obj2, confirmed=False, similarity_type=None, profile=None
    ):
        image_similarity = ImageSimilarity(
            None,
            from_photo=photo_obj,
            to_photo=photo_obj2,
            confirmed=confirmed,
            similarity_type=similarity_type,
            user_last_modified=profile,
        )
        image_similarity2 = ImageSimilarity(
            None,
            from_photo=photo_obj2,
            to_photo=photo_obj,
            confirmed=confirmed,
            similarity_type=similarity_type,
            user_last_modified=profile,
        )
        points = image_similarity.__add_or_update__()
        points += image_similarity2.__add_or_update__()
        return points


class ImageSimilaritySuggestion(Model):
    image_similarity = ForeignKey(
        ImageSimilarity, on_delete=CASCADE, related_name="image_similarity"
    )
    proposer = ForeignKey(
        "Profile",
        on_delete=CASCADE,
        related_name="image_similarity_proposer",
        null=True,
        blank=True,
    )
    DIFFERENT, SIMILAR, DUPLICATE = range(3)
    SIMILARITY_TYPES = (
        (DIFFERENT, _("Different")),
        (SIMILAR, _("Similar")),
        (DUPLICATE, _("Duplicate")),
    )
    similarity_type = PositiveSmallIntegerField(
        choices=SIMILARITY_TYPES, blank=True, null=True
    )
    created = DateTimeField(auto_now_add=True, db_index=True)


class PhotoComment(Model):
    photo = ForeignKey("Photo", related_name="comments", on_delete=CASCADE)
    fb_comment_id = CharField(max_length=255, unique=True)
    fb_object_id = CharField(max_length=255)
    fb_comment_parent_id = CharField(max_length=255, blank=True, null=True)
    fb_user_id = CharField(max_length=255)
    text = TextField()
    created = DateTimeField()

    class Meta:
        db_table = "project_photocomment"

    def __str__(self):
        return f"{self.text[:50]}"


class PhotoLike(Model):
    photo = ForeignKey("Photo", related_name="likes", on_delete=CASCADE)
    profile = ForeignKey("Profile", related_name="likes", on_delete=CASCADE)
    level = PositiveSmallIntegerField(default=1)
    created = DateTimeField(auto_now_add=True)


class DifficultyFeedback(Model):
    photo = ForeignKey("Photo", on_delete=CASCADE)
    user_profile = ForeignKey(
        "Profile", related_name="difficulty_feedbacks", on_delete=CASCADE
    )
    level = PositiveSmallIntegerField()
    trustworthiness = FloatField()
    geotag = ForeignKey("GeoTag", on_delete=CASCADE)
    created = DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "project_difficultyfeedback"


class Points(Model):
    objects = Manager()
    bulk = BulkUpdateManager()

    (
        GEOTAG,
        REPHOTO,
        PHOTO_UPLOAD,
        PHOTO_CURATION,
        PHOTO_RECURATION,
        DATING,
        DATING_CONFIRMATION,
        FILM_STILL,
        ANNOTATION,
        CONFIRM_SUBJECT,
        CONFIRM_IMAGE_SIMILARITY,
        SUGGESTION_SUBJECT_AGE,
        SUGGESTION_SUBJECT_GENDER,
        TRANSCRIBE,
        CATEGORIZE_SCENE,
        ADD_VIEWPOINT_ELEVATION,
        FLIP_PHOTO,
        ROTATE_PHOTO,
        INVERT_PHOTO,
    ) = range(19)
    ACTION_CHOICES = (
        (GEOTAG, _("Geotag")),
        (REPHOTO, _("Rephoto")),
        (PHOTO_UPLOAD, _("Photo upload")),
        (PHOTO_CURATION, _("Photo curation")),
        (PHOTO_RECURATION, _("Photo re-curation")),
        (DATING, _("Dating")),
        (DATING_CONFIRMATION, _("Dating confirmation")),
        (FILM_STILL, _("Film still")),
        (ANNOTATION, _("Annotation")),
        (CONFIRM_SUBJECT, _("Confirm subject")),
        (CONFIRM_IMAGE_SIMILARITY, _("Confirm Image similarity")),
        (SUGGESTION_SUBJECT_AGE, _("Suggestion subject age")),
        (SUGGESTION_SUBJECT_GENDER, _("Suggestion subject age")),
        (TRANSCRIBE, _("Transcribe")),
        (CATEGORIZE_SCENE, _("Categorize scene")),
        (ADD_VIEWPOINT_ELEVATION, _("Add viewpoint elevation")),
        (FLIP_PHOTO, _("Flip photo")),
        (INVERT_PHOTO, _("Invert photo")),
        (ROTATE_PHOTO, _("Rotate photo")),
    )

    user = ForeignKey("Profile", related_name="points", on_delete=CASCADE)
    action = PositiveSmallIntegerField(choices=ACTION_CHOICES, db_index=True)
    photo = ForeignKey("Photo", null=True, blank=True, on_delete=CASCADE)
    album = ForeignKey("Album", null=True, blank=True, on_delete=CASCADE)
    geotag = ForeignKey("GeoTag", null=True, blank=True, on_delete=CASCADE)
    dating = ForeignKey("Dating", null=True, blank=True, on_delete=CASCADE)
    dating_confirmation = ForeignKey(
        "DatingConfirmation", null=True, blank=True, on_delete=CASCADE
    )
    annotation = ForeignKey(
        "ajapaik_face_recognition.FaceRecognitionRectangle",
        null=True,
        blank=True,
        on_delete=CASCADE,
    )
    face_recognition_rectangle_subject_data_suggestion = ForeignKey(
        "ajapaik_face_recognition.FaceRecognitionRectangleSubjectDataSuggestion",
        null=True,
        blank=True,
        on_delete=CASCADE,
    )
    subject_confirmation = ForeignKey(
        "ajapaik_face_recognition.FaceRecognitionUserSuggestion",
        null=True,
        blank=True,
        on_delete=CASCADE,
    )
    image_similarity_confirmation = ForeignKey(
        "ImageSimilaritySuggestion", null=True, blank=True, on_delete=CASCADE
    )
    points = IntegerField(default=0)
    created = DateTimeField(db_index=True)
    transcription = ForeignKey(
        "Transcription", null=True, blank=True, on_delete=CASCADE
    )

    class Meta:
        db_table = "project_points"
        verbose_name_plural = "Points"
        unique_together = (
            ("user", "geotag"),
            ("user", "dating"),
            ("user", "dating_confirmation"),
            ("user", "subject_confirmation"),
            ("user", "image_similarity_confirmation"),
        )

    def __str__(self):
        return f"{self.user_id} - {self.ACTION_CHOICES[self.action]} - {self.points}"


class Transcription(Model):
    text = CharField(max_length=5000, null=True, blank=True)
    photo = ForeignKey("Photo", related_name="transcriptions", on_delete=CASCADE)
    user = ForeignKey("Profile", related_name="transcriptions", on_delete=CASCADE)
    created = DateTimeField(auto_now_add=True, db_index=True)
    modified = DateTimeField(auto_now=True)


class TranscriptionFeedback(Model):
    created = DateTimeField(auto_now_add=True, db_index=True)
    user = ForeignKey(
        "Profile", related_name="transcription_feedback", on_delete=CASCADE
    )
    transcription = ForeignKey(
        Transcription, on_delete=CASCADE, related_name="transcription"
    )


class GeoTag(Model):
    MAP, EXIF, GPS, CONFIRMATION, STREETVIEW, SOURCE_GEOTAG, ANDROIDAPP = range(7)
    # FIXME: EXIF and GPS have never been used
    TYPE_CHOICES = (
        (MAP, _("Map")),
        (EXIF, _("EXIF")),
        (GPS, _("GPS")),
        (CONFIRMATION, _("Confirmation")),
        (STREETVIEW, _("StreetView")),
        (SOURCE_GEOTAG, _("Source geotag")),
        (ANDROIDAPP, _("Android app")),
    )
    GAME, MAP_VIEW, GALLERY, PERMALINK, SOURCE, REPHOTO = range(6)
    ORIGIN_CHOICES = (
        (GAME, _("Game")),
        (MAP_VIEW, _("Map view")),
        (GALLERY, _("Gallery")),
        (PERMALINK, _("Permalink")),
        (SOURCE, _("Source")),
        (REPHOTO, _("Rephoto")),
    )
    GOOGLE_MAP, GOOGLE_SATELLITE, OPEN_STREETMAP, JUKS, NO_MAP = range(5)
    MAP_TYPE_CHOICES = (
        (GOOGLE_MAP, _("Google map")),
        (GOOGLE_SATELLITE, _("Google satellite")),
        (OPEN_STREETMAP, _("OpenStreetMap")),
        (JUKS, _("Juks")),
        (NO_MAP, _("No map")),
    )

    lat = FloatField(validators=[MinValueValidator(-85.05115), MaxValueValidator(85)])
    lon = FloatField(validators=[MinValueValidator(-180), MaxValueValidator(180)])
    geography = PointField(
        srid=4326, null=True, blank=True, geography=True, spatial_index=True
    )
    azimuth = FloatField(null=True, blank=True)
    azimuth_line_end_lat = FloatField(null=True, blank=True)
    azimuth_line_end_lon = FloatField(null=True, blank=True)
    zoom_level = IntegerField(null=True, blank=True)
    origin = PositiveSmallIntegerField(choices=ORIGIN_CHOICES, default=0)
    type = PositiveSmallIntegerField(choices=TYPE_CHOICES, default=0)
    map_type = PositiveSmallIntegerField(choices=MAP_TYPE_CHOICES, default=0)
    hint_used = BooleanField(default=False)
    photo_flipped = BooleanField(default=False)
    user = ForeignKey(
        "Profile", related_name="geotags", null=True, blank=True, on_delete=CASCADE
    )
    photo = ForeignKey("Photo", related_name="geotags", on_delete=CASCADE)
    is_correct = BooleanField(default=False)
    azimuth_correct = BooleanField(default=False)
    score = IntegerField(null=True, blank=True)
    azimuth_score = IntegerField(null=True, blank=True)
    trustworthiness = FloatField()
    created = DateTimeField(auto_now_add=True, db_index=True)
    modified = DateTimeField(auto_now=True)

    class Meta:
        db_table = "project_geotag"

    def save(self, *args, **kwargs):
        self.geography = Point(x=float(self.lon), y=float(self.lat), srid=4326)

        super().save(*args, **kwargs)

    def __str__(self):
        importer = self.user.get_display_name if self.user else "Ajapaik"
        photo = self.photo

        # Django admin may crash with too long names
        return (
            f"{self.id!s} - {photo.id!s} - {photo.get_display_text[:50]} - {importer}"
        )


class LocationPhoto(Model):
    location = ForeignKey("Location", on_delete=CASCADE)
    photo = ForeignKey("Photo", on_delete=CASCADE)


class Location(Model):
    name = CharField(max_length=255, null=True, blank=True)
    location_type = CharField(max_length=255, null=True, blank=True)
    photos = ManyToManyField("Photo", through="LocationPhoto", related_name="locations")
    sublocation_of = ForeignKey(
        "self", blank=True, null=True, related_name="sublocations", on_delete=CASCADE
    )
    google_reverse_geocode = ForeignKey(
        "GoogleMapsReverseGeocode",
        blank=True,
        null=True,
        related_name="google_reverse_geocode",
        on_delete=CASCADE,
    )


class FacebookManager(Manager):
    @staticmethod
    def url_read(uri):
        with closing(urlopen(uri)) as request:
            return request.read()

    def get_user(self, access_token):
        data = loads(
            self.url_read(
                f"https://graph.facebook.com/v7.0/me?access_token={access_token}"
            )
        )
        if not data:
            raise Exception(
                "Facebook did not return anything useful for this access token"
            )

        try:
            return self.get(fb_id=data.get("id")), data
        except ObjectDoesNotExist:
            return (
                None,
                data,
            )


class Source(Model):
    name = CharField(max_length=255)
    description = TextField(null=True, blank=True)
    created = DateTimeField(auto_now_add=True)
    modified = DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "project_source"


class Device(Model):
    camera_make = CharField(null=True, blank=True, max_length=255)
    camera_model = CharField(null=True, blank=True, max_length=255)
    lens_make = CharField(null=True, blank=True, max_length=255)
    lens_model = CharField(null=True, blank=True, max_length=255)
    software = CharField(null=True, blank=True, max_length=255)

    class Meta:
        db_table = "project_device"

    def __str__(self):
        return f"{self.camera_make} {self.camera_model} {self.lens_make} {self.lens_model} {self.software}"


class Skip(Model):
    user = ForeignKey("Profile", related_name="skips", on_delete=CASCADE)
    photo = ForeignKey("Photo", on_delete=CASCADE)
    created = DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "project_skip"

    def __str__(self):
        return f"{self.user.pk!s} {self.photo.pk!s}"


class Licence(Model):
    name = CharField(max_length=255)
    url = URLField(blank=True, null=True)
    image_url = URLField(blank=True, null=True)
    is_public = BooleanField(default=False)

    class Meta:
        db_table = "project_licence"

    def __str__(self):
        return self.name


class GoogleMapsReverseGeocode(Model):
    lat = FloatField(
        validators=[MinValueValidator(-85.05115), MaxValueValidator(85)], db_index=True
    )
    lon = FloatField(
        validators=[MinValueValidator(-180), MaxValueValidator(180)], db_index=True
    )
    response = JSONField()

    class Meta:
        db_table = "project_googlemapsreversegeocode"

    def __str__(self):
        resp = self.response
        if isinstance(resp, str):
            try:
                resp = json.loads(resp)
            except Exception:
                resp = {}
        if isinstance(resp, dict) and resp.get("results"):
            location = resp.get("results")[0].get("formatted_address")
            return f"{location};{self.lat};{self.lon}"
        else:
            return f"{self.lat};{self.lon}"


class Dating(Model):
    DAY, MONTH, YEAR, DECADE, CENTURY = range(5)
    ACCURACY_CHOICES = (
        (DAY, _("Day")),
        (MONTH, _("Month")),
        (YEAR, _("Year")),
        (DECADE, _("Decade")),
        (CENTURY, _("Century")),
    )

    photo = ForeignKey("Photo", related_name="datings", on_delete=CASCADE)
    profile = ForeignKey(
        "Profile", blank=True, null=True, related_name="datings", on_delete=CASCADE
    )
    raw = CharField(max_length=25, null=True, blank=True)
    comment = TextField(blank=True, null=True)
    start = DateField(default=datetime.strptime("01011000", "%d%m%Y").date())
    start_approximate = BooleanField(default=False)
    start_accuracy = PositiveSmallIntegerField(
        choices=ACCURACY_CHOICES, blank=True, null=True
    )
    end = DateField(default=datetime.strptime("01013000", "%d%m%Y").date())
    end_approximate = BooleanField(default=False)
    end_accuracy = PositiveSmallIntegerField(
        choices=ACCURACY_CHOICES, blank=True, null=True
    )
    created = DateTimeField(auto_now_add=True)
    modified = DateTimeField(auto_now=True)

    class Meta:
        db_table = "project_dating"

    def __str__(self):
        return (
            f"{self.profile.pk!s} - {self.photo.pk!s}"
            if self.profile
            else f"Ajapaik - {self.photo.pk!s}"
        )


class DatingConfirmation(Model):
    confirmation_of = ForeignKey(
        "Dating", related_name="confirmations", on_delete=CASCADE
    )
    profile = ForeignKey(
        "Profile", related_name="dating_confirmations", on_delete=CASCADE
    )
    created = DateTimeField(auto_now_add=True)
    modified = DateTimeField(auto_now=True)

    class Meta:
        db_table = "project_datingconfirmation"

    def __str__(self):
        return f"{self.profile.pk!s} - {self.confirmation_of.pk!s}"


class Video(Model):
    name = CharField(max_length=255)
    slug = SlugField(null=True, blank=True, max_length=255, unique=True)
    file = FileField(upload_to="videos", blank=True, null=True)
    width = IntegerField()
    height = IntegerField()
    author = CharField(max_length=255, blank=True, null=True)
    date = DateField(blank=True, null=True)
    source = ForeignKey("Source", blank=True, null=True, on_delete=CASCADE)
    source_key = CharField(max_length=255, blank=True, null=True)
    source_url = URLField(blank=True, null=True)
    cover_image = ImageField(
        upload_to="videos/covers",
        height_field="cover_image_height",
        width_field="cover_image_width",
        blank=True,
        null=True,
    )
    cover_image_height = IntegerField(blank=True, null=True)
    cover_image_width = IntegerField(blank=True, null=True)
    created = DateTimeField(auto_now_add=True)
    modified = DateTimeField(auto_now=True)

    class Meta:
        db_table = "project_video"

    def save(self, *args, **kwargs):
        self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("video_slug", args=(self.id, self.slug))


class MyXtdComment(XtdComment):
    # TODO: Move comment data (threads, flags, likes) to our own models and remove the
    # django-comments-xtd dependency once the React frontend replaces the xtd UI.
    facebook_comment_id = CharField(max_length=255, blank=True, null=True)

    def save(self, **kwargs: Any) -> None:
        if self.comment:
            new_comment, is_mod = convert_raw_urls_to_markdown(self.comment)
            if is_mod:
                self.comment = new_comment
                if "update_fields" in kwargs and kwargs["update_fields"] is not None:
                    kwargs["update_fields"] = set(kwargs["update_fields"]) | {"comment"}

        super().save(**kwargs)
        photo = Photo.objects.filter(pk=self.object_pk).first()
        if photo:
            if not photo.first_comment:
                photo.first_comment = self.submit_date

            if not photo.latest_comment or photo.latest_comment < self.submit_date:
                photo.latest_comment = self.submit_date

            photo.comment_count = MyXtdComment.objects.filter(
                object_pk=self.object_pk, is_removed=False
            ).count()
            photo.light_save()

    def delete(self, *args, **kwargs):
        # It evaluates to string? SO no need to deepcopy as strings are not pass-by-reference.
        object_pk = deepcopy(self.object_pk)
        super().delete(*args, **kwargs)
        photo = Photo.objects.filter(pk=object_pk).first()

        if photo:
            comments = MyXtdComment.objects.filter(
                object_pk=self.object_pk, is_removed=False
            )
            photo.comment_count = comments.count()
            if photo.comment_count == 0:
                photo.first_comment = None
                photo.latest_comment = None
            else:
                first_comment = comments.order_by("-submit_date").first()
                if first_comment:
                    photo.first_comment = first_comment.submit_date
                latest_comment = comments.order_by("submit_date").first()
                if latest_comment:
                    photo.latest_comment = latest_comment.submit_date

            photo.light_save()

    def like_count(self):
        return self.flags.filter(flag=LIKEDIT_FLAG).count()

    def dislike_count(self):
        return self.flags.filter(flag=DISLIKEDIT_FLAG).count()


class Suggestion(Model):
    created = DateTimeField(auto_now_add=True, db_index=True)
    photo = ForeignKey("Photo", on_delete=CASCADE)

    class Meta:
        abstract = True


class PhotoSceneSuggestion(Suggestion):
    INTERIOR, EXTERIOR = range(2)
    SCENE_CHOICES = ((INTERIOR, _("Interior")), (EXTERIOR, _("Exterior")))
    scene = PositiveSmallIntegerField(
        _("Scene"), choices=SCENE_CHOICES, blank=True, null=True
    )
    proposer = ForeignKey(
        "Profile",
        blank=True,
        null=True,
        related_name="photo_scene_suggestions",
        on_delete=CASCADE,
    )


class PhotoViewpointElevationSuggestion(Suggestion):
    GROUND_LEVEL, RAISED, AERIAL = range(3)
    VIEWPOINT_ELEVATION_CHOICES = (
        (GROUND_LEVEL, _("Ground")),
        (RAISED, _("Raised")),
        (AERIAL, _("Aerial")),
    )
    viewpoint_elevation = PositiveSmallIntegerField(
        _("Viewpoint elevation"),
        choices=VIEWPOINT_ELEVATION_CHOICES,
        blank=True,
        null=True,
    )
    proposer = ForeignKey(
        "Profile",
        blank=True,
        null=True,
        related_name="photo_viewpoint_elevation_suggestions",
        on_delete=CASCADE,
    )


class PhotoFlipSuggestion(Suggestion):
    proposer = ForeignKey(
        "Profile",
        blank=True,
        null=True,
        related_name="photo_flip_suggestions",
        on_delete=CASCADE,
    )
    flip = BooleanField(null=True)


class PhotoInvertSuggestion(Suggestion):
    proposer = ForeignKey(
        "Profile",
        blank=True,
        null=True,
        related_name="photo_invert_suggestions",
        on_delete=CASCADE,
    )
    invert = BooleanField(null=True)


class PhotoRotationSuggestion(Suggestion):
    proposer = ForeignKey(
        "Profile",
        blank=True,
        null=True,
        related_name="photo_rotate_suggestions",
        on_delete=CASCADE,
    )
    rotated = IntegerField(null=True, blank=True)


class Supporter(Model):
    name = CharField(max_length=255, null=True, blank=True)
    profile = ForeignKey(
        "Profile", blank=True, null=True, related_name="supporter", on_delete=CASCADE
    )


class MuisCollection(Model):
    spec = CharField(max_length=255, null=True, blank=True)
    name = CharField(max_length=255, null=True, blank=True)
    imported = BooleanField(default=False)
    blacklisted = BooleanField(default=False)


class ApplicationException(Model):
    exception = TextField(_("Title"), null=True, blank=True)
    external_id = CharField(max_length=100, null=True, blank=True)
    photo = ForeignKey("Photo", on_delete=CASCADE, null=True)


class ImportBlacklist(Model):
    source_key = CharField(
        max_length=100,
        null=True,
        blank=True,
        unique=True,
        help_text="To be used if only one specific source key is to be blacklisted",
    )
    source_key_pattern = CharField(
        max_length=100,
        null=True,
        blank=True,
        unique=True,
        help_text='Supports regex, example: starts with: "collection:key*", for exact match use: source_key instead',
    )
    source_url = URLField(
        null=True,
        blank=True,
        max_length=1023,
        help_text="Used to keep reference to blacklisted item, not used for matching",
    )
    comment = CharField(
        max_length=255,
        null=True,
        blank=True,
        help_text="Used for adding extra information on why the image is blacklisted from import",
    )

    def clean(self):
        if self.source_key and self.source_key_pattern:
            raise ValidationError(
                "Either `source_key` or `source_key_pattern` must be set, but not both"
            )
        if self.source_key_pattern and self.source_key_pattern.startswith("*"):
            raise ValidationError("Source key pattern can not start with *")


class Profile(Model):
    objects = BulkUpdateManager()
    facebook = FacebookManager()

    user = OneToOneField(User, primary_key=True, on_delete=CASCADE)
    display_name = CharField(max_length=255, null=True, blank=True)

    first_name = CharField(max_length=255, null=True, blank=True)
    last_name = CharField(max_length=255, null=True, blank=True)

    fb_name = CharField(max_length=255, null=True, blank=True)
    fb_link = CharField(max_length=255, null=True, blank=True)
    fb_id = CharField(max_length=100, null=True, blank=True, db_index=True)
    fb_token = CharField(max_length=511, null=True, blank=True)
    fb_hometown = CharField(max_length=511, null=True, blank=True)
    fb_current_location = CharField(max_length=511, null=True, blank=True)
    fb_birthday = DateField(null=True, blank=True)
    fb_email = CharField(max_length=255, null=True, blank=True, db_index=True)
    fb_user_friends = TextField(null=True, blank=True)

    google_plus_id = CharField(max_length=100, null=True, blank=True, db_index=True)
    google_plus_email = CharField(max_length=255, null=True, blank=True, db_index=True)
    google_plus_link = CharField(max_length=255, null=True, blank=True)
    google_plus_name = CharField(max_length=255, null=True, blank=True)
    google_plus_token = TextField(null=True, blank=True)
    google_plus_picture = CharField(max_length=255, null=True, blank=True)

    modified = DateTimeField(auto_now=True)
    deletion_attempted = DateTimeField(blank=True, null=True, db_index=True)

    score = PositiveIntegerField(default=0, db_index=True)
    score_rephoto = PositiveIntegerField(default=0, db_index=True)
    score_recent_activity = PositiveIntegerField(default=0, db_index=True)

    newsletter_consent = BooleanField(null=True)
    preferred_language = CharField(max_length=8, null=True, blank=True)
    wikimedia_commons_rephoto_upload_consent = BooleanField(null=True)

    class Meta:
        db_table = "project_profile"

    def save(self, *args, **kwargs):
        from ajapaik.ajapaik.user_middleware import is_shared_anonymous_user_id

        if not self._state.adding and is_shared_anonymous_user_id(self.user_id):
            logger.warning(
                "Blocked write to shared read-only anonymous profile (user_id=%s)",
                self.user_id,
            )
            return
        super().save(*args, **kwargs)

    @property
    def id(self):
        return self.user_id

    def is_legit(self):
        if self.user.is_active and (
                self.user.email
                or self.user.socialaccount_set.all()
                or self.user.is_superuser
                or self.user.is_staff
        ):
            return True

        return False

    @property
    def get_display_name(self):
        # Prefer explicit display_name if set and non-blank
        if self.display_name and self.display_name.strip():
            return self.display_name.strip()

        # Fall back to first + last name if either present (trimmed)
        if self.first_name or self.last_name:
            full = f"{(self.first_name or '').strip()} {(self.last_name or '').strip()}".strip()
            if full:
                return full

        # Legacy/social sources in order of preference, trimmed
        if self.google_plus_name and self.google_plus_name.strip():
            return self.google_plus_name.strip()

        if self.fb_name and self.fb_name.strip():
            return self.fb_name.strip()

        if self.google_plus_email:
            try:
                localpart = self.google_plus_email.split("@")[0].strip()
                if localpart:
                    return localpart
            except Exception:  # noqa
                pass

        return _("Anonymous user")

    @property
    def get_profile_url(self):
        return reverse("user", args=(self.id,))

    def __str__(self):
        return f"{self.get_display_name}"

    def merge_from_other(self, other):
        other.photos.update(user=self)
        other.skips.update(user=self)
        other.geotags.update(user=self)
        other.points.update(user=self)
        other.likes.update(profile=self)
        other.datings.update(profile=self)
        other.dating_confirmations.update(profile=self)

    def update_rephoto_score(self):
        photo_ids_rephotographed_by_this_user = (
            Photo.objects.filter(rephoto_of__isnull=False, user_id=self.id)
            .only("rephoto_of_id")
            .values_list("rephoto_of_id", flat=True)
        )
        original_photos = (
            Photo.objects.prefetch_related("rephotos")
            .filter(id__in=set(photo_ids_rephotographed_by_this_user))
            .prefetch_related("rephotos")
        )
        points_to_create = []
        for p in original_photos:
            rp_id_created_mapping = dict(
                p.rephotos.filter(user_id=self.id)
                .order_by("-created")
                .values_list("id", "created")
            )
            oldest_rephoto = p.rephotos.order_by("-created").first()
            oldest_rephoto_is_from_this_user = (
                    oldest_rephoto.id in rp_id_created_mapping
            )
            # First rephoto of user gets more points than subsequent ones. First Rephoto ever gets an additional 250p
            current_score = 1250 if oldest_rephoto_is_from_this_user else 1000
            points_to_create = []
            existing_points_photo_ids = Points.objects.filter(
                photo_id__in=rp_id_created_mapping, action=Points.REPHOTO
            ).values_list("photo_id", flat=True)
            for rp_id in set(rp_id_created_mapping) - set(existing_points_photo_ids):
                # Check that we have a record in the scoring table
                if not Points.objects.filter(
                        action=Points.REPHOTO, photo_id=rp_id
                ).exists():
                    points_to_create.append(
                        Points(
                            user=self,
                            action=Points.REPHOTO,
                            photo_id=rp_id,
                            points=current_score,
                            created=rp_id_created_mapping[rp_id],
                        )
                    )
                # Add 250 points for any subsequent rephotos
                current_score = 250
        Points.objects.bulk_create(points_to_create)
        self.score_rephoto = (
                self.points.filter(action=Points.REPHOTO).aggregate(Sum("points"))[
                    "points__sum"
                ]
                or 0
        )
        self.save(update_fields=["score_rephoto"])

    def set_calculated_fields(self):
        all_time_score = self.points.aggregate(Sum("points", default=0))["points__sum"]
        self.score = all_time_score
        self.save(update_fields=["score"])

    def get_preferred_language(self):
        if not self.preferred_language:
            return settings.LANGUAGES[0][0]
        else:
            return self.preferred_language


class ProfileMergeToken(Model):
    token = CharField(max_length=36)
    created = DateTimeField(auto_now_add=True)
    used = DateTimeField(null=True, blank=True)
    profile = ForeignKey(
        "ajapaik.Profile", related_name="profile_merge_tokens", on_delete=CASCADE
    )
    source_profile = ForeignKey(
        "ajapaik.Profile",
        blank=True,
        null=True,
        related_name="merged_from_profile",
        on_delete=CASCADE,
    )
    target_profile = ForeignKey(
        "ajapaik.Profile",
        blank=True,
        null=True,
        related_name="merged_into_profile",
        on_delete=CASCADE,
    )


class ProfileDisplayNameChange(Model):
    profile = ForeignKey(
        "ajapaik.Profile", related_name="display_name_changes", on_delete=CASCADE
    )
    display_name = CharField(max_length=255, null=True, blank=True)
    created = DateTimeField(auto_now_add=True, db_index=True)


def get_pseudo_slug_for_photo(description, source_key, id, created=None):
    slug = None

    if description:
        slug = "-".join(slugify(description).split("-")[:6])[:60]
    if not slug and source_key:
        slug = slugify(source_key)
    if not slug and created:
        slug = slugify(created.__format__("%Y-%m-%d"))
    if not slug:
        slug = slugify(str(id))

    return slug
