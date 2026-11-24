import json

from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .models import Cidade, GestorCidade, GestorIGR

LOGIN_RATE_LIMIT_MAX_ATTEMPTS = 10
LOGIN_RATE_LIMIT_WINDOW_SECONDS = 300


def get_manager_scopes(user):
	try:
		cidade = user.gestor_cidade.cidade
	except GestorCidade.DoesNotExist:
		cidade = None

	try:
		igr = user.gestor_igr.igr
	except GestorIGR.DoesNotExist:
		igr = None

	return cidade, igr


def get_manager_allowed_cities(user):
	cidade, igr = get_manager_scopes(user)
	if cidade is not None and igr is not None:
		return Cidade.objects.filter(pk=cidade.pk) | Cidade.objects.filter(igr_id=igr.pk)
	if cidade is not None:
		return Cidade.objects.filter(pk=cidade.pk)
	if igr is not None:
		return Cidade.objects.filter(igr_id=igr.pk)
	return Cidade.objects.none()


def manager_payload(user):
	cidade, igr = get_manager_scopes(user)
	scopes = []
	if cidade is not None:
		scopes.append(
			{
				"type": "cidade",
				"id": cidade.pk,
				"name": cidade.name,
				"slug": cidade.slug,
			}
		)
	if igr is not None:
		scopes.append(
			{
				"type": "igr",
				"id": igr.pk,
				"name": igr.name,
				"slug": igr.slug,
			}
		)
	cities = [
		{"id": c.pk, "name": c.name, "slug": c.slug} for c in get_manager_allowed_cities(user).order_by("name").distinct()
	]
	return {
		"username": user.get_username(),
		"is_superuser": bool(user.is_superuser),
		"scopes": scopes,
		"cities": cities,
	}


def _has_portal_access(user) -> bool:
	return bool(user.is_superuser or any(get_manager_scopes(user)))


def _client_ip(request) -> str:
	forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
	if forwarded_for:
		return forwarded_for.split(",")[0].strip()
	return request.META.get("REMOTE_ADDR", "unknown")


def _login_throttle_keys(request, username: str) -> tuple[str, str]:
	ip = _client_ip(request)
	return (
		f"auth_login_fail:ip:{ip}",
		f"auth_login_fail:user:{ip}:{username.lower()}",
	)


@ensure_csrf_cookie
@require_GET
def csrf_token(request):
	return JsonResponse({"csrfToken": get_token(request)})


@require_POST
@csrf_protect
def manager_login(request):
	try:
		payload = json.loads(request.body)
	except (json.JSONDecodeError, UnicodeDecodeError):
		return JsonResponse({"detail": "Corpo JSON inválido."}, status=400)

	if not isinstance(payload, dict):
		return JsonResponse({"detail": "Corpo JSON inválido."}, status=400)

	username = payload.get("username")
	password = payload.get("password")
	if not isinstance(username, str) or not isinstance(password, str) or not username or not password:
		return JsonResponse({"detail": "Informe usuário e senha."}, status=400)

	ip_key, user_key = _login_throttle_keys(request, username.strip())
	if (cache.get(ip_key, 0) >= LOGIN_RATE_LIMIT_MAX_ATTEMPTS * 2) or (
		cache.get(user_key, 0) >= LOGIN_RATE_LIMIT_MAX_ATTEMPTS
	):
		return JsonResponse(
			{"detail": "Muitas tentativas de acesso. Aguarde alguns minutos e tente novamente."},
			status=429,
		)

	user = authenticate(request, username=username, password=password)
	if user is None or not user.is_active or not _has_portal_access(user):
		cache.set(ip_key, cache.get(ip_key, 0) + 1, LOGIN_RATE_LIMIT_WINDOW_SECONDS)
		cache.set(user_key, cache.get(user_key, 0) + 1, LOGIN_RATE_LIMIT_WINDOW_SECONDS)
		return JsonResponse({"detail": "Credenciais inválidas ou usuário sem acesso."}, status=401)

	cache.delete(user_key)
	login(request, user)
	return JsonResponse(manager_payload(user))


@require_POST
@csrf_protect
def manager_logout(request):
	logout(request)
	return JsonResponse({}, status=200)


@require_GET
def manager_session(request):
	if not request.user.is_authenticated or not request.user.is_active:
		return JsonResponse({"detail": "Autenticação necessária."}, status=401)
	if not _has_portal_access(request.user):
		return JsonResponse({"detail": "Este usuário não possui acesso à gestão."}, status=403)
	return JsonResponse(manager_payload(request.user))
