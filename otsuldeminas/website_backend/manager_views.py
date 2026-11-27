import logging
import mimetypes
import os

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Case, Count, IntegerField, Q, When
from django.http import FileResponse
from django.utils import timezone
from django_celery_beat.models import PeriodicTask
from django_celery_results.models import TaskResult
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from etl.models import LogOperacao
from etl.schedule_defaults import ALLOWED_ETL_TASKS, ensure_default_periodic_tasks
from otsuldeminas.celery import app as celery_app

from .emails import send_request_approved_email, send_request_denied_email
from .manager_auth import get_manager_allowed_cities, get_manager_scopes
from .manager_serializers import (
	ManagerAdminCidadeSerializer,
	ManagerAdminEstadoSerializer,
	ManagerAdminEventoSerializer,
	ManagerAdminGestorSerializer,
	ManagerAdminIGRSerializer,
	ManagerAdminLocalGeoSerializer,
	ManagerAdminNoticiaSerializer,
	ManagerAdminPasswordResetSerializer,
	ManagerAdminPeriodicTaskSerializer,
	ManagerAdminPontoTuristicoSerializer,
	ManagerAdminSolicitacaoAprovarSerializer,
	ManagerAdminSolicitacaoSerializer,
	ManagerAdminTaskRunSerializer,
	ManagerAdminTaskUpdateSerializer,
	ManagerCitySerializer,
	ManagerEventoSerializer,
	ManagerIGRSerializer,
	ManagerImagemSerializer,
	ManagerLocalGeoSerializer,
	ManagerNoticiaSerializer,
	ManagerPontoTuristicoSerializer,
	TARGET_MODELS,
	_parse_task_kwargs,
)
from .models import (
	Cidade,
	EstabelecimentoGeo,
	Estado,
	Evento,
	GestorCidade,
	GestorIGR,
	IGR,
	Imagem,
	Noticia,
	PontoTuristico,
	SolicitacaoGestor,
)

logger = logging.getLogger(__name__)


class IsAssignedManager(permissions.BasePermission):
	def has_permission(self, request, _view):
		if not request.user or not request.user.is_authenticated:
			return False
		return any(get_manager_scopes(request.user))


class IsAssignedManagerOrSuperUser(permissions.BasePermission):
	def has_permission(self, request, _view):
		if not request.user or not request.user.is_authenticated or not request.user.is_active:
			return False
		return bool(request.user.is_superuser or any(get_manager_scopes(request.user)))


class ManagerViewSet(viewsets.ModelViewSet):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsAssignedManager]


class ManagerCityViewSet(
	mixins.RetrieveModelMixin,
	mixins.UpdateModelMixin,
	mixins.ListModelMixin,
	viewsets.GenericViewSet,
):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsAssignedManager]
	serializer_class = ManagerCitySerializer
	http_method_names = ["get", "post", "patch", "head", "options"]

	def get_queryset(self):
		allowed_ids = get_manager_allowed_cities(self.request.user).values_list("id", flat=True)
		return Cidade.objects.filter(pk__in=allowed_ids).select_related("state").prefetch_related("igrs", "image_relations")

	def _require_direct_city_manager(self, request, cidade: Cidade):
		current_city, _ = get_manager_scopes(request.user)
		if current_city is None or current_city.pk != cidade.pk:
			raise PermissionDenied(
				"Apenas o gestor vinculado diretamente a esta cidade pode editar ou gerenciar seus vínculos."
			)

	def update(self, request, *args, **kwargs):
		obj = self.get_object()
		self._require_direct_city_manager(request, obj)
		return super().update(request, *args, **kwargs)

	def partial_update(self, request, *args, **kwargs):
		obj = self.get_object()
		self._require_direct_city_manager(request, obj)
		return super().partial_update(request, *args, **kwargs)

	@action(detail=False, methods=["get"], url_path="igrs-disponiveis")
	def igrs_disponiveis(self, request):
		current_city, _ = get_manager_scopes(request.user)
		if current_city is None:
			raise PermissionDenied("Apenas gestores de cidade podem consultar IGRs para vínculo.")
		items = [{"id": igr.pk, "name": igr.name, "slug": igr.slug} for igr in IGR.objects.order_by("name")]
		return Response(items)

	@action(detail=True, methods=["post"], url_path="vincular-igr")
	def vincular_igr(self, request, pk=None):
		cidade = self.get_object()
		self._require_direct_city_manager(request, cidade)
		igr_id = request.data.get("igr_id")
		if not igr_id or not str(igr_id).isdigit():
			return Response({"igr_id": ["Informe o identificador válido da IGR."]}, status=status.HTTP_400_BAD_REQUEST)
		igr = IGR.objects.filter(pk=int(igr_id)).first()
		if igr is None:
			return Response({"igr_id": ["IGR não encontrada."]}, status=status.HTTP_404_NOT_FOUND)
		cidade.igrs.add(igr)
		cidade.refresh_from_db()
		return Response(self.get_serializer(cidade).data, status=status.HTTP_200_OK)

	@action(detail=True, methods=["post"], url_path="desvincular-igr")
	def desvincular_igr(self, request, pk=None):
		cidade = self.get_object()
		self._require_direct_city_manager(request, cidade)
		igr_id = request.data.get("igr_id")
		if not igr_id or not str(igr_id).isdigit():
			return Response({"igr_id": ["Informe o identificador válido da IGR."]}, status=status.HTTP_400_BAD_REQUEST)
		igr = cidade.igrs.filter(pk=int(igr_id)).first()
		if igr is None:
			return Response(
				{"igr_id": ["Esta cidade não está vinculada à IGR informada."]}, status=status.HTTP_400_BAD_REQUEST
			)
		cidade.igrs.remove(igr)
		cidade.refresh_from_db()
		return Response(self.get_serializer(cidade).data, status=status.HTTP_200_OK)


