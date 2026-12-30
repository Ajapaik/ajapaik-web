import json
from io import StringIO
from pathlib import Path

import pytest
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.contrib.sites.models import Site
from django.core.management import call_command
from django.utils import timezone
from django.utils.crypto import get_random_string

from ajapaik.ajapaik.models import MyXtdComment, Photo
from ajapaik.ajapaik_comments.utils import convert_raw_urls_to_markdown


def _make_photo(description: str = "Comment target photo") -> Photo:
    photo = Photo(description=description)
    photo.light_save()
    return photo


def _make_user(username: str = "commenter") -> User:
    return User.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=get_random_string(16),
    )


def _create_comment(photo: Photo, user: User, text: str) -> MyXtdComment:
    site, _ = Site.objects.get_or_create(
        id=1, defaults={"domain": "ajapaik.ee", "name": "Ajapaik"}
    )
    ct = ContentType.objects.get_for_model(Photo)
    return MyXtdComment.objects.create(
        content_type=ct,
        object_pk=str(photo.pk),
        site=site,
        user=user,
        user_name=user.username,
        user_email=user.email,
        comment=text,
        submit_date=timezone.now(),
        is_public=True,
        is_removed=False,
    )


# ---------------------------------------------------------------------------
# Pure URL conversion unit tests
# ---------------------------------------------------------------------------


def test_raw_https_and_www_urls() -> None:
    text = "Kas ka Suurupi?\nhttps://ajapaik.ee/photo/71006/vaade-suurupi-tuletornile/"
    converted, modified = convert_raw_urls_to_markdown(text)
    assert modified is True
    assert converted == (
        "Kas ka Suurupi?\n"
        "[https://ajapaik.ee/photo/71006/vaade-suurupi-tuletornile/]"
        "(https://ajapaik.ee/photo/71006/vaade-suurupi-tuletornile/)"
    )

    # Idempotency: converting again leaves text untouched
    converted_again, modified_again = convert_raw_urls_to_markdown(converted)
    assert modified_again is False
    assert converted_again == converted

    www_converted, www_mod = convert_raw_urls_to_markdown("Vaata www.geni.com/people/test")
    assert www_mod is True
    assert www_converted == "Vaata [www.geni.com/people/test](https://www.geni.com/people/test)"


def test_trailing_punctuation_and_parentheses() -> None:
    text = "Lauses punkt: https://ajapaik.ee/photo/123/. Ja koma: https://ajapaik.ee/photo/456/, vaata siit."
    converted, modified = convert_raw_urls_to_markdown(text)
    assert modified is True
    assert converted == (
        "Lauses punkt: [https://ajapaik.ee/photo/123/](https://ajapaik.ee/photo/123/). "
        "Ja koma: [https://ajapaik.ee/photo/456/](https://ajapaik.ee/photo/456/), vaata siit."
    )

    p_conv, p_mod = convert_raw_urls_to_markdown("(vt https://ajapaik.ee/photo/789/)")
    assert p_mod is True
    assert p_conv == "(vt [https://ajapaik.ee/photo/789/](https://ajapaik.ee/photo/789/))"


def test_wikipedia_balanced_parentheses() -> None:
    wiki_text = "Vaata https://et.wikipedia.org/wiki/Tallinn_(laev) artiklit."
    converted, modified = convert_raw_urls_to_markdown(wiki_text)
    assert modified is True
    assert converted == (
        "Vaata [https://et.wikipedia.org/wiki/Tallinn_(laev)]"
        "(https://et.wikipedia.org/wiki/Tallinn_(laev)) artiklit."
    )

    wrapped = "(vt https://et.wikipedia.org/wiki/Tallinn_(laev))"
    wrapped_conv, wrapped_mod = convert_raw_urls_to_markdown(wrapped)
    assert wrapped_mod is True
    assert wrapped_conv == (
        "(vt [https://et.wikipedia.org/wiki/Tallinn_(laev)]"
        "(https://et.wikipedia.org/wiki/Tallinn_(laev)))"
    )


