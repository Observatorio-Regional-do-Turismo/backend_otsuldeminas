from django.contrib import admin
from unfold.admin import ModelAdmin
from django.contrib.contenttypes.admin import GenericTabularInline
from .models import (
	Cidade,
	CidadeData,
	Contato,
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


# IMAGENS ==============================================================================================================
class ImagemInline(GenericTabularInline):
	model = Imagem
	extra = 1
	fields = ("image", "alt_text", "caption", "order", "is_cover")
	ordering = ("order",)


# CONTATOS =============================================================================================================
class ContatoInline(GenericTabularInline):
	model = Contato
	extra = 1
	fields = ("type", "label", "value", "latitude", "longitude", "order")
	ordering = ("order",)


# ESTADOS ==============================================================================================================
@admin.register(Estado)
class EstadoAdmin(ModelAdmin):
	list_display = ("name", "abbreviation", "slug")
	search_fields = ("name", "abbreviation")
	prepopulated_fields = {"slug": ("name",)}
	inlines = [ImagemInline, ContatoInline]


# IGRs ==============================================================================================================
@admin.register(IGR)
class IGRAdmin(ModelAdmin):
	list_display = ("name", "slug")
	search_fields = ("name",)
	prepopulated_fields = {"slug": ("name",)}
	inlines = [ImagemInline, ContatoInline]


# CIDADES ==============================================================================================================
class CityScopedAdminMixin:
	cidade_lookup = "cidade"

	def _managed_cidade(self, request):
		if request.user.is_superuser:
			return None
		try:
			return request.user.gestor_cidade.cidade
		except GestorCidade.DoesNotExist:
			return None

	def get_queryset(self, request):
		qs = super().get_queryset(request)
		if request.user.is_superuser:
			return qs
		cidade = self._managed_cidade(request)
		if cidade is None:
			return qs.none()
		if self.cidade_lookup == "pk":
			return qs.filter(pk=cidade.pk)
		return qs.filter(**{self.cidade_lookup: cidade})

	def _obj_matches_managed_cidade(self, request, obj):
		cidade = self._managed_cidade(request)
		if cidade is None:
			return False
		obj_cidade = obj if self.cidade_lookup == "pk" else getattr(obj, self.cidade_lookup, None)
		return obj_cidade == cidade

	def has_change_permission(self, request, obj=None):
		if request.user.is_superuser or obj is None:
			return super().has_change_permission(request, obj)
		return super().has_change_permission(request, obj) and self._obj_matches_managed_cidade(request, obj)

	def has_delete_permission(self, request, obj=None):
		if request.user.is_superuser or obj is None:
			return super().has_delete_permission(request, obj)
		return super().has_delete_permission(request, obj) and self._obj_matches_managed_cidade(request, obj)


class CidadeDataInline(admin.TabularInline):
	model = CidadeData
	extra = 0
	fields = tuple(field.name for field in CidadeData._meta.fields if field.name not in {"id", "cidade"})

	def get_readonly_fields(self, request, obj=None):
		return list(self.fields)


@admin.register(Cidade)
class CidadeAdmin(CityScopedAdminMixin, ModelAdmin):
	cidade_lookup = "pk"

	list_display = ("name", "state", "slug")
	list_filter = ("state",)
	search_fields = ("name", "ibge_code")
	prepopulated_fields = {"slug": ("name",)}
	autocomplete_fields = ("state",)
	filter_horizontal = ("igrs",)
	inlines = [ImagemInline, ContatoInline, CidadeDataInline]

	def has_add_permission(self, request):
		return request.user.is_superuser

	#
	# def get_readonly_fields(self, request, obj=None):
	#   readonly = [ "hospedagens", "restaurantes", "populacao", "pib", ]
	#   return readonly


# EVENTOS ==============================================================================================================
@admin.register(Evento)
class EventoAdmin(CityScopedAdminMixin, ModelAdmin):
	cidade_lookup = "cidade"

	list_display = ("name", "cidade", "start_date", "end_date", "is_featured", "popularity")
	list_filter = ("is_featured", "cidade__state", "cidade")
	search_fields = ("name",)
	prepopulated_fields = {"slug": ("name",)}
	autocomplete_fields = ("cidade",)
	date_hierarchy = "start_date"
	inlines = [ImagemInline, ContatoInline]

	def has_add_permission(self, request):
		if request.user.is_superuser:
			return True
		return self._managed_cidade(request) is not None

	def get_form(self, request, obj=None, **kwargs):
		form = super().get_form(request, obj, **kwargs)
		cidade = self._managed_cidade(request)
		if cidade is not None and "cidade" in form.base_fields:
			# Lock the FK to their own city instead of letting them pick.
			form.base_fields["cidade"].queryset = Cidade.objects.filter(pk=cidade.pk)
			form.base_fields["cidade"].initial = cidade
			form.base_fields["cidade"].disabled = True
		return form

	def save_model(self, request, obj, form, change):
		cidade = self._managed_cidade(request)
		if cidade is not None:
			obj.cidade = cidade  # belt-and-suspenders against tampering
		super().save_model(request, obj, form, change)


# PONTOS TURÍSTICOS ====================================================================================================
@admin.register(PontoTuristico)
class PontoTuristicoAdmin(CityScopedAdminMixin, ModelAdmin):
	cidade_lookup = "cidade"

	list_display = ("name", "category", "cidade", "is_featured", "popularity", "slug")
	list_filter = ("is_featured", "category", "cidade__state", "cidade")
	search_fields = ("name", "category")
	prepopulated_fields = {"slug": ("name",)}
	autocomplete_fields = ("cidade",)
	inlines = [ImagemInline, ContatoInline]

	def has_add_permission(self, request):
		if request.user.is_superuser:
			return True
		return self._managed_cidade(request) is not None

	def get_form(self, request, obj=None, **kwargs):
		form = super().get_form(request, obj, **kwargs)
		cidade = self._managed_cidade(request)
		if cidade is not None and "cidade" in form.base_fields:
			form.base_fields["cidade"].queryset = Cidade.objects.filter(pk=cidade.pk)
			form.base_fields["cidade"].initial = cidade
			form.base_fields["cidade"].disabled = True
		return form

	def save_model(self, request, obj, form, change):
		cidade = self._managed_cidade(request)
		if cidade is not None:
			obj.cidade = cidade
		super().save_model(request, obj, form, change)


# NOTÍCIAS =============================================================================================================
@admin.register(Noticia)
class NoticiaAdmin(ModelAdmin):
	list_display = ("title", "published_at", "is_featured", "cidade", "igr")
	list_filter = ("is_featured", "category", "cidade__state", "igr")
	search_fields = ("title", "summary", "author")
	prepopulated_fields = {"slug": ("title",)}
	autocomplete_fields = ("cidade", "igr")
	date_hierarchy = "published_at"
	inlines = [ImagemInline]


# GESTORES =============================================================================================================
@admin.register(GestorCidade)
class GestorCidadeAdmin(ModelAdmin):
	# Superuser-only: this is how you assign a manager to a city.
	list_display = ("user", "cidade")
	autocomplete_fields = ("user", "cidade")

	def has_module_permission(self, request):
		return request.user.is_superuser

	def has_view_permission(self, request, obj=None):
		return request.user.is_superuser

	def has_add_permission(self, request):
		return request.user.is_superuser

	def has_change_permission(self, request, obj=None):
		return request.user.is_superuser

	def has_delete_permission(self, request, obj=None):
		return request.user.is_superuser


@admin.register(GestorIGR)
class GestorIGRAdmin(ModelAdmin):
	list_display = ("user", "igr")
	autocomplete_fields = ("user", "igr")

	def has_module_permission(self, request):
		return request.user.is_superuser

	def has_view_permission(self, request, obj=None):
		return request.user.is_superuser

	def has_add_permission(self, request):
		return request.user.is_superuser

	def has_change_permission(self, request, obj=None):
		return request.user.is_superuser

	def has_delete_permission(self, request, obj=None):
		return request.user.is_superuser


@admin.register(EstabelecimentoGeo)
class EstabelecimentoGeoAdmin(ModelAdmin):
	list_display = ("nome", "categoria", "cidade", "latitude", "longitude")
	list_filter = ("categoria", "cidade__state", "cidade")
	search_fields = ("nome", "cnpj_completo", "cidade__name")
	autocomplete_fields = ("cidade",)
	inlines = [ImagemInline]


@admin.register(SolicitacaoGestor)
class SolicitacaoGestorAdmin(ModelAdmin):
	list_display = (
		"protocolo",
		"nome",
		"email",
		"tipo_vinculo",
		"cidade_nome",
		"igr_nome",
		"status",
		"email_enviado",
		"created_at",
	)
	list_filter = ("status", "tipo_vinculo", "email_enviado")
	search_fields = ("protocolo", "nome", "email", "username_sugerido", "cidade_nome", "igr_nome")
	readonly_fields = ("created_at", "analisado_em", "analisado_por", "usuario_criado")