class ManagerIGRViewSet(
	mixins.RetrieveModelMixin,
	mixins.UpdateModelMixin,
	mixins.ListModelMixin,
	viewsets.GenericViewSet,
):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsAssignedManager]
	serializer_class = ManagerIGRSerializer
	http_method_names = ["get", "post", "patch", "head", "options"]

	def get_queryset(self):
		_, igr = get_manager_scopes(self.request.user)
		if igr is None:
			return IGR.objects.none()
		return IGR.objects.filter(pk=igr.pk).prefetch_related("cidades", "image_relations")

	@action(detail=False, methods=["get"], url_path="cidades-disponiveis")
	def cidades_disponiveis(self, request):
		_, igr = get_manager_scopes(request.user)
		if igr is None:
			raise PermissionDenied("Apenas gestores de IGR podem consultar cidades para vínculo.")
		items = [
			{
				"id": c.pk,
				"name": c.name,
				"slug": c.slug,
				"state_name": c.state.name if c.state else "",
				"igrs": [{"id": i.pk, "name": i.name} for i in c.igrs.all().order_by("name")],
			}
			for c in Cidade.objects.select_related("state").prefetch_related("igrs").order_by("name")
		]
		return Response(items)

	@action(detail=True, methods=["post"], url_path="vincular-cidade")
	def vincular_cidade(self, request, pk=None):
		igr = self.get_object()
		cidade_id = request.data.get("cidade_id")
		if not cidade_id or not str(cidade_id).isdigit():
			return Response({"cidade_id": ["Informe o identificador válido da cidade."]}, status=status.HTTP_400_BAD_REQUEST)
		cidade = Cidade.objects.filter(pk=int(cidade_id)).first()
		if cidade is None:
			return Response({"cidade_id": ["Cidade não encontrada."]}, status=status.HTTP_404_NOT_FOUND)
		cidade.igrs.add(igr)
		igr.refresh_from_db()
		return Response(self.get_serializer(igr).data, status=status.HTTP_200_OK)

	@action(detail=True, methods=["post"], url_path="desvincular-cidade")
	def desvincular_cidade(self, request, pk=None):
		igr = self.get_object()
		cidade_id = request.data.get("cidade_id")
		if not cidade_id or not str(cidade_id).isdigit():
			return Response({"cidade_id": ["Informe o identificador válido da cidade."]}, status=status.HTTP_400_BAD_REQUEST)
		cidade = igr.cidades.filter(pk=int(cidade_id)).first()
		if cidade is None:
			return Response({"cidade_id": ["Esta cidade não está vinculada à sua IGR."]}, status=status.HTTP_400_BAD_REQUEST)
		cidade.igrs.remove(igr)
		igr.refresh_from_db()
		return Response(self.get_serializer(igr).data, status=status.HTTP_200_OK)


