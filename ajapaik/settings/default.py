import os
import sys

TEST_RUNNER = "django.test.runner.DiscoverRunner"

gettext = lambda s: s

MESSAGE_STORAGE = "django.contrib.messages.storage.fallback.FallbackStorage"
SILENCED_SYSTEM_CHECKS = ["django_recaptcha.recaptcha_test_key_error"]
DEBUG = False

DEFER_JAVASCRIPT = False

FRONTPAGE_DEFAULT_PAGE_SIZE = 50
FRONTPAGE_DEFAULT_ALBUM_PAGE_SIZE = 50

DATING_POINTS = 150
DATING_CONFIRMATION_POINTS = 50

CURATOR_FLICKR_ENABLED = False
CURATOR_EUROPEANA_ENABLED = False

AJAPAIK_FACEBOOK_LINK = "https://www.facebook.com/ajapaik"

ABSOLUTE_PROJECT_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "../..")
)
ABSOLUTE_TEMPLATES_PATH = f"{ABSOLUTE_PROJECT_ROOT}/templates"

if ABSOLUTE_PROJECT_ROOT not in sys.path:
    sys.path.insert(0, ABSOLUTE_PROJECT_ROOT)

STATIC_ROOT = f"{ABSOLUTE_PROJECT_ROOT}/static-collected"
MEDIA_ROOT = f"{ABSOLUTE_PROJECT_ROOT}/media"
VANALINNAD_ROOT = "/home/ajapaik/vanalinnad.mooo.com"
STATIC_URL = "static/"
MEDIA_URL = "media/"

ADMIN_MEDIA_PREFIX = f"{STATIC_URL}admin/"

STATICFILES_STORAGE = "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"

STATICFILES_DIRS = (f"{ABSOLUTE_PROJECT_ROOT}/ajapaik/ajapaik/static",)

LOCALE_PATHS = (f"{ABSOLUTE_PROJECT_ROOT}/ajapaik/ajapaik/locale",)

ADMINS = (("Name Surname", "admin@example.com"),)

MANAGERS = ADMINS

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "postgres",
        "USER": "postgres",
        "PASSWORD": "postgres",
        "HOST": "db",
    }
}

FACEBOOK_APP_KEY = ""
FACEBOOK_APP_SECRET = ""

TIME_ZONE = "Europe/Tallinn"

LANGUAGE_CODE = "en"

LANGUAGES = (
    ("et", gettext("Estonian")),
    ("lv", gettext("Latvian")),
    ("lt", gettext("Lithuanian")),
    ("en", gettext("English")),
    ("fi", gettext("Finnish")),
    ("sv", gettext("Swedish")),
    ("ru", gettext("Russian")),
    ("fr", gettext("French")),
)

MODELTRANSLATION_LANGUAGES = (
    "et",
    "lv",
    "lt",
    "en",
    "ru",
    "fi",
    "sv",
    "nl",
    "de",
    "no",
)
MODELTRANSLATION_PREPOPULATE_LANGUAGE = "et"
MODELTRANSLATION_FALLBACK_LANGUAGES = {
    "default": ("en", "et"),
    "en": ("et",),
    "et": ("en",),
    "sv": ("no", "en", "et"),
    "no": ("sv", "en", "et"),
}

TARTUNLP_LANGUAGES = ("et", "lv", "lt", "en", "ru", "de", "fi")
TARTUNLP_API_URL = "https://api.tartunlp.ai/translation/v2"

# Wikibase instance for object annotation labels; its API is at <base>/w/api.php and items at <base>/wiki/<id>.
WIKIDATA_BASE_URL = "https://www.wikidata.org"

SITE_ID = 2

USE_I18N = True

USE_L10N = False

USE_TZ = True

STATICFILES_FINDERS = (
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
    "compressor.finders.CompressorFinder",
)

SECRET_KEY = "!!! paste your own secret key here !!!"

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django_hosts.middleware.HostsRequestMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "ajapaik.ajapaik.user_middleware.UserMiddleware",
    "django_user_agents.middleware.UserAgentMiddleware",
    "django_hosts.middleware.HostsResponseMiddleware",
]

DEFAULT_HOST = "www"
ROOT_HOSTCONF = "ajapaik.hosts"
ROOT_URLCONF = "ajapaik.ajapaik.urls"

