from dataclasses import dataclass, fields

from allauth.account import app_settings as account_settings
from allauth.account.adapter import get_adapter
from allauth.account.forms import LoginForm, ResetPasswordForm
from allauth.account.forms import SignupForm as AllauthSignupForm
from allauth.account.utils import complete_signup
from allauth.utils import get_form_class
from django import forms
from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, AnonymousUser, User
from django.db import transaction
from django.db.models import Sum
from django.http import HttpRequest
from django.utils.translation import get_language

from ajapaik.ajapaik.decorators import _is_registered_user
from ajapaik.ajapaik.models import (
    Dating,
    GeoTag,
    ImageSimilaritySuggestion,
    MyXtdComment,
    Photo,
    PhotoLike,
    PhotoSceneSuggestion,
    PhotoViewpointElevationSuggestion,
    Profile,
    ProfileDisplayNameChange,
    ProfileMergeToken,
    Transcription,
)
from ajapaik.ajapaik_face_recognition.models import FaceRecognitionRectangle
from ajapaik.ajapaik_object_recognition.models import ObjectDetectionAnnotation


@dataclass(frozen=True)
class CurrentSession:
    """The visitor of the current request, as the frontend needs to know it."""

    language: str
    profile: Profile | None

    @property
    def is_authenticated(self) -> bool:
        return self.profile is not None


@dataclass(frozen=True)
class Credentials:
    email: str
    password: str


@dataclass(frozen=True)
class NewAccount:
    email: str
    first_name: str
    last_name: str
    password: str
    captcha: str = ""


@dataclass(frozen=True)
class ProfileSettingsChanges:
    """Settings to change; ``None`` leaves a setting unchanged."""

    display_name: str | None = None
    preferred_language: str | None = None
    newsletter_consent: bool | None = None
    wikimedia_commons_rephoto_upload_consent: bool | None = None


class AccountFormInvalid(Exception):
    """An allauth form rejected the input. ``errors`` maps field names to messages."""

    def __init__(self, errors: dict[str, list[str]]) -> None:
        super().__init__(errors)
        self.errors = errors


class EmailNotVerified(Exception):
    """The password was correct, but the e-mail address is not verified yet.

    allauth has (re)sent the verification e-mail and the user is not logged in.
    """


def get_current_session(user: AbstractBaseUser | AnonymousUser) -> CurrentSession:
    """Session of ``user``. Anonymous visitors and unregistered pseudo users have no profile."""
    profile = user.profile if _is_registered_user(user) else None
    return CurrentSession(language=get_language() or settings.LANGUAGE_CODE, profile=profile)


def _form_errors(form: forms.Form, renamed_fields: dict[str, str]) -> dict[str, list[str]]:
    errors: dict[str, list[str]] = {}
    for field, messages in form.errors.items():
        errors.setdefault(renamed_fields.get(field, field), []).extend(str(message) for message in messages)
    return errors


def log_in(request: HttpRequest, credentials: Credentials) -> User:
    """Log in with e-mail and password, using allauth's rules and login attempt limits.

    Raises ``AccountFormInvalid`` or ``EmailNotVerified``.
    """
    form = LoginForm(
        data={"login": credentials.email, "password": credentials.password},
        request=request,
    )
    if not form.is_valid():
        raise AccountFormInvalid(_form_errors(form, {"login": "email"}))
    form.login(request)
    if request.user.pk != form.user.pk:
        raise EmailNotVerified
    return form.user


def log_out(request: HttpRequest) -> None:
    get_adapter(request).logout(request)


def sign_up(request: HttpRequest, new_account: NewAccount) -> User:
    """Create an account with the signup form configured for allauth, then send the verification e-mail.

    The user is logged in only if e-mail verification is not mandatory. Raises ``AccountFormInvalid``.
    """
    form_class = get_form_class(account_settings.FORMS, "signup", AllauthSignupForm)
    form = form_class(
        data={
            "email": new_account.email,
            "first_name": new_account.first_name,
            "last_name": new_account.last_name,
            "password1": new_account.password,
            "password2": new_account.password,
            "g-recaptcha-response": new_account.captcha,
        }
    )
    if not form.is_valid():
        raise AccountFormInvalid(_form_errors(form, {"password1": "password", "password2": "password"}))
    with transaction.atomic():
        user = form.save(request)
    complete_signup(request, user, account_settings.EMAIL_VERIFICATION, None)
    return user


def request_password_reset(request: HttpRequest, email: str) -> None:
    """Send a password reset e-mail. Does not reveal whether an account exists for ``email``."""
    form = ResetPasswordForm(data={"email": email})
    if form.is_valid():
        form.save(request)