class ManagerNoticiaViewSet(ManagerViewSet):
	serializer_class = ManagerNoticiaSerializer

	def get_queryset(self):
		city, igr = get_manager_scopes(self.request.user)
		scope = Q()
		if city is not None:
			scope |= Q(cidade_id=city.pk)
		if igr is not None:
			scope |= Q(igr_id=igr.pk) | Q(cidade__igrs=igr)
		return Noticia.objects.filter(scope).select_related("cidade", "igr").prefetch_related("image_relations").distinct()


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
		return (
			EstabelecimentoGeo.objects.filter(cidade_id__in=allowed_ids)
			.select_related("cidade")
			.prefetch_related("image_relations")
			.order_by("nome")
		)


class ManagerImagemViewSet(viewsets.ModelViewSet):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsAssignedManagerOrSuperUser]
	serializer_class = ManagerImagemSerializer
	parser_classes = [MultiPartParser, FormParser, JSONParser]

	def get_queryset(self):
		user = self.request.user
		if user.is_superuser:
			qs = Imagem.objects.select_related("content_type").all()
		else:
			current_city, igr = get_manager_scopes(user)
			allowed_city_ids = list(get_manager_allowed_cities(user).values_list("id", flat=True))

			evento_ids = list(Evento.objects.filter(cidade_id__in=allowed_city_ids).values_list("id", flat=True))
			ponto_ids = list(PontoTuristico.objects.filter(cidade_id__in=allowed_city_ids).values_list("id", flat=True))
			local_ids = list(EstabelecimentoGeo.objects.filter(cidade_id__in=allowed_city_ids).values_list("id", flat=True))
			noticia_scope = Q(cidade_id__in=allowed_city_ids)
			if igr is not None:
				noticia_scope |= Q(igr_id=igr.pk)
			noticia_ids = list(Noticia.objects.filter(noticia_scope).values_list("id", flat=True))

			cts = ContentType.objects.get_for_models(Cidade, IGR, Evento, PontoTuristico, Noticia, EstabelecimentoGeo)
			scope = (
				Q(content_type=cts[Evento], object_id__in=evento_ids)
				| Q(content_type=cts[PontoTuristico], object_id__in=ponto_ids)
				| Q(content_type=cts[Noticia], object_id__in=noticia_ids)
				| Q(content_type=cts[EstabelecimentoGeo], object_id__in=local_ids)
			)
			if current_city is not None:
				scope |= Q(content_type=cts[Cidade], object_id=current_city.pk)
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


class ManagerAdminEstadoViewSet(viewsets.ReadOnlyModelViewSet):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsSuperUser]
	serializer_class = ManagerAdminEstadoSerializer
	pagination_class = None

	def get_queryset(self):
		return Estado.objects.all().order_by("name")


class ManagerAdminIGRViewSet(viewsets.ModelViewSet):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsSuperUser]
	serializer_class = ManagerAdminIGRSerializer

	def get_queryset(self):
		qs = IGR.objects.prefetch_related("image_relations").annotate(cidades_count=Count("cidades", distinct=True))
		search = (self.request.query_params.get("search") or "").strip()
		if search:
			qs = qs.filter(Q(name__icontains=search) | Q(slug__icontains=search))
		return qs.order_by("name")


class ManagerAdminCidadeViewSet(viewsets.ModelViewSet):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsSuperUser]
	serializer_class = ManagerAdminCidadeSerializer

	def get_queryset(self):
		qs = Cidade.objects.select_related("state").prefetch_related("igrs", "image_relations")
		search = (self.request.query_params.get("search") or "").strip()
		if search:
			qs = qs.filter(
				Q(name__icontains=search) | Q(ibge_code__icontains=search) | Q(igrs__name__icontains=search)
			).distinct()
		return qs.order_by("name")


class ManagerAdminEventoViewSet(viewsets.ModelViewSet):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsSuperUser]
	serializer_class = ManagerAdminEventoSerializer

	def get_queryset(self):
		qs = Evento.objects.select_related("cidade").prefetch_related("image_relations")
		cidade_id = self.request.query_params.get("cidade")
		if cidade_id and str(cidade_id).isdigit():
			qs = qs.filter(cidade_id=int(cidade_id))
		search = (self.request.query_params.get("search") or "").strip()
		if search:
			qs = qs.filter(Q(name__icontains=search) | Q(cidade__name__icontains=search))
		return qs.order_by("-start_date", "name")


