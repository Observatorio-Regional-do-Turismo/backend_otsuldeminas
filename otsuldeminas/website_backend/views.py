import logging
import secrets

from django.conf import settings
from django.core.mail import EmailMessage
from django.db.models import Count
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, status, viewsets
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from receita_federal.models import Estabelecimento

from .filters import (
	CidadeFilter,
	EstabelecimentoGeoFilter,
	EstadoFilter,
	EventoFilter,
	IGRFilter,
	NoticiaFilter,
	PontoTuristicoFilter,
)
from .models import Cidade, EstabelecimentoGeo, Estado, Evento, IGR, Noticia, PontoTuristico, SolicitacaoGestor
from .serializers import (
	CidadeDetailSerializer,
	CidadeSerializer,
	EstabelecimentoGeoSerializer,
	EstadoSerializer,
	EventoSerializer,
	IGRSerializer,
	NoticiaSerializer,
	PontoTuristicoSerializer,
	SolicitacaoGestorSerializer,
)

logger = logging.getLogger(__name__)


# ESTADOS ==============================================================================================================
class EstadoViewSet(viewsets.ReadOnlyModelViewSet):
	queryset = Estado.objects.all()
	serializer_class = EstadoSerializer
	filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
	filterset_class = EstadoFilter
	ordering_fields = ["name"]


# IGRs =================================================================================================================
class IGRViewSet(viewsets.ReadOnlyModelViewSet):
	queryset = IGR.objects.prefetch_related("image_relations", "contact_relations").all()
	serializer_class = IGRSerializer
	filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
	filterset_class = IGRFilter
	ordering_fields = ["name"]


# CIDADES ==============================================================================================================
class CidadeViewSet(viewsets.ReadOnlyModelViewSet):
	queryset = (
		Cidade.objects.select_related("state", "information")
		.prefetch_related("igrs", "image_relations", "contact_relations")
		.all()
	)
	serializer_class = CidadeSerializer
	filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
	filterset_class = CidadeFilter
	ordering_fields = ["name"]

	def get_serializer_class(self):
		if self.action == "retrieve":
			return CidadeDetailSerializer
		return CidadeSerializer


# EVENTOS ==============================================================================================================
class EventoViewSet(viewsets.ReadOnlyModelViewSet):
	queryset = (
		Evento.objects.select_related("cidade", "cidade__state", "cidade__information")
		.prefetch_related("image_relations", "contact_relations")
		.all()
	)
	serializer_class = EventoSerializer
	filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
	filterset_class = EventoFilter
	ordering_fields = ["cidade", "start_date", "name", "popularity", "is_featured", "cidade__information__populacao"]


# PONTOS TURÍSTICOS ====================================================================================================
class PontoTuristicoViewSet(viewsets.ReadOnlyModelViewSet):
	queryset = (
		PontoTuristico.objects.select_related("cidade", "cidade__state")
		.prefetch_related("cidade__igrs", "image_relations", "contact_relations")
		.all()
	)
	serializer_class = PontoTuristicoSerializer
	filter_backends = [DjangoFilterBackend, filters.OrderingFilter, filters.SearchFilter]
	filterset_class = PontoTuristicoFilter
	search_fields = ["name", "description", "category", "cidade__name", "cidade__igr__name"]
	ordering_fields = ["cidade", "name", "popularity", "is_featured"]
	ordering = ["-is_featured", "-popularity", "name"]


# NOTÍCIAS =============================================================================================================
class NoticiaViewSet(viewsets.ReadOnlyModelViewSet):
	queryset = Noticia.objects.select_related("cidade", "igr", "cidade__state").prefetch_related("image_relations").all()
	serializer_class = NoticiaSerializer
	filter_backends = [DjangoFilterBackend, filters.OrderingFilter, filters.SearchFilter]
	filterset_class = NoticiaFilter
	search_fields = ["title", "summary", "content", "category", "author"]
	ordering_fields = ["published_at", "title"]
	ordering = ["-published_at", "-id"]


