import json

import requests
from django.conf import settings

WIKIDATA_ACTION_TRANSLATE = "wbgetentities"
WIKIDATA_FORMAT = "json"

TRANSLATIONS_IN_USE = "et|ru|en"
FALLBACK_TRANSLATION = "en"


def get_api_url() -> str:
    return f"{settings.WIKIDATA_BASE_URL.rstrip('/')}/w/api.php"


def get_item_url(item_id: str) -> str:
    return f"{settings.WIKIDATA_BASE_URL.rstrip('/')}/wiki/{item_id}"


def get_label_translation(label_id):
    global WIKIDATA_FORMAT, WIKIDATA_ACTION_TRANSLATE, FALLBACK_TRANSLATION

    params = {
        "action": WIKIDATA_ACTION_TRANSLATE,
        "format": WIKIDATA_FORMAT,
        "ids": label_id,
        "languages": TRANSLATIONS_IN_USE,
        "origin": "*",
        "props": "labels",
    }

    result = requests.get(url=get_api_url(), params=params)

    translations = result.json()["entities"][label_id]["labels"]

    def get_translation(language):
        has_language_translation = language in translations

        if has_language_translation:
            return translations[language]["value"]
        elif FALLBACK_TRANSLATION in translations:
            return translations[FALLBACK_TRANSLATION]["value"]
        elif "et" in translations:
            return translations["et"]["value"]
        elif "ru" in translations:
            return translations["ru"]["value"]

    return json.dumps(
        {
            "en": get_translation("en"),
            "et": get_translation("et"),
            "ru": get_translation("ru"),
        }
    ).__str__()