class ManagerAdminNoticiaViewSet(viewsets.ModelViewSet):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsSuperUser]
	serializer_class = ManagerAdminNoticiaSerializer

	def get_queryset(self):
		qs = Noticia.objects.select_related("cidade", "igr").prefetch_related("image_relations")
		search = (self.request.query_params.get("search") or "").strip()
		if search:
			qs = qs.filter(
				Q(title__icontains=search)
				| Q(category__icontains=search)
				| Q(cidade__name__icontains=search)
				| Q(igr__name__icontains=search)
			)
		return qs.order_by("-published_at", "-id")


class ManagerAdminPontoTuristicoViewSet(viewsets.ModelViewSet):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsSuperUser]
	serializer_class = ManagerAdminPontoTuristicoSerializer

	def get_queryset(self):
		qs = PontoTuristico.objects.select_related("cidade").prefetch_related("image_relations")
		cidade_id = self.request.query_params.get("cidade")
		if cidade_id and str(cidade_id).isdigit():
			qs = qs.filter(cidade_id=int(cidade_id))
		search = (self.request.query_params.get("search") or "").strip()
		if search:
			qs = qs.filter(Q(name__icontains=search) | Q(category__icontains=search) | Q(cidade__name__icontains=search))
		return qs.order_by("-is_featured", "-popularity", "name")


class ManagerAdminLocalGeoViewSet(viewsets.ModelViewSet):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsSuperUser]
	serializer_class = ManagerAdminLocalGeoSerializer

	def get_queryset(self):
		qs = EstabelecimentoGeo.objects.select_related("cidade").prefetch_related("image_relations")
		cidade_id = self.request.query_params.get("cidade")
		if cidade_id and str(cidade_id).isdigit():
			qs = qs.filter(cidade_id=int(cidade_id))
		search = (self.request.query_params.get("search") or "").strip()
		if search:
			qs = qs.filter(Q(nome__icontains=search) | Q(categoria__icontains=search) | Q(cidade__name__icontains=search))
		return qs.order_by("nome")


