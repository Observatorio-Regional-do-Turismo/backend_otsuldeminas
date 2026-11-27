from django.db.models import Q
from django.utils import timezone
from django_filters import rest_framework as django_filters
from .models import Cidade, EstabelecimentoGeo, Estado, Evento, IGR, Noticia, PontoTuristico


class EstadoFilter(django_filters.FilterSet):
	name = django_filters.CharFilter(lookup_expr="icontains")
	abbreviation = django_filters.CharFilter(lookup_expr="iexact")

	class Meta:
		model = Estado
		fields = ["name", "abbreviation"]


class IGRFilter(django_filters.FilterSet):
	name = django_filters.CharFilter(lookup_expr="icontains")
	slug = django_filters.CharFilter(lookup_expr="iexact")

	class Meta:
		model = IGR
		fields = ["name", "slug"]


class CidadeFilter(django_filters.FilterSet):
	name = django_filters.CharFilter(lookup_expr="icontains")
	slug = django_filters.CharFilter(lookup_expr="iexact")
	ibge_code = django_filters.CharFilter(lookup_expr="exact")
	estado = django_filters.CharFilter(field_name="state__id", lookup_expr="exact")
	igr = django_filters.CharFilter(field_name="igrs__id", lookup_expr="exact", distinct=True)

	class Meta:
		model = Cidade
		fields = ["name", "slug", "ibge_code", "estado", "igr"]


class EventoFilter(django_filters.FilterSet):
	name = django_filters.CharFilter(lookup_expr="icontains")
	slug = django_filters.CharFilter(lookup_expr="iexact")
	cidade = django_filters.CharFilter(field_name="cidade__id", lookup_expr="exact")
	estado = django_filters.CharFilter(field_name="cidade__state__id", lookup_expr="exact")
	igr = django_filters.CharFilter(field_name="cidade__igrs__id", lookup_expr="exact", distinct=True)
	ibge_code = django_filters.CharFilter(field_name="cidade__ibge_code", lookup_expr="exact")
	is_featured = django_filters.BooleanFilter()
	start_date = django_filters.IsoDateTimeFilter(lookup_expr="exact")
	end_date = django_filters.IsoDateTimeFilter(lookup_expr="exact")
	start_after = django_filters.IsoDateTimeFilter(field_name="start_date", lookup_expr="gte")
	start_before = django_filters.IsoDateTimeFilter(field_name="start_date", lookup_expr="lte")
	end_after = django_filters.IsoDateTimeFilter(field_name="end_date", lookup_expr="gte")
	end_before = django_filters.IsoDateTimeFilter(field_name="end_date", lookup_expr="lte")
	period = django_filters.CharFilter(method="filter_period")

	def filter_period(self, queryset, _name, value):
		now = timezone.now()
		val = (value or "").strip().lower()
		if val == "upcoming":
			return queryset.filter(Q(end_date__gte=now) | Q(end_date__isnull=True, start_date__gte=now))
		if val == "past":
			return queryset.filter(Q(end_date__lt=now) | Q(end_date__isnull=True, start_date__lt=now))
		return queryset

	class Meta:
		model = Evento
		fields = [
			"name",
			"slug",
			"cidade",
			"estado",
			"igr",
			"ibge_code",
			"is_featured",
			"start_date",
			"end_date",
			"start_after",
			"start_before",
			"end_after",
			"end_before",
			"period",
		]


class PontoTuristicoFilter(django_filters.FilterSet):
	name = django_filters.CharFilter(lookup_expr="icontains")
	slug = django_filters.CharFilter(lookup_expr="iexact")
	category = django_filters.CharFilter(lookup_expr="icontains")
	is_featured = django_filters.BooleanFilter()
	cidade = django_filters.CharFilter(field_name="cidade__id", lookup_expr="exact")
	estado = django_filters.CharFilter(field_name="cidade__state__id", lookup_expr="exact")
	igr = django_filters.CharFilter(field_name="cidade__igrs__id", lookup_expr="exact", distinct=True)
	ibge_code = django_filters.CharFilter(field_name="cidade__ibge_code", lookup_expr="exact")

	class Meta:
		model = PontoTuristico
		fields = ["name", "slug", "category", "is_featured", "cidade", "estado", "igr", "ibge_code"]


class NoticiaFilter(django_filters.FilterSet):
	title = django_filters.CharFilter(lookup_expr="icontains")
	slug = django_filters.CharFilter(lookup_expr="iexact")
	category = django_filters.CharFilter(lookup_expr="icontains")
	cidade = django_filters.NumberFilter(field_name="cidade__id")
	igr = django_filters.NumberFilter(field_name="igr__id")
	estado = django_filters.NumberFilter(field_name="cidade__state__id")
	is_featured = django_filters.BooleanFilter()
	published_after = django_filters.IsoDateTimeFilter(field_name="published_at", lookup_expr="gte")
	published_before = django_filters.IsoDateTimeFilter(field_name="published_at", lookup_expr="lte")
	scope = django_filters.CharFilter(method="filter_scope")

	def filter_scope(self, queryset, _name, value):
		val = (value or "").strip().lower()
		if val == "cidades":
			return queryset.filter(cidade__isnull=False)
		if val == "igrs":
			return queryset.filter(igr__isnull=False)
		return queryset

	class Meta:
		model = Noticia
		fields = [
			"title",
			"slug",
			"category",
			"cidade",
			"igr",
			"estado",
			"is_featured",
			"published_after",
			"published_before",
			"scope",
		]


class EstabelecimentoGeoFilter(django_filters.FilterSet):
	nome = django_filters.CharFilter(lookup_expr="icontains")
	categoria = django_filters.CharFilter(lookup_expr="icontains")
	cidade = django_filters.NumberFilter(field_name="cidade__id")
	igr = django_filters.NumberFilter(field_name="cidade__igrs__id", distinct=True)
	estado = django_filters.NumberFilter(field_name="cidade__state__id")

	class Meta:
		model = EstabelecimentoGeo
		fields = ["nome", "categoria", "cidade", "igr", "estado"]