WSGI_APPLICATION = "wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "OPTIONS": {
            "context_processors": (
                "django.contrib.auth.context_processors.auth",
                "django.template.context_processors.debug",
                "django.template.context_processors.i18n",
                "django.template.context_processors.media",
                "django.template.context_processors.static",
                "django.template.context_processors.tz",
                "django.template.context_processors.request",
                "django.contrib.messages.context_processors.messages",
                "ajapaik.ajapaik.context_processors.google_maps_api_key",
                "ajapaik.ajapaik.context_processors.is_user_upload",
                "ajapaik.ajapaik.context_processors.osm_tile_urls",
            ),
            "loaders": (
                (
                    "django.template.loaders.cached.Loader",
                    (
                        "django.template.loaders.filesystem.Loader",
                        "django.template.loaders.app_directories.Loader",
                        "admin_tools.template_loaders.Loader",
                    ),
                ),
            ),
        },
        "DIRS": (
            ABSOLUTE_TEMPLATES_PATH,
            "%s/ajapaik/ajapaik/templates" % ABSOLUTE_PROJECT_ROOT,
        ),
    },
]

ACCOUNT_ACTIVATION_DAYS = 7
REGISTRATION_AUTO_LOGIN = True
REGISTRATION_EMAIL_HTML = False
LOGIN_REDIRECT_URL = "/"
REGISTRATION_FORM = "ajapaik.ajapaik.forms.UserRegistrationForm"

INSTALLED_APPS = [
    "admin_tools",
    "admin_tools.theming",
    "admin_tools.menu",
    "admin_tools.dashboard",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.sites",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.admin",
    "django.contrib.sitemaps",
    "django.contrib.admindocs",
    "django.contrib.gis",
    "django_markdown2",
    "django_comments_xtd",
    "django_comments",
    "ajapaik.ajapaik",
    "django_extensions",
    "django_hosts",
    "dal",
    "dal_select2",
    "sorl.thumbnail",
    "rest_framework",
    "drf_spectacular",
    "compressor",
    "modeltranslation",
    "haystack",
    "registration",
    "bootstrap4",
    "leaflet",
    "ajapaik.ajapaik_auth",
    "ajapaik.ajapaik_comments",
    "ajapaik.ajapaik_curator",
    "ajapaik.ajapaik_datings",
    "ajapaik.ajapaik_face_recognition",
    "ajapaik.ajapaik_geotags",
    "ajapaik.ajapaik_leaderboard",
    "ajapaik.ajapaik_misc",
    "ajapaik.ajapaik_object_recognition",
    "ajapaik.ajapaik_profile",
    "ajapaik.ajapaik_similar_photos",
    "ajapaik.ajapaik_upload",
    "django_user_agents",
    "corsheaders",
    # Django allauth and related applications.
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.facebook",
    "allauth.socialaccount.providers.google",
    "ajapaik.ajapaik.socialaccount.providers.wikimedia_commons",
    "django_recaptcha",
]

# Note: Allauth login's next-parameter redirection doesn't understand wildcards in ALLOWED_HOSTS.
ALLOWED_HOSTS = [".ajapaik.ee", "127.0.0.1"]

# Allow CORS from localhost for developing
CORS_ALLOWED_ORIGIN_REGEXES = [
    # match localhost with any port
    r"^http:\/\/localhost:*([0-9]+)?$",
    r"^https:\/\/localhost:*([0-9]+)?$",
    r"^http:\/\/127.0.0.1:*([0-9]+)?$",
    r"^https:\/\/127.0.0.1:*([0-9]+)?$",
]

HAYSTACK_CONNECTIONS = {
    "default": {
        "ENGINE": "haystack.backends.solr_backend.SolrEngine",
        "URL": "http://127.0.0.1:8983/solr/collection1",
        "ADMIN_URL": "http://127.0.0.1:8983/solr/admin/cores",
    },
}

HAYSTACK_ITERATOR_LOAD_PER_QUERY = 1000
HAYSTACK_LIMIT_TO_REGISTERED_MODELS = True

AUTHENTICATION_BACKENDS = (
    "ajapaik.ajapaik.user_middleware.AuthBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
)

LOGIN_URL = "/accounts/login/"

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.DjangoModelPermissionsOrAnonReadOnly"
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.LimitOffsetPagination",
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework.authentication.BasicAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
    "EXCEPTION_HANDLER": "ajapaik.ajapaik.api.custom_exception_handler",
    "PAGE_SIZE": 100,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

# OpenAPI schema covers only the /api/v2/ endpoints; legacy v1 endpoints are excluded.
SPECTACULAR_SETTINGS = {
    "TITLE": "Ajapaik API",
    "VERSION": "2.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "PREPROCESSING_HOOKS": ["ajapaik.ajapaik.api_v2.schema.only_v2_endpoints"],
    "ENUM_NAME_OVERRIDES": {
        "DatingAccuracyEnum": "ajapaik.ajapaik.models.Dating.ACCURACY_CHOICES",
        "CommentReactionEnum": "ajapaik.ajapaik_comments.services.COMMENT_REACTIONS",
        "SubjectGenderEnum": "ajapaik.ajapaik.api_v2.annotations.serializers.GENDER_CHOICES",
        "PersonGenderEnum": "ajapaik.ajapaik.api_v2.people.serializers.PERSON_GENDER_CHOICES",
        "SceneEnum": "ajapaik.ajapaik.api_v2.photos.serializers.SCENE_CHOICES",
        "ViewpointElevationEnum": "ajapaik.ajapaik.api_v2.photos.serializers.VIEWPOINT_ELEVATION_CHOICES",
    },
}