def test_existing_markdown_autolink_code_and_html_preserved() -> None:
    unchanged_samples = (
        "",
        None,
        "See on tavaline kommentaar ilma ühegi lingita.",
        "Vaata [Ajapaik](https://ajapaik.ee/photo/1/) linki.",
        "Siin on pilt: ![Näide](https://ajapaik.ee/thumb.jpg)",
        "Klikitav pilt: [![Pisipilt](https://ajapaik.ee/thumb.jpg)](https://ajapaik.ee/photo/1/)",
        "Autolink: <https://ajapaik.ee/photo/1/>",
        "Kasuta käsku `curl https://ajapaik.ee/api/` terminalis.",
        "```\nhttps://ajapaik.ee/in-fenced-block/\n```",
        '<a href="https://ajapaik.ee/">Ajapaik</a>',
    )
    for sample in unchanged_samples:
        converted, modified = convert_raw_urls_to_markdown(sample)
        assert modified is False
        assert converted == sample


# ---------------------------------------------------------------------------
# Model save() & management command DB tests
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_myxtdcomment_save_auto_converts_raw_url_and_updates_update_fields() -> None:
    user = _make_user("comment_save_user")
    photo = _make_photo()

    comment = _create_comment(photo, user, "Allikas: https://ajapaik.ee/photo/42/")
    comment.refresh_from_db()
    assert comment.comment == "Allikas: [https://ajapaik.ee/photo/42/](https://ajapaik.ee/photo/42/)"

    photo.refresh_from_db()
    assert photo.comment_count == 1

    # Simulate legacy raw URL updated directly in DB, then save(update_fields=[...])
    MyXtdComment.objects.filter(pk=comment.pk).update(
        comment="Uus viide: https://www.ra.ee/fotis/123"
    )
    comment.refresh_from_db()
    comment.save(update_fields=["is_public"])
    comment.refresh_from_db()
    assert comment.comment == (
        "Uus viide: [https://www.ra.ee/fotis/123](https://www.ra.ee/fotis/123)"
    )


@pytest.mark.django_db
def test_convert_comment_urls_command_dry_run_and_apply(tmp_path: Path) -> None:
    user = _make_user("comment_cmd_user")
    photo = _make_photo()

    c1 = _create_comment(photo, user, "Plain text 1")
    c2 = _create_comment(photo, user, "Plain text 2")

    # Inject legacy raw URLs bypassing save()
    MyXtdComment.objects.filter(pk=c1.pk).update(
        comment="Vaata https://ajapaik.ee/photo/100/"
    )
    MyXtdComment.objects.filter(pk=c2.pk).update(
        comment="Vaata https://ajapaik.ee/photo/200/"
    )

    dry_backup = tmp_path / "dry_backup.json"
    dry_out = StringIO()
    call_command(
        "convert_comment_urls_to_markdown",
        dry_run=True,
        backup_file=str(dry_backup),
        stdout=dry_out,
    )
    assert "DRY RUN MODE" in dry_out.getvalue()
    assert dry_backup.exists()
    backup_entries = json.loads(dry_backup.read_text(encoding="utf-8"))
    assert len(backup_entries) == 2

    # DB must remain untouched after dry-run
    c1.refresh_from_db()
    assert c1.comment == "Vaata https://ajapaik.ee/photo/100/"

    # Apply only to c1 via --comment-id
    real_backup = tmp_path / "real_backup.json"
    apply_out = StringIO()
    call_command(
        "convert_comment_urls_to_markdown",
        comment_id=c1.pk,
        backup_file=str(real_backup),
        stdout=apply_out,
    )
    assert "Successfully updated 1 comments!" in apply_out.getvalue()

    c1.refresh_from_db()
    c2.refresh_from_db()
    assert c1.comment == (
        "Vaata [https://ajapaik.ee/photo/100/](https://ajapaik.ee/photo/100/)"
    )
    assert c2.comment == "Vaata https://ajapaik.ee/photo/200/"
