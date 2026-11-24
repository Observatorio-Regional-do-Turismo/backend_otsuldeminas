from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from rest_framework import permissions, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from .manager_auth import get_manager_allowed_cities, get_manager_scopes
from .manager_serializers import (
	ManagerAdminGestorSerializer,
	ManagerAdminPasswordResetSerializer,
	ManagerCitySerializer,
	ManagerEventoSerializer,
	ManagerIGRSerializer,
	ManagerImagemSerializer,
	ManagerLocalGeoSerializer,
	ManagerNoticiaSerializer,
	ManagerPontoTuristicoSerializer,
	TARGET_MODELS,
)
from .models import Cidade, EstabelecimentoGeo, Evento, IGR, Imagem, Noticia, PontoTuristico


class IsAssignedManager(permissions.BasePermission):
	def has_permission(self, request, _view):
		if not request.user or not request.user.is_authenticated:
			return False
		return any(get_manager_scopes(request.user))


class ManagerViewSet(viewsets.ModelViewSet):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsAssignedManager]


class ManagerCityViewSet(ManagerViewSet):
	serializer_class = ManagerCitySerializer
	http_method_names = ["get", "patch", "head", "options"]

	def get_queryset(self):
		allowed_ids = get_manager_allowed_cities(self.request.user).values_list("id", flat=True)
		return Cidade.objects.filter(pk__in=allowed_ids).select_related("state").prefetch_related("image_relations")


class ManagerIGRViewSet(ManagerViewSet):
	serializer_class = ManagerIGRSerializer
	http_method_names = ["get", "patch", "head", "options"]

	def get_queryset(self):
		_, igr = get_manager_scopes(self.request.user)
		if igr is None:
			return IGR.objects.none()
		return IGR.objects.filter(pk=igr.pk).prefetch_related("image_relations")


class ManagerNoticiaViewSet(ManagerViewSet):
	serializer_class = ManagerNoticiaSerializer

	def get_queryset(self):
		city, igr = get_manager_scopes(self.request.user)
		scope = Q()
		if city is not None:
			scope |= Q(cidade_id=city.pk)
		if igr is not None:
			scope |= Q(igr_id=igr.pk) | Q(cidade__igr_id=igr.pk)
		return Noticia.objects.filter(scope).select_related("cidade", "igr").prefetch_related("image_relations")


class ManagerEventoViewSet(ManagerViewSet):
	serializer_class = ManagerEventoSerializer

	def get_queryset(self):
		allowed_ids = get_manager_allowed_cities(self.request.user).values_list("id", flat=True)
		return (
			Evento.objects.filter(cidade_id__in=allowed_ids)
			.select_related("cidade")
			.prefetch_related("image_relations")
			.order_by("-start_date", "name")
		)


class ManagerPontoTuristicoViewSet(ManagerViewSet):
	serializer_class = ManagerPontoTuristicoSerializer

	def get_queryset(self):
		allowed_ids = get_manager_allowed_cities(self.request.user).values_list("id", flat=True)
		return (
			PontoTuristico.objects.filter(cidade_id__in=allowed_ids)
			.select_related("cidade")
			.prefetch_related("image_relations")
			.order_by("-is_featured", "-popularity", "name")
		)


class ManagerLocalGeoViewSet(ManagerViewSet):
	serializer_class = ManagerLocalGeoSerializer

	def get_queryset(self):
		allowed_ids = get_manager_allowed_cities(self.request.user).values_list("id", flat=True)
		return EstabelecimentoGeo.objects.filter(cidade_id__in=allowed_ids).select_related("cidade").order_by("nome")


class ManagerImagemViewSet(ManagerViewSet):
	serializer_class = ManagerImagemSerializer
	parser_classes = [MultiPartParser, FormParser, JSONParser]

	def get_queryset(self):
		user = self.request.user
		_, igr = get_manager_scopes(user)
		allowed_city_ids = list(get_manager_allowed_cities(user).values_list("id", flat=True))

		evento_ids = list(Evento.objects.filter(cidade_id__in=allowed_city_ids).values_list("id", flat=True))
		ponto_ids = list(PontoTuristico.objects.filter(cidade_id__in=allowed_city_ids).values_list("id", flat=True))
		noticia_scope = Q(cidade_id__in=allowed_city_ids)
		if igr is not None:
			noticia_scope |= Q(igr_id=igr.pk)
		noticia_ids = list(Noticia.objects.filter(noticia_scope).values_list("id", flat=True))

		cts = ContentType.objects.get_for_models(Cidade, IGR, Evento, PontoTuristico, Noticia)
		scope = (
			Q(content_type=cts[Cidade], object_id__in=allowed_city_ids)
			| Q(content_type=cts[Evento], object_id__in=evento_ids)
			| Q(content_type=cts[PontoTuristico], object_id__in=ponto_ids)
			| Q(content_type=cts[Noticia], object_id__in=noticia_ids)
		)
		if igr is not None:
			scope |= Q(content_type=cts[IGR], object_id=igr.pk)

		qs = Imagem.objects.filter(scope).select_related("content_type")

		target_type = self.request.query_params.get("target_type")
		target_id = self.request.query_params.get("target_id")
		if target_type in TARGET_MODELS:
			qs = qs.filter(content_type=ContentType.objects.get_for_model(TARGET_MODELS[target_type]))
		if target_id and str(target_id).isdigit():
			qs = qs.filter(object_id=int(target_id))
		return qs


class IsSuperUser(permissions.BasePermission):
	def has_permission(self, request, _view):
		return bool(request.user and request.user.is_authenticated and request.user.is_active and request.user.is_superuser)


class ManagerAdminGestoresViewSet(viewsets.ModelViewSet):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsSuperUser]
	serializer_class = ManagerAdminGestorSerializer

	def get_queryset(self):
		user_model = get_user_model()
		qs = (
			user_model.objects.filter(is_superuser=False)
			.filter(Q(gestor_cidade__isnull=False) | Q(gestor_igr__isnull=False))
			.select_related("gestor_cidade__cidade", "gestor_igr__igr")
			.distinct()
			.order_by("username")
		)
		tipo = self.request.query_params.get("tipo")
		if tipo == "cidade":
			qs = qs.filter(gestor_cidade__isnull=False)
		elif tipo == "igr":
			qs = qs.filter(gestor_igr__isnull=False)
		search = (self.request.query_params.get("search") or "").strip()
		if search:
			qs = qs.filter(
				Q(username__icontains=search)
				| Q(email__icontains=search)
				| Q(first_name__icontains=search)
				| Q(last_name__icontains=search)
				| Q(gestor_cidade__cidade__name__icontains=search)
				| Q(gestor_igr__igr__name__icontains=search)
			)
		return qs

	@action(detail=True, methods=["post"], url_path="alterar-senha")
	def alterar_senha(self, request, pk=None):
		target_user = self.get_object()
		serializer = ManagerAdminPasswordResetSerializer(
			data=request.data,
			context={"request": request, "target_user": target_user},
		)
		serializer.is_valid(raise_exception=True)
		target_user.set_password(serializer.validated_data["new_password"])
		target_user.save(update_fields=["password"])
		return Response({"detail": "Senha redefinida com sucesso."}, status=status.HTTP_200_OK)