# MAPA GEORREFERENCIADO ================================================================================================
class MapaOverviewView(APIView):
	"""Return cities, tourist spots, events, and geocoded establishments for /mapa."""

	def get(self, request):
		cidades_qs = (
			Cidade.objects.select_related("state", "information")
			.prefetch_related("igrs", "image_relations", "contact_relations")
			.annotate(
				pontos_count=Count("pontos_turisticos", distinct=True),
				eventos_count=Count("eventos", distinct=True),
			)
		)

		rf_counts: dict[str, dict[str, int]] = {}
		try:
			rows = (
				Estabelecimento.objects.filter(situacao_cadastral="02")
				.values("codigo_municipio_rf__codigo_ibge", "classe_cnae__classificacao_otmg")
				.annotate(total=Count("cnpj_completo"))
			)
			for row in rows:
				code6 = str(row["codigo_municipio_rf__codigo_ibge"] or "")[:6]
				cat = row["classe_cnae__classificacao_otmg"] or "Outros"
				rf_counts.setdefault(code6, {})[cat] = rf_counts.get(code6, {}).get(cat, 0) + row["total"]
		except Exception:
			rf_counts = {}

		cidades_payload = []
		for cidade in cidades_qs:
			info = getattr(cidade, "information", None)
			code6 = str(cidade.ibge_code or "")[:6]
			city_rf = rf_counts.get(code6, {})
			cover = next((img for img in cidade.imagens if img.is_cover), None) or (
				cidade.imagens[0] if cidade.imagens else None
			)
			cover_url = None
			if cover is not None:
				cover_url = request.build_absolute_uri(cover.image.url) if request else cover.image.url

			cidades_payload.append(
				{
					"id": cidade.id,
					"name": cidade.name,
					"slug": cidade.slug,
					"ibge_code": cidade.ibge_code,
					"state_name": cidade.state.name if cidade.state else None,
					"state_abbreviation": cidade.state.abbreviation if cidade.state else None,
					"igr_ids": [igr.id for igr in cidade.igrs.all()],
					"igr_name": ", ".join(igr.name for igr in cidade.igrs.all()) or None,
					"latitude": float(cidade.latitude) if cidade.latitude is not None else None,
					"longitude": float(cidade.longitude) if cidade.longitude is not None else None,
					"cover_image": cover_url,
					"populacao": (info.populacao or info.populacao_estimada) if info else None,
					"pib": info.pib if info else None,
					"hospedagens": (info.hospedagens if info else None) or city_rf.get("Hospedagem", 0),
					"restaurantes": (info.restaurantes if info else None) or city_rf.get("Alimentação", 0),
					"pontos_count": cidade.pontos_count,
					"eventos_count": cidade.eventos_count,
				}
			)

		pontos_qs = PontoTuristico.objects.select_related("cidade", "cidade__state").prefetch_related(
			"cidade__igrs", "image_relations", "contact_relations"
		)
		eventos_qs = Evento.objects.select_related("cidade", "cidade__state", "cidade__information").prefetch_related(
			"image_relations", "contact_relations"
		)
		estabelecimentos_qs = EstabelecimentoGeo.objects.select_related("cidade", "cidade__state").prefetch_related(
			"cidade__igrs"
		)

		return Response(
			{
				"cidades": cidades_payload,
				"pontos_turisticos": PontoTuristicoSerializer(pontos_qs, many=True, context={"request": request}).data,
				"eventos": EventoSerializer(eventos_qs, many=True, context={"request": request}).data,
				"estabelecimentos": EstabelecimentoGeoSerializer(estabelecimentos_qs, many=True).data,
			}
		)


# LOCAIS GEORREFERENCIADOS (RESTAURANTES, HOSPEDAGENS E SERVIÇOS) =======================================================
class EstabelecimentoGeoViewSet(viewsets.ReadOnlyModelViewSet):
	queryset = EstabelecimentoGeo.objects.select_related("cidade", "cidade__state").prefetch_related("cidade__igrs").all()
	serializer_class = EstabelecimentoGeoSerializer
	filter_backends = [DjangoFilterBackend, filters.OrderingFilter, filters.SearchFilter]
	filterset_class = EstabelecimentoGeoFilter
	search_fields = ["nome", "categoria", "endereco", "cidade__name", "cidade__igr__name"]
	ordering_fields = ["nome", "categoria", "cidade"]
	ordering = ["nome"]


