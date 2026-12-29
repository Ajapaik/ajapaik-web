from allauth.socialaccount.models import SocialApp, SocialToken
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from ajapaik.ajapaik.forms import OauthDoneForm


def login_modal(request):
    requested_next = request.GET.get("next")
    if requested_next and url_has_allowed_host_and_scheme(
        requested_next,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = requested_next
    else:
        next_url = request.META.get("HTTP_REFERER", None)
    context = {
        "next": next_url,
        "type": request.GET.get("type", None),
    }
    return render(request, "authentication/_login_modal_content.html", context)


def logout(request):
    from django.contrib.auth import logout

    logout(request)

    if "HTTP_REFERER" in request.META:
        return redirect(request.META["HTTP_REFERER"])

    return redirect("/")


def oauthdone(request):
    user = request.user
    form = OauthDoneForm(request.GET)
    if form.is_valid():
        if user.is_anonymous:
            return HttpResponse("No user found", status=404)

        provider = form.cleaned_data["provider"]
        allowed_providers = ["facebook", "google", "wikimedia-commons"]
        if provider not in allowed_providers:
            return HttpResponse(
                "Provider not in allowed providers." + provider, status=404
            )

        app = SocialApp.objects.get_current(provider)

        if not app:
            return HttpResponse("Provider " + provider + " not found.", status=404)

        social_token = SocialToken.objects.get(account__user_id=user.id, app=app)
        if not social_token:
            return HttpResponse("Token not found.", status=404)

        token = social_token.token
        context = {"route": "/login", "provider": provider, "token": token}
        return render(request, "socialaccount/oauthdone.html", context)

    return HttpResponse("No user found", status=404)
