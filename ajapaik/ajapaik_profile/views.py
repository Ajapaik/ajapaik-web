import datetime
from uuid import uuid4

from allauth.account.forms import AddEmailForm, ChangePasswordForm, SetPasswordForm
from allauth.account.views import EmailView, PasswordChangeView, PasswordSetView
from allauth.socialaccount.forms import DisconnectForm
from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.views import ConnectionsView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.translation import gettext as _

from ajapaik.ajapaik.decorators import (
    _is_registered_user,
    registered_login_required,
)
from ajapaik.ajapaik.forms import RephotoUploadSettingsForm
from ajapaik.ajapaik.models import (
    Profile,
    ProfileMergeToken,
)
from ajapaik.ajapaik_profile.forms import ChangeDisplayNameForm, UserSettingsForm
from ajapaik.ajapaik_profile.services import (
    get_merged_profile_id,
    get_profile_contributions,
    get_profile_points,
)


def user(request, user_id):
    merged_profile_id = get_merged_profile_id(user_id)
    if merged_profile_id is not None:
        return redirect("user", user_id=merged_profile_id)

    current_profile = request.get_user().profile
    profile = get_object_or_404(Profile, pk=user_id)
    is_current_user = _is_registered_user(request.user) and current_profile == profile
    contributions = get_profile_contributions(profile)

    context = {
        "actions": contributions.action_count,
        "commented_pictures": contributions.commented_photos,
        "curated_pictures": contributions.uploaded_photos,
        "datings": contributions.dated_photos,
        "face_annotations": contributions.face_annotations,
        "face_annotations_pictures": contributions.face_annotated_photos,
        "favorites_link": "/?order1=time&order2=added&page=1&myLikes=1",
        "geotag_confirmations": contributions.confirmed_photo_locations,
        "geotagged_pictures": contributions.geotagged_photos,
        "is_current_user": is_current_user,
        "object_annotations": contributions.object_annotations,
        "object_annotations_pictures": contributions.object_annotated_photos,
        "photo_likes": contributions.liked_photos,
        "photo_suggestions": contributions.categorized_photos,
        "profile": profile,
        "rephotographed_pictures": contributions.rephotographed_photos,
        "rephotos_link": f"/photos/?rephotosBy={profile.user_id!s}&order1=time&order2=rephotos",
        "rephotos": contributions.rephotos,
        "similar_pictures": contributions.similar_photo_suggestions,
        "transcriptions": contributions.transcribed_photos,
        "user_points": get_profile_points(profile),
    }

    return render(request, "user/user.html", context)


def user_settings_modal(request):
    form = None
    if hasattr(request.user, "profile"):
        form = UserSettingsForm(
            data={
                "preferred_language": request.user.profile.preferred_language,
                "newsletter_consent": request.user.profile.newsletter_consent,
            }
        )
    context = {"form": form, "isModal": True}

    return render(request, "user/settings/_user_settings_modal_content.html", context)