class ManagerAdminSolicitacaoViewSet(
	mixins.ListModelMixin,
	mixins.RetrieveModelMixin,
	mixins.UpdateModelMixin,
	mixins.DestroyModelMixin,
	viewsets.GenericViewSet,
):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsSuperUser]
	serializer_class = ManagerAdminSolicitacaoSerializer
	http_method_names = ["get", "post", "patch", "delete", "head", "options"]

	def get_queryset(self):
		qs = SolicitacaoGestor.objects.select_related("usuario_criado", "analisado_por").annotate(
			status_priority=Case(
				When(status=SolicitacaoGestor.Status.PENDENTE, then=0),
				When(status=SolicitacaoGestor.Status.APROVADA, then=1),
				default=2,
				output_field=IntegerField(),
			)
		)
		status_param = (self.request.query_params.get("status") or "").strip().lower()
		if status_param in {
			SolicitacaoGestor.Status.PENDENTE,
			SolicitacaoGestor.Status.APROVADA,
			SolicitacaoGestor.Status.RECUSADA,
		}:
			qs = qs.filter(status=status_param)
		search = (self.request.query_params.get("search") or "").strip()
		if search:
			qs = qs.filter(
				Q(protocolo__icontains=search)
				| Q(nome__icontains=search)
				| Q(email__icontains=search)
				| Q(email_cadastro__icontains=search)
				| Q(username_sugerido__icontains=search)
				| Q(cidade_nome__icontains=search)
				| Q(igr_nome__icontains=search)
				| Q(orgao__icontains=search)
			)
		return qs.order_by("status_priority", "-created_at", "-id")

	def list(self, request, *args, **kwargs):
		response = super().list(request, *args, **kwargs)
		counts_raw = SolicitacaoGestor.objects.values("status").annotate(total=Count("id"))
		counts = {row["status"]: row["total"] for row in counts_raw}
		if isinstance(response.data, dict):
			response.data["summary"] = {
				"pendente": counts.get(SolicitacaoGestor.Status.PENDENTE, 0),
				"aprovada": counts.get(SolicitacaoGestor.Status.APROVADA, 0),
				"recusada": counts.get(SolicitacaoGestor.Status.RECUSADA, 0),
				"total": sum(counts.values()),
			}
		return response

	@action(detail=True, methods=["get"], url_path="documento")
	def documento(self, request, pk=None):
		solicitacao = self.get_object()
		if not solicitacao.documento_comprobatorio or not solicitacao.documento_comprobatorio.name:
			return Response({"detail": "Esta solicitação não possui documento anexado."}, status=status.HTTP_404_NOT_FOUND)
		try:
			file_handle = solicitacao.documento_comprobatorio.open("rb")
		except OSError:
			return Response({"detail": "Arquivo comprobatório não encontrado no servidor."}, status=status.HTTP_404_NOT_FOUND)

		filename = os.path.basename(solicitacao.documento_comprobatorio.name)
		content_type, _ = mimetypes.guess_type(filename)
		as_attachment = request.query_params.get("download") == "1"
		response = FileResponse(
			file_handle,
			as_attachment=as_attachment,
			filename=filename,
			content_type=content_type or "application/octet-stream",
		)
		response["X-Content-Type-Options"] = "nosniff"
		return response

	@action(detail=True, methods=["post"], url_path="aprovar")
	def aprovar(self, request, pk=None):
		solicitacao = self.get_object()
		if solicitacao.status == SolicitacaoGestor.Status.APROVADA:
			return Response({"detail": "Esta solicitação já foi aprovada anteriormente."}, status=status.HTTP_400_BAD_REQUEST)

		serializer = ManagerAdminSolicitacaoAprovarSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		data = serializer.validated_data

		user_model = get_user_model()
		cidade = data.get("cidade")
		igr = data.get("igr")
		raw_password = data["password"]

		with transaction.atomic():
			user = user_model.objects.create_user(
				username=data["username"],
				email=data["email"],
				password=raw_password,
				first_name=data.get("first_name", ""),
				last_name=data.get("last_name", ""),
				is_active=True,
				is_staff=bool(data.get("is_staff", False)),
				is_superuser=False,
			)
			if cidade is not None:
				GestorCidade.objects.create(user=user, cidade=cidade)
			if igr is not None:
				GestorIGR.objects.create(user=user, igr=igr)

			solicitacao.username_sugerido = user.username
			solicitacao.email_cadastro = data["email"]
			if cidade is not None:
				solicitacao.cidade_nome = cidade.name
			if igr is not None:
				solicitacao.igr_nome = igr.name
			if data.get("observacao_analise"):
				solicitacao.observacao_analise = data["observacao_analise"]
			solicitacao.status = SolicitacaoGestor.Status.APROVADA
			solicitacao.usuario_criado = user
			solicitacao.analisado_por = request.user
			solicitacao.analisado_em = timezone.now()
			solicitacao.save()

		email_enviado = False
		email_erro = ""
		try:
			send_request_approved_email(
				solicitacao,
				username=user.username,
				password=raw_password,
				recipient_email=data["email"],
				cidade_name=cidade.name if cidade else None,
				igr_name=igr.name if igr else None,
			)
			email_enviado = True
		except Exception as exc:
			logger.exception("Falha ao enviar e-mail de aprovação da solicitação %s", solicitacao.protocolo)
			email_erro = str(exc)[:500]
			solicitacao.erro_envio_email = email_erro
			solicitacao.save(update_fields=["erro_envio_email"])

		return Response(
			{
				"solicitacao": ManagerAdminSolicitacaoSerializer(solicitacao, context={"request": request}).data,
				"gestor": ManagerAdminGestorSerializer(user, context={"request": request}).data,
				"email_enviado": email_enviado,
				"email_erro": email_erro,
			},
			status=status.HTTP_200_OK,
		)

	@action(detail=True, methods=["post"], url_path="recusar")
	def recusar(self, request, pk=None):
		solicitacao = self.get_object()
		if solicitacao.status == SolicitacaoGestor.Status.APROVADA:
			return Response(
				{"detail": "Não é possível recusar uma solicitação que já foi aprovada."},
				status=status.HTTP_400_BAD_REQUEST,
			)

		motivo = (request.data.get("observacao_analise") or "").strip()
		notificar = request.data.get("notificar_solicitante", True)
		if isinstance(notificar, str):
			notificar = notificar.strip().lower() not in {"false", "0", "no"}

		solicitacao.status = SolicitacaoGestor.Status.RECUSADA
		solicitacao.observacao_analise = motivo
		solicitacao.analisado_por = request.user
		solicitacao.analisado_em = timezone.now()
		solicitacao.save(update_fields=["status", "observacao_analise", "analisado_por", "analisado_em"])

		email_enviado = False
		email_erro = ""
		if notificar and (solicitacao.email_cadastro or solicitacao.email):
			try:
				send_request_denied_email(solicitacao, motivo=motivo)
				email_enviado = True
			except Exception as exc:
				logger.exception("Falha ao enviar e-mail de recusa da solicitação %s", solicitacao.protocolo)
				email_erro = str(exc)[:500]

		return Response(
			{
				"solicitacao": ManagerAdminSolicitacaoSerializer(solicitacao, context={"request": request}).data,
				"email_enviado": email_enviado,
				"email_erro": email_erro,
			},
			status=status.HTTP_200_OK,
		)


