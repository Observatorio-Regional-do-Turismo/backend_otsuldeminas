from rest_framework.routers import DefaultRouter
from .views import (
	CidadeViewSet,
	EstabelecimentoGeoViewSet,
	EstadoViewSet,
	EventoViewSet,
	IGRViewSet,
	MapaOverviewView,
	NoticiaViewSet,
	PontoTuristicoViewSet,
	SolicitacaoGestorCreateView,
)
from .manager_auth import csrf_token, manager_login, manager_logout, manager_session
from .manager_views import (
	ManagerAdminCidadeViewSet,
	ManagerAdminEstadoViewSet,
	ManagerAdminEventoViewSet,
	ManagerAdminGestoresViewSet,
	ManagerAdminIGRViewSet,
	ManagerAdminLocalGeoViewSet,
	ManagerAdminNoticiaViewSet,
	ManagerAdminPontoTuristicoViewSet,
	ManagerAdminSolicitacaoViewSet,
	ManagerAdminTaskViewSet,
	ManagerCityViewSet,
	ManagerEventoViewSet,
	ManagerIGRViewSet,
	ManagerImagemViewSet,
	ManagerLocalGeoViewSet,
	ManagerNoticiaViewSet,
	ManagerPontoTuristicoViewSet,
)
from django.urls import path

router = DefaultRouter()
router.register(r"estados", EstadoViewSet, basename="estado")
router.register(r"cidades", CidadeViewSet, basename="cidade")
router.register(r"igrs", IGRViewSet, basename="igr")
router.register(r"eventos", EventoViewSet, basename="evento")
router.register(r"pontos-turisticos", PontoTuristicoViewSet, basename="ponto-turistico")
router.register(r"locais", EstabelecimentoGeoViewSet, basename="local")
router.register(r"noticias", NoticiaViewSet, basename="noticia")
router.register(r"gestao/cidades", ManagerCityViewSet, basename="gestao-cidade")
router.register(r"gestao/igrs", ManagerIGRViewSet, basename="gestao-igr")
router.register(r"gestao/noticias", ManagerNoticiaViewSet, basename="gestao-noticia")
router.register(r"gestao/eventos", ManagerEventoViewSet, basename="gestao-evento")
router.register(r"gestao/pontos-turisticos", ManagerPontoTuristicoViewSet, basename="gestao-ponto-turistico")
router.register(r"gestao/locais", ManagerLocalGeoViewSet, basename="gestao-local")
router.register(r"gestao/imagens", ManagerImagemViewSet, basename="gestao-imagem")
router.register(r"gestao/admin-gestores", ManagerAdminGestoresViewSet, basename="gestao-admin-gestores")
router.register(r"gestao/admin-cidades", ManagerAdminCidadeViewSet, basename="gestao-admin-cidades")
router.register(r"gestao/admin-igrs", ManagerAdminIGRViewSet, basename="gestao-admin-igrs")
router.register(r"gestao/admin-eventos", ManagerAdminEventoViewSet, basename="gestao-admin-eventos")
router.register(r"gestao/admin-noticias", ManagerAdminNoticiaViewSet, basename="gestao-admin-noticias")
router.register(
	r"gestao/admin-pontos-turisticos",
	ManagerAdminPontoTuristicoViewSet,
	basename="gestao-admin-pontos-turisticos",
)
router.register(r"gestao/admin-locais", ManagerAdminLocalGeoViewSet, basename="gestao-admin-locais")
router.register(r"gestao/admin-solicitacoes", ManagerAdminSolicitacaoViewSet, basename="gestao-admin-solicitacoes")
router.register(r"gestao/admin-estados", ManagerAdminEstadoViewSet, basename="gestao-admin-estados")
router.register(r"gestao/admin-tasks", ManagerAdminTaskViewSet, basename="gestao-admin-tasks")

urlpatterns = [
	path("auth/csrf/", csrf_token, name="manager-csrf"),
	path("auth/login/", manager_login, name="manager-login"),
	path("auth/logout/", manager_logout, name="manager-logout"),
	path("auth/session/", manager_session, name="manager-session"),
	path("mapa/", MapaOverviewView.as_view(), name="website-mapa"),
	path("solicitacoes-gestor/", SolicitacaoGestorCreateView.as_view(), name="solicitacoes-gestor"),
] + router.urls