DEFAULT_FROM_EMAIL = "info@ajapaik.ee"
# This will actually forward to errors@ajapaik.ee as per sendmail config in etc/mail/aliases
SERVER_EMAIL = "err@ajapaik.ee"
# TODO: Use django-mailgun

AJAPAIK_VALIMIMOODUL_URL = (
    "https://valimimoodul.ajapaik.ee/ajapaik-service/AjapaikService.json"
)

API_DEFAULT_NEARBY_PHOTOS_RANGE = 50000
API_DEFAULT_NEARBY_MAX_PHOTOS = 50

AJAPAIK_BENEFICIARY_NAME = "MTÜ EESTI FOTOPÄRAND"
AJAPAIK_BENEFICIARY_ACCT_SWEDBANK = "EE592200221064820403"
AJAPAIK_BENEFICIARY_ACCT_LHV = "EE217700771004367890"

COMMENTS_APP = "django_comments_xtd"
COMMENTS_XTD_MAX_THREAD_LEVEL = 1
COMMENTS_XTD_CONFIRM_EMAIL = False
COMMENTS_XTD_FORM_CLASS = "ajapaik.ajapaik.forms.CommentForm"
COMMENTS_XTD_MODEL = "ajapaik.ajapaik.models.MyXtdComment"
COMMENTS_XTD_MARKUP_FALLBACK_FILTER = "markdown"
COMMENTS_XTD_APP_MODEL_OPTIONS = {
    "ajapaik.photo": {
        "allow_flagging": True,
        "allow_feedback": True,
        "show_feedback": True,
    }
}
# FIXME: These break static images
# COMPRESS_CSS_FILTERS = ['compressor.filters.cssmin.rCSSMinFilter']
# COMPRESS_JS_FILTERS = ['compressor.filters.jsmin.JSMinFilter']

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30  # 30 days
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_DOMAIN = ".ajapaik.ee"

LEAFLET_CONFIG = {
    "PLUGINS": {
        "leaflet-fullscreen": {
            "css": "https://api.mapbox.com/mapbox.js/plugins/leaflet-fullscreen/v1.0.1/leaflet.fullscreen.css",
            "js": "https://api.mapbox.com/mapbox.js/plugins/leaflet-fullscreen/v1.0.1/Leaflet.fullscreen.min.js",
            "auto-include": True,
        },
        "leaflet-rotatedMarker": {
            "js": "/static/js/leaflet.rotatedMarker.js",
            "auto-include": True,
        },
        "leaflet-geometryutil": {
            "js": "/static/js/leaflet.geometryutil.js",
            "auto-include": True,
        },
        "easy-button": {
            "js": "/static/js/leaflet.easy-button.js",
            "auto-include": True,
        },
    }
}

# OpenStreetMap tile server URLs
# In local testing (DEBUG=True), tile.openstreetmap.de is used to prevent "Access denied" blocks.
# In production (DEBUG=False), the standard tile.openstreetmap.org server is used.
OSM_TILE_URL = (
    "https://tile.openstreetmap.de/" if DEBUG else "https://a.tile.openstreetmap.org/"
)
OSM_LEAFLET_TILE_URL = (
    "https://tile.openstreetmap.de/{z}/{x}/{y}.png"
    if DEBUG
    else "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
)