class ManagerAdminTaskViewSet(viewsets.GenericViewSet):
	authentication_classes = [SessionAuthentication]
	permission_classes = [permissions.IsAuthenticated, IsSuperUser]
	serializer_class = ManagerAdminPeriodicTaskSerializer
	pagination_class = None

	def get_queryset(self):
		ensure_default_periodic_tasks()
		return (
			PeriodicTask.objects.filter(task__in=ALLOWED_ETL_TASKS.keys())
			.select_related("crontab", "interval", "clocked")
			.order_by("name")
		)

	def list(self, request):
		queryset = self.get_queryset()
		serializer = self.get_serializer(queryset, many=True)
		return Response(serializer.data)

	def retrieve(self, request, pk=None):
		instance = self.get_object()
		return Response(self.get_serializer(instance).data)

	def partial_update(self, request, pk=None):
		instance = self.get_object()
		serializer = ManagerAdminTaskUpdateSerializer(instance, data=request.data, partial=True)
		serializer.is_valid(raise_exception=True)
		updated = serializer.save()
		return Response(self.get_serializer(updated).data, status=status.HTTP_200_OK)

	@action(detail=True, methods=["post"], url_path="executar")
	def executar(self, request, pk=None):
		instance = self.get_object()
		if instance.task not in ALLOWED_ETL_TASKS:
			return Response({"detail": "Task não permitida para execução pelo portal."}, status=status.HTTP_403_FORBIDDEN)

		serializer = ManagerAdminTaskRunSerializer(
			data=request.data or {},
			context={"task_name": instance.task},
		)
		serializer.is_valid(raise_exception=True)
		base_kwargs = _parse_task_kwargs(instance.kwargs)
		merged_kwargs = {**base_kwargs, **serializer.validated_data}

		try:
			async_result = celery_app.send_task(instance.task, kwargs=merged_kwargs)
		except Exception as exc:
			return Response(
				{"detail": (f"Não foi possível conectar ao broker Celery/Redis para enfileirar a coleta: {exc}")},
				status=status.HTTP_503_SERVICE_UNAVAILABLE,
			)

		return Response(
			{
				"task_id": getattr(async_result, "id", None),
				"task": instance.task,
				"name": instance.name,
				"kwargs": merged_kwargs,
				"detail": "Execução da task enfileirada com sucesso.",
			},
			status=status.HTTP_202_ACCEPTED,
		)

	@action(detail=False, methods=["get"], url_path="logs")
	def logs(self, request):
		operacoes = [
			{
				"id": log.id,
				"operacao": log.operacao,
				"arquivo": log.arquivo,
				"data_referencia": log.data_referencia,
				"sucesso": log.sucesso,
				"erro": log.erro,
				"systimestamp": log.systimestamp.isoformat(),
			}
			for log in LogOperacao.objects.order_by("-systimestamp")[:30]
		]
		celery_results = [
			{
				"task_id": res.task_id,
				"task_name": res.task_name,
				"periodic_task_name": res.periodic_task_name,
				"status": res.status,
				"date_done": res.date_done.isoformat() if res.date_done else None,
				"traceback": res.traceback,
			}
			for res in TaskResult.objects.order_by("-date_done")[:30]
		]
		return Response({"operacoes": operacoes, "task_results": celery_results})