# SOLICITAÇÕES DE ACESSO / FALE CONOSCO =================================================================================
class SolicitacaoGestorCreateView(APIView):
	"""Registra solicitação de cadastro de gestor e envia notificação para a coordenação."""

	throttle_classes = [ScopedRateThrottle]
	throttle_scope = "solicitacoes"

	def post(self, request):
		serializer = SolicitacaoGestorSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)

		protocolo = (serializer.validated_data.get("protocolo") or "").strip()
		if not protocolo or SolicitacaoGestor.objects.filter(protocolo=protocolo).exists():
			protocolo = f"SOL-{secrets.token_hex(4).upper()}"

		solicitacao = serializer.save(protocolo=protocolo)

		recipient = getattr(settings, "CONTACT_NOTIFICATION_EMAIL", "observatoriodoturismomg@gmail.com")
		from_email = settings.DEFAULT_FROM_EMAIL or recipient
		subject = f"[Observatório Regional do Turismo] Nova Solicitação de Gestor — {solicitacao.protocolo}"

		vinculo_display = solicitacao.get_tipo_vinculo_display()
		modulos_str = ", ".join(solicitacao.modulos) if solicitacao.modulos else "Não informado"
		body = (
			f"Nova solicitação de cadastro de gestor recebida pelo portal Fale Conosco.\n\n"
			f"Protocolo: {solicitacao.protocolo}\n"
			f"Nome completo: {solicitacao.nome}\n"
			f"E-mail de contato: {solicitacao.email}\n"
			f"Telefone: {solicitacao.telefone}\n"
			f"Cargo: {solicitacao.cargo}\n"
			f"Órgão / Secretaria / Entidade: {solicitacao.orgao or 'Não informado'}\n"
			f"Tipo de vínculo: {vinculo_display}\n"
			f"Município informado: {solicitacao.cidade_nome or 'Não informado'}\n"
			f"IGR informada: {solicitacao.igr_nome or 'Não informado'}\n"
			f"Módulos desejados: {modulos_str}\n"
			f"E-mail sugerido para login: {solicitacao.email_cadastro or solicitacao.email}\n\n"
			f"Justificativa / Mensagem:\n{solicitacao.justificativa or 'Nenhuma justificativa adicional.'}\n"
		)

		email_sent = False
		try:
			msg = EmailMessage(
				subject=subject,
				body=body,
				from_email=from_email,
				to=[recipient],
				reply_to=[solicitacao.email],
			)
			msg.send(fail_silently=False)
			email_sent = True
			solicitacao.email_enviado = True
			solicitacao.erro_envio_email = ""
			solicitacao.save(update_fields=["email_enviado", "erro_envio_email"])
		except Exception as exc:
			logger.exception("Falha ao enviar e-mail da solicitação %s para %s", solicitacao.protocolo, recipient)
			solicitacao.email_enviado = False
			solicitacao.erro_envio_email = str(exc)[:500]
			solicitacao.save(update_fields=["email_enviado", "erro_envio_email"])

		if not email_sent:
			return Response(
				{
					"protocolo": solicitacao.protocolo,
					"email_enviado": False,
					"detail": (
						f"Solicitação registrada (protocolo {solicitacao.protocolo}), mas houve falha ao "
						"disparar o e-mail de notificação pelo servidor SMTP."
					),
				},
				status=status.HTTP_502_BAD_GATEWAY,
			)

		return Response(
			{
				"id": solicitacao.id,
				"protocolo": solicitacao.protocolo,
				"email_enviado": True,
				"destinatario": recipient,
				"status": solicitacao.status,
			},
			status=status.HTTP_201_CREATED,
		)