ANONYMOUS_USER_USERNAME = "_ajapaik_anonymous_readonly"
BOT_USERNAME = "search_engine_user"
BOT_USER_AGENTS = {
    "AhrefsBot",
    "AlphaBot",
    "Amazonbot",
    "anthropic-ai",
    "Applebot",
    "archive.org_bot",
    "Baiduspider",
    "bingbot",
    "BingPreview",
    "BLEXBot",
    "bot@linkfluence.com",
    "Bytespider",
    "CCBot",
    "ChatGPT-User",
    "ClaudeBot",
    "Cliqzbot",
    "curl/",
    "DataForSeoBot",
    "datagnionbot",
    "Discordbot",
    "DomainStatsBot",
    "DotBot",
    "DuckDuckBot",
    "DuckDuckBot-Https",
    "DuckDuckGo-Favicons-Bot",
    "EarwigBot",
    "ExtLinksBot",
    "Facebot",
    "facebookexternalhit",
    "Gigabot",
    "Gluten Free Crawler",
    "Go-http-client",
    "Gogolbot",
    "Google-InspectionTool",
    "Googlebot",
    "Googlebot-Image",
    "Googlebot-Video",
    "GoogleOther",
    "GPTBot",
    "HeadlessChrome",
    "Jooblebot",
    "LightPanda",
    "linkdexbot",
    "Mail.RU_Bot",
    "meta-externalagent",
    "MJ12bot",
    "moatbot",
    "MojeekBot",
    "nsrbot",
    "OAI-SearchBot",
    "OutclicksBot",
    "PerplexityBot",
    "Pinterestbot",
    "PetalBot",
    "pustkibot",
    "python-requests",
    "rogerbot",
    "SafeDNSBot",
    "ScoutJet",
    "Scrapy",
    "SemrushBot",
    "SemrushBot-BA",
    "SEOkicks",
    "SeznamBot",
    "Slackbot",
    "Slackbot-LinkExpanding",
    "Slack-ImgProxy",
    "SMTBot",
    "spbot",
    "SurdotlyBot",
    "trendictionbot0.5.0",
    "TweetmemeBot",
    "Twitterbot",
    "Uptimebot",
    "yacybot",
    "YandexBot",
    "YandexMobileBot",
    "YandexImages",
    "YandexImageResizer",
    "Wget",
}

# CACHES = {
#     'default': {
#         'BACKEND': 'redis_cache.RedisCache',
#         'LOCATION': 'redis:6379',
#         'OPTIONS': {
#             'DB': 1,
#             'PARSER_CLASS': 'redis.connection.HiredisParser',
#             'CONNECTION_POOL_CLASS': 'redis.BlockingConnectionPool',
#             'PICKLE_VERSION': -1,
#         },
#     },
# }

GENERAL_INFO_MODAL_CACHE_TTL = 86400  # 60 * 60 * 24

# allauth configuration
ACCOUNT_DEFAULT_HTTP_PROTOCOL = "https"
ACCOUNT_ADAPTER = "ajapaik.ajapaik.account_adapter.safeUrlAdapter"

# Email login/registration settings.
# This group of settings configured email confirmation obligatory for email
# registered users and optional for user registered with some social account.
ACCOUNT_USER_DISPLAY = lambda user: (
    user.profile.display_name
    if (user.profile and user.profile.display_name)
    else user.get_full_name()
)
ACCOUNT_AUTHENTICATION_METHOD = "email"
ACCOUNT_EMAIL_REQUIRED = True
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
ACCOUNT_USERNAME_REQUIRED = False
ACCOUNT_AUTHENTICATED_LOGIN_REDIRECTS = False
SOCIALACCOUNT_EMAIL_VERIFICATION = "none"
SOCIALACCOUNT_EMAIL_REQUIRED = False
SOCIALACCOUNT_QUERY_EMAIL = True
SOCIALACCOUNT_ADAPTER = "ajapaik.ajapaik.social_account_adapter.MySocialAccountAdapter"
# Autologin, after email confirmation, only works when confirming the email
# address immediately after signing up, assuming users didn’t close their
# browser or used some sort of private browsing mode.
ACCOUNT_LOGIN_ON_EMAIL_CONFIRMATION = True
ACCOUNT_SESSION_REMEMBER = True

ACCOUNT_FORMS = {
    "signup": "ajapaik.ajapaik.forms.SignupForm",
}

SOCIALACCOUNT_PROVIDERS = {
    "facebook": {
        "METHOD": "oauth2",
        "SCOPE": [
            "email",
            "public_profile",
        ],
    },
    "google": {
        "SCOPE": [
            "profile",
            "email",
        ],
        "AUTH_PARAMS": {
            "access_type": "offline",
        },
    },
    "wikimedia-commons": {
        "METHOD": "oauth2",
        "SCOPE": ["basic", "editpage", "uploadfile"],
    },
}

UA = "Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/34.0.1847.137 Safari/537.36"

if os.getenv("GITHUB_WORKFLOW"):
    pass

DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
INTERNAL_IPS = [
    # ...
    "127.0.0.1",
    # ...
]
RECAPTCHA_ENABLED = True

# IIIF 3.0 image serving via Cantaloupe + Nginx X-Accel-Redirect (Optane proxy_cache).
# Keep disabled by default so local dev / CI environments without Nginx + Cantaloupe
# continue using sorl-thumbnail. Enable in production local settings.
IIIF_THUMBNAILS_ENABLED = False
IIIF_IMAGE_PATH_PREFIX = "/iiif/3"
