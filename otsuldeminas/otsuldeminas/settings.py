import os
import environ
from pathlib import Path
from django.templatetags.static import static

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(DEBUG=(bool, False))

environ.Env.read_env(os.path.join(BASE_DIR, ".env"))

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")

ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["127.0.0.1", "localhost"])

MEDIA_URL = "/_media/"
MEDIA_ROOT = BASE_DIR / "_media"

INSTALLED_APPS = [
	"unfold",
	"django.contrib.admin",
	"django.contrib.auth",
	"django.contrib.contenttypes",
	"django.contrib.sessions",
	"django.contrib.messages",
	"django.contrib.staticfiles",
	"django_filters",
	"django_celery_beat",
	"django_celery_results",
	"django_extensions",
	"django_ckeditor_5",
	"etl",
	"rais",
	"cadastros",
	"receita_federal",
	"caged",
	"api",
	"website_backend",
	"rest_framework",
	"schema_viewer",
	"drf_spectacular",
	"corsheaders",
]

LOCAL_FRONTEND_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]
CONFIGURED_CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])
CORS_ALLOWED_ORIGINS = list(
	dict.fromkeys(
		[
			*LOCAL_FRONTEND_ORIGINS,
			*env.list("CORS_ALLOWED_ORIGINS", default=[]),
			*CONFIGURED_CSRF_TRUSTED_ORIGINS,
		]
	)
)
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_CREDENTIALS = True

MIDDLEWARE = [
	"django.middleware.security.SecurityMiddleware",
	"django.contrib.sessions.middleware.SessionMiddleware",
	"corsheaders.middleware.CorsMiddleware",
	"django.middleware.common.CommonMiddleware",
	"django.middleware.csrf.CsrfViewMiddleware",
	"django.contrib.auth.middleware.AuthenticationMiddleware",
	"django.contrib.messages.middleware.MessageMiddleware",
	"django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "otsuldeminas.urls"

TEMPLATES = [
	{
		"BACKEND": "django.template.backends.django.DjangoTemplates",
		"DIRS": [],
		"APP_DIRS": True,
		"OPTIONS": {
			"context_processors": [
				"django.template.context_processors.request",
				"django.contrib.auth.context_processors.auth",
				"django.contrib.messages.context_processors.messages",
			],
		},
	},
]

WSGI_APPLICATION = "otsuldeminas.wsgi.application"

DATABASES = {
	"default": {
		"ENGINE": "django.db.backends.postgresql",
		"NAME": os.getenv("DB_NAME"),
		"USER": os.getenv("DB_USER"),
		"PASSWORD": os.getenv("DB_PASSWORD"),
		"HOST": os.getenv("DB_HOST", "localhost"),
		"PORT": os.getenv("DB_PORT", "5432"),
	}
}


AUTH_PASSWORD_VALIDATORS = [
	{
		"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
	},
	{
		"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
	},
	{
		"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
	},
	{
		"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
	},
]


LANGUAGE_CODE = "en-us"

TIME_ZONE = "America/Sao_Paulo"

USE_I18N = True

USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

STATICFILES_DIRS = [
	BASE_DIR / "static",
]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CELERY_BROKER_URL = os.getenv("REDIS_URL")
CELERY_RESULT_BACKEND = "django-db"

CELERY_TIMEZONE = "America/Sao_Paulo"
CELERY_ENABLE_UTC = True
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
# Periodic tasks are seeded via etl/schedule_defaults.py (migration 0003) and managed in DB
# so runtime edits from /coordenacao persist across Celery Beat restarts.
CELERY_BEAT_SCHEDULE = {}


REST_FRAMEWORK = {
	"DEFAULT_PAGINATION_CLASS": "website_backend.pagination.StandardPageNumberPagination",
	"PAGE_SIZE": 20,
	"DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
	"DEFAULT_THROTTLE_CLASSES": [
		"rest_framework.throttling.AnonRateThrottle",
		"rest_framework.throttling.UserRateThrottle",
	],
	"DEFAULT_THROTTLE_RATES": {
		"anon": "300/minute",
		"user": "600/minute",
		"solicitacoes": "20/hour",
	},
}

CKEDITOR_5_CONFIGS = {
	"default": {
		"toolbar": [
			"heading",
			"|",
			"bold",
			"italic",
			"underline",
			"link",
			"imageUpload",
			"bulletedList",
			"numberedList",
			"blockQuote",
			"insertTable",
			"undo",
			"redo",
		],
		"language": {"ui": "pt-br", "content": "pt-br"},
	},
}

CSRF_TRUSTED_ORIGINS = list(
	dict.fromkeys(
		[
			*LOCAL_FRONTEND_ORIGINS,
			*CORS_ALLOWED_ORIGINS,
			*CONFIGURED_CSRF_TRUSTED_ORIGINS,
		]
	)
)
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SECURE = env.bool("CSRF_COOKIE_SECURE", default=not DEBUG)
CSRF_COOKIE_SAMESITE = env("CSRF_COOKIE_SAMESITE", default="Lax")
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = env.bool("SESSION_COOKIE_SECURE", default=not DEBUG)
SESSION_COOKIE_SAMESITE = env("SESSION_COOKIE_SAMESITE", default="Lax")
SESSION_COOKIE_AGE = 60 * 60 * 8
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"

UNFOLD = {
	"SITE_TITLE": "Plataforma de Engenharia de Dados — Observatório Regional do Turismo",
	"SITE_HEADER": "Observatório Regional",
	"SITE_URL": "/",
	"COLORS": {
		"primary": {
			50: "240 253 244",
			100: "220 252 231",
			200: "187 247 208",
			300: "134 239 172",
			400: "74 222 128",
			500: "0 156 59",
			600: "0 130 50",
			700: "0 100 40",
			800: "0 75 30",
			900: "0 55 22",
			950: "0 35 14",
		},
	},
	"SITE_ICON": {
		"light": lambda request: static("img/logo.png"),
		"dark": lambda request: static("img/logo.png"),
	},
	"SITE_FAVICONS": [
		{
			"rel": "icon",
			"sizes": "any",
			"type": "image/png",
			"href": lambda request: static("img/logo.png"),
		},
	],
	"STYLES": [
		lambda request: static("css/admin.css"),
	],
}

EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_USE_TLS = True

EMAIL_HOST_USER = env("EMAIL_HOST_USER")  # os.getenv("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD")

DEFAULT_FROM_EMAIL = EMAIL_HOST_USER
EMAIL_NOTIFICATION_TO = env("EMAIL_NOTIFICATION_TO", default=EMAIL_HOST_USER)
CONTACT_NOTIFICATION_EMAIL = env("CONTACT_NOTIFICATION_EMAIL", default="observatoriodoturismomg@gmail.com")
FRONTEND_URL = env("FRONTEND_URL", default="")