def update_profile_settings(profile: Profile, changes: ProfileSettingsChanges) -> Profile:
    """Apply ``changes`` to ``profile``. Display name changes are also recorded in their history."""
    changed_fields = [field.name for field in fields(changes) if getattr(changes, field.name) is not None]
    if not changed_fields:
        return profile
    with transaction.atomic():
        for field_name in changed_fields:
            setattr(profile, field_name, getattr(changes, field_name))
        profile.save(update_fields=[*changed_fields, "modified"])
        if changes.display_name is not None:
            ProfileDisplayNameChange.objects.create(profile=profile, display_name=changes.display_name)
    return profile


@dataclass(frozen=True)
class ProfileContributions:
    """What a user has contributed; most counts are of distinct photos."""

    commented_photos: int
    uploaded_photos: int
    dated_photos: int
    face_annotations: int
    face_annotated_photos: int
    geotagged_photos: int
    confirmed_photo_locations: int
    object_annotations: int
    object_annotated_photos: int
    liked_photos: int
    categorized_photos: int
    rephotos: int
    rephotographed_photos: int
    similar_photo_suggestions: int
    transcribed_photos: int

    @property
    def action_count(self) -> int:
        """All contributions as the profile page counts them; a rephoto counts twice."""
        return (
            self.commented_photos
            + self.transcribed_photos
            + self.object_annotations
            + self.face_annotations
            + self.uploaded_photos
            + self.geotagged_photos
            + 2 * self.rephotos
            + self.dated_photos
            + self.similar_photo_suggestions
            + self.confirmed_photo_locations
            + self.liked_photos
            + self.categorized_photos
        )


def get_merged_profile_id(profile_id: int) -> int | None:
    """The profile that ``profile_id`` was merged into, if it was."""
    token = (
        ProfileMergeToken.objects.filter(source_profile_id=profile_id, used__isnull=False).order_by("used").first()
    )
    return token.target_profile_id if token is not None else None


def get_profile_points(profile: Profile) -> int:
    return profile.points.aggregate(total=Sum("points"))["total"] or 0


def get_profile_contributions(profile: Profile) -> ProfileContributions:
    if profile.user.is_anonymous:
        commented_photos = 0
    else:
        commented_photos = (
            MyXtdComment.objects.filter(is_removed=False, user_id=profile.id)
            .order_by("object_pk")
            .distinct("object_pk")
            .count()
        )
    geotags = GeoTag.objects.filter(user_id=profile.id)
    rephotos = Photo.objects.filter(user_id=profile.id, rephoto_of__isnull=False)
    face_annotations = FaceRecognitionRectangle.objects.filter(user_id=profile.id)
    object_annotations = ObjectDetectionAnnotation.objects.filter(user_id=profile.id)
    viewpoint_elevation_photo_ids = (
        PhotoViewpointElevationSuggestion.objects.filter(proposer_id=profile.id)
        .distinct("photo")
        .values_list("photo_id", flat=True)
    )
    # A photo with both a scene and a viewpoint elevation suggestion is counted once.
    scene_photo_count = (
        PhotoSceneSuggestion.objects.filter(proposer_id=profile.id)
        .distinct("photo")
        .exclude(photo_id__in=viewpoint_elevation_photo_ids)
        .count()
    )
    return ProfileContributions(
        commented_photos=commented_photos,
        uploaded_photos=Photo.objects.filter(user_id=profile.id, rephoto_of__isnull=True).count(),
        dated_photos=Dating.objects.filter(profile_id=profile.id).distinct("photo").count(),
        face_annotations=face_annotations.count(),
        face_annotated_photos=face_annotations.distinct("photo").count(),
        geotagged_photos=geotags.exclude(type=GeoTag.CONFIRMATION).distinct("photo").count(),
        confirmed_photo_locations=geotags.filter(type=GeoTag.CONFIRMATION).distinct("photo").count(),
        object_annotations=object_annotations.count(),
        object_annotated_photos=object_annotations.distinct("photo").count(),
        liked_photos=PhotoLike.objects.filter(profile_id=profile.id).distinct("photo").count(),
        categorized_photos=scene_photo_count + len(viewpoint_elevation_photo_ids),
        rephotos=rephotos.count(),
        rephotographed_photos=rephotos.order_by("rephoto_of_id").distinct("rephoto_of_id").count(),
        similar_photo_suggestions=ImageSimilaritySuggestion.objects.filter(proposer=profile)
        .distinct("image_similarity")
        .count(),
        transcribed_photos=Transcription.objects.filter(user=profile).distinct("photo").count(),
    )


@dataclass(frozen=True)
class ProfileSummary:
    profile: Profile
    points: int
    contributions: ProfileContributions


def get_profile_summary(profile_id: int) -> ProfileSummary | None:
    """The public profile page of a user, or of the profile it was merged into; None if not found."""
    profile_id = get_merged_profile_id(profile_id) or profile_id
    profile = Profile.objects.select_related("user").filter(pk=profile_id).first()
    if profile is None:
        return None
    return ProfileSummary(
        profile=profile, points=get_profile_points(profile), contributions=get_profile_contributions(profile)
    )