def user_settings(request):
    profile: Profile | None = (
        hasattr(request.user, "profile") and request.user.profile or None
    )
    if not profile:
        return render(request, "user/settings/user_settings.html", context={})

    invalid = False
    initial = False
    user_settings_form = UserSettingsForm(
        data={
            "preferred_language": profile.preferred_language,
            "newsletter_consent": profile.newsletter_consent,
        }
    )

    context = {"profile": profile}
    token = request.GET.get("token")
    if token:
        token = ProfileMergeToken.objects.filter(
            token=token,
            used=None,
            created__gte=datetime.date.today() - datetime.timedelta(hours=1),
        ).first()
    else:
        initial = True

    if token is None:
        invalid = not initial
        if profile.is_legit():
            token = ProfileMergeToken.objects.create(
                token=str(uuid4()), profile=profile
            )
            token.save()
        else:
            context["next"] = request.path
    else:
        context["token_profile_social_accounts"] = SocialAccount.objects.filter(
            user_id=token.profile.user_id
        )
        context["link"] = reverse("user", args=(token.profile_id))

    context["next"] = f"{request.path}?token={token.token}"
    display_name_form = ChangeDisplayNameForm(
        data={"display_name": profile.display_name}
    )
    show_accordion = not invalid and profile.is_legit and not initial
    social_account_form = DisconnectForm(request=request)

    if request.user.has_usable_password():
        password_accordion = {
            "id": 4,
            "heading": _("Change password"),
            "template": "account/password_change_form.html",
            "form": ChangePasswordForm(),
        }
    else:
        password_accordion = {
            "id": 4,
            "heading": "Set password",
            "template": "account/password_set_form.html",
            "form": SetPasswordForm(),
        }
    context["accordions"] = [
        {
            "id": 1,
            "heading": _("Change display name"),
            "template": "user/display_name/change_display_name.html",
            "form": display_name_form,
        },
        {
            "id": 2,
            "heading": _("Newsletter and language settings"),
            "template": "user/settings/_user_settings_modal_content.html",
            "form": user_settings_form,
        },
        {
            "id": 3,
            "heading": _("E-mail addresses"),
            "template": "account/email_content.html",
            "form": AddEmailForm(),
        },
        password_accordion,
        {
            "id": 5,
            "heading": _("Account Connections"),
            "template": "socialaccount/connections_content.html",
            "form": social_account_form,
        },
        {
            "id": 6,
            "heading": _("Merge another Ajapaik account with current one"),
            "template": "user/merge/merge_accounts.html",
            "form": None,
            "show_merge_section": bool(token),
        },
    ]
    return render(
        request,
        "user/settings/user_settings.html",
        {
            **context,
            "invalid": invalid,
            "initial": initial,
            "show_accordion": show_accordion,
            "me": reverse("me"),
            "profile_social_accounts": SocialAccount.objects.filter(
                user_id=request.user.id
            ),
            "token": token,
        },
    )

    return render(request, "user/display_name/change_display_name.html", context)


def merge_accounts(request):
    context = {}
    token = request.GET.get("token")
    if hasattr(request.user, "profile"):
        context["profile"] = request.user.profile
    if token is None:
        if "profile" in context and request.user.profile.is_legit():
            token = ProfileMergeToken(token=str(uuid4()), profile=request.user.profile)
            token.save()
        context["initial"] = True
    else:
        token = ProfileMergeToken.objects.filter(
            token=token,
            used=None,
            created__gte=datetime.date.today() - datetime.timedelta(hours=1),
        ).first()
        if token is None:
            context["invalid"] = True
            if "profile" in context and request.user.profile.is_legit():
                token = ProfileMergeToken(
                    token=str(uuid4()), profile=request.user.profile
                )
                token.save()
            else:
                context["next"] = request.path
        else:
            context["token_profile_social_accounts"] = SocialAccount.objects.filter(
                user_id=token.profile.user_id
            )
            context["link"] = reverse("user", args=(token.profile_id,))
    if token and token.token:
        context["next"] = f"{request.path}?token={token.token}"
    context["me"] = reverse("me")
    context["profile_social_accounts"] = SocialAccount.objects.filter(
        user_id=request.user.id
    )
    context["token"] = token

    return render(request, "user/merge/merge_accounts.html", context)


@registered_login_required
def me(request):
    return redirect("user", user_id=request.get_user().profile.id)


class MyPasswordSetView(LoginRequiredMixin, PasswordSetView):
    success_url = reverse_lazy("user_settings")


class MyPasswordChangeView(LoginRequiredMixin, PasswordChangeView):
    success_url = reverse_lazy("user_settings")


class MyConnectionsView(LoginRequiredMixin, ConnectionsView):
    success_url = reverse_lazy("user_settings")


class MyEmailView(LoginRequiredMixin, EmailView):
    success_url = reverse_lazy("user_settings")


def rephoto_upload_settings_modal(request):
    form = None
    if hasattr(request.user, "profile"):
        profile = request.user.profile
        form = RephotoUploadSettingsForm(
            data={
                "wikimedia_commons_rephoto_upload_consent": profile.wikimedia_commons_rephoto_upload_consent
            }
        )

    context = {"form": form, "isModal": True}

    return render(
        request, "rephoto_upload/_rephoto_upload_settings_modal_content.html", context
    )
