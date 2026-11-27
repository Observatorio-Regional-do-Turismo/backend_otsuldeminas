import json
import os
import re
from zoneinfo import ZoneInfo

import bleach
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.text import slugify
from django_celery_beat.models import ClockedSchedule, CrontabSchedule, IntervalSchedule, PeriodicTask
from django_celery_beat.validators import (
	day_of_month_validator,
	day_of_week_validator,
	hour_validator,
	minute_validator,
	month_of_year_validator,
)
from rest_framework import serializers

from etl.schedule_defaults import ALLOWED_ETL_TASKS

from .manager_auth import get_manager_allowed_cities, get_manager_scopes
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

MAX_IMAGE_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}


class ManagerImageSummarySerializer(serializers.ModelSerializer):
	class Meta:
		model = Imagem
		fields = ["id", "image", "alt_text", "caption", "order", "is_cover"]


RICH_TEXT_TAGS = {
	"a",
	"b",
	"blockquote",
	"br",
	"em",
	"h1",
	"h2",
	"h3",
	"h4",
	"h5",
	"h6",
	"hr",
	"i",
	"li",
	"ol",
	"p",
	"s",
	"span",
	"strong",
	"sub",
	"sup",
	"u",
	"ul",
	"table",
	"thead",
	"tbody",
	"tr",
	"th",
	"td",
}


def clean_rich_text(value):
	if not value:
		return ""
	return bleach.clean(
		value,
		tags=RICH_TEXT_TAGS,
		attributes={"a": ["href", "title", "target", "rel"]},
		protocols={"http", "https", "mailto"},
		strip=True,
		strip_comments=True,
	)


class ManagerCitySerializer(serializers.ModelSerializer):
	description = serializers.CharField(required=False, allow_blank=True)
	state_name = serializers.CharField(source="state.name", read_only=True)
	igrs = serializers.SerializerMethodField()
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)

	class Meta:
		model = Cidade
		fields = ["id", "name", "slug", "description", "state", "state_name", "igrs", "imagens"]
		read_only_fields = ["id", "state", "state_name", "igrs", "imagens"]

	def get_igrs(self, obj):
		return [{"id": igr.id, "name": igr.name, "slug": igr.slug} for igr in obj.igrs.all().order_by("name")]

	def to_representation(self, instance):
		data = super().to_representation(instance)
		data["description"] = clean_rich_text(data["description"])
		return data

	def validate_description(self, value):
		return clean_rich_text(value)


class ManagerIGRSerializer(serializers.ModelSerializer):
	description = serializers.CharField(required=False, allow_blank=True)
	cidades = serializers.SerializerMethodField()
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)

	class Meta:
		model = IGR
		fields = ["id", "name", "slug", "description", "cidades", "imagens"]
		read_only_fields = ["id", "cidades", "imagens"]

	def get_cidades(self, obj):
		return [{"id": c.id, "name": c.name, "slug": c.slug} for c in obj.cidades.all().order_by("name")]

	def to_representation(self, instance):
		data = super().to_representation(instance)
		data["description"] = clean_rich_text(data["description"])
		return data

	def validate_description(self, value):
		return clean_rich_text(value)


class ManagerNoticiaSerializer(serializers.ModelSerializer):
	content = serializers.CharField(required=False, allow_blank=True)
	summary = serializers.CharField(required=False, allow_blank=True)
	slug = serializers.SlugField(max_length=255, required=False, allow_blank=True)
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)
	tags = serializers.ListField(
		child=serializers.CharField(max_length=50),
		required=False,
		allow_empty=True,
	)

	class Meta:
		model = Noticia
		fields = [
			"id",
			"title",
			"slug",
			"summary",
			"content",
			"published_at",
			"is_featured",
			"cidade",
			"igr",
			"category",
			"author",
			"source_url",
			"tags",
			"imagens",
		]
		read_only_fields = ["id", "imagens"]

	def to_representation(self, instance):
		data = super().to_representation(instance)
		data["content"] = clean_rich_text(data["content"])
		return data

	def validate_content(self, value):
		return clean_rich_text(value)

	def validate(self, attrs):
		current_city, current_igr = get_manager_scopes(self.context["request"].user)
		city = attrs.get("cidade", getattr(self.instance, "cidade", None))
		igr = attrs.get("igr", getattr(self.instance, "igr", None))

		if self.instance is None:
			if city is None and current_city is not None:
				city = current_city
			if igr is None and city is not None:
				if current_igr is not None and city.igrs.filter(pk=current_igr.pk).exists():
					igr = current_igr
				else:
					igr = city.igrs.first()
			if igr is None and current_igr is not None:
				igr = current_igr

		city_is_in_scope = (
			city is None or city == current_city or (current_igr is not None and city.igrs.filter(pk=current_igr.pk).exists())
		)
		igr_is_in_scope = (
			igr is None or igr == current_igr or (current_city is not None and current_city.igrs.filter(pk=igr.pk).exists())
		)

		if not city_is_in_scope:
			raise serializers.ValidationError({"cidade": "Você não pode associar notícias a esta cidade."})
		if not igr_is_in_scope:
			raise serializers.ValidationError({"igr": "Você não pode associar notícias a esta IGR."})
		if city is None and igr is None:
			raise serializers.ValidationError("A notícia deve estar vinculada à sua cidade ou IGR.")

		attrs["cidade"] = city
		attrs["igr"] = igr

		raw_slug = attrs.get("slug") or getattr(self.instance, "slug", "")
		title_for_slug = attrs.get("title") or getattr(self.instance, "title", "")
		base_slug = slugify(raw_slug or title_for_slug) or "noticia"
		qs = Noticia.objects.exclude(pk=getattr(self.instance, "pk", None))
		candidate = base_slug
		counter = 2
		while qs.filter(slug=candidate).exists():
			candidate = f"{base_slug[:245]}-{counter}"
			counter += 1
		attrs["slug"] = candidate
		return attrs


def _resolve_city_in_scope(user, instance, provided_city):
	current_city, _ = get_manager_scopes(user)
	city = provided_city if provided_city is not None else getattr(instance, "cidade", None)
	if city is None and current_city is not None:
		city = current_city
	if city is None:
		raise serializers.ValidationError({"cidade": "Selecione uma cidade vinculada à sua gestão."})
	allowed_ids = set(get_manager_allowed_cities(user).values_list("id", flat=True))
	if city.pk not in allowed_ids:
		raise serializers.ValidationError({"cidade": "Você não pode associar registros a esta cidade."})
	return city


def _unique_city_slug(model_cls, city, raw_slug: str, name: str, exclude_pk=None) -> str:
	base_slug = slugify(raw_slug or name) or "registro"
	qs = model_cls.objects.filter(cidade=city)
	if exclude_pk is not None:
		qs = qs.exclude(pk=exclude_pk)
	candidate = base_slug
	counter = 2
	while qs.filter(slug=candidate).exists():
		candidate = f"{base_slug[:245]}-{counter}"
		counter += 1
	return candidate


class ManagerEventoSerializer(serializers.ModelSerializer):
	description = serializers.CharField(required=False, allow_blank=True)
	slug = serializers.SlugField(max_length=255, required=False, allow_blank=True)
	cidade = serializers.PrimaryKeyRelatedField(queryset=Cidade.objects.all(), required=False)
	cidade_name = serializers.CharField(source="cidade.name", read_only=True)
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)

	class Meta:
		model = Evento
		fields = [
			"id",
			"name",
			"slug",
			"description",
			"start_date",
			"end_date",
			"is_featured",
			"popularity",
			"latitude",
			"longitude",
			"cidade",
			"cidade_name",
			"imagens",
		]
		read_only_fields = ["id", "cidade_name", "imagens"]
		validators = []

	def to_representation(self, instance):
		data = super().to_representation(instance)
		data["description"] = clean_rich_text(data["description"])
		return data

	def validate_description(self, value):
		return clean_rich_text(value)

	def validate(self, attrs):
		city = _resolve_city_in_scope(self.context["request"].user, self.instance, attrs.get("cidade"))
		attrs["cidade"] = city

		start_date = attrs.get("start_date", getattr(self.instance, "start_date", None))
		end_date = attrs.get("end_date", getattr(self.instance, "end_date", None))
		if start_date and end_date and end_date < start_date:
			raise serializers.ValidationError({"end_date": "A data de término deve ser igual ou posterior à data de início."})

		raw_slug = attrs.get("slug") or getattr(self.instance, "slug", "")
		name = attrs.get("name") or getattr(self.instance, "name", "")
		attrs["slug"] = _unique_city_slug(Evento, city, raw_slug, name, getattr(self.instance, "pk", None))
		return attrs


class ManagerPontoTuristicoSerializer(serializers.ModelSerializer):
	description = serializers.CharField(required=False, allow_blank=True)
	slug = serializers.SlugField(max_length=255, required=False, allow_blank=True)
	cidade = serializers.PrimaryKeyRelatedField(queryset=Cidade.objects.all(), required=False)
	cidade_name = serializers.CharField(source="cidade.name", read_only=True)
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)

	class Meta:
		model = PontoTuristico
		fields = [
			"id",
			"name",
			"slug",
			"category",
			"description",
			"is_featured",
			"popularity",
			"latitude",
			"longitude",
			"cidade",
			"cidade_name",
			"imagens",
		]
		read_only_fields = ["id", "cidade_name", "imagens"]
		validators = []

	def to_representation(self, instance):
		data = super().to_representation(instance)
		data["description"] = clean_rich_text(data["description"])
		return data

	def validate_description(self, value):
		return clean_rich_text(value)

	def validate(self, attrs):
		city = _resolve_city_in_scope(self.context["request"].user, self.instance, attrs.get("cidade"))
		attrs["cidade"] = city
		raw_slug = attrs.get("slug") or getattr(self.instance, "slug", "")
		name = attrs.get("name") or getattr(self.instance, "name", "")
		attrs["slug"] = _unique_city_slug(PontoTuristico, city, raw_slug, name, getattr(self.instance, "pk", None))
		return attrs


class ManagerLocalGeoSerializer(serializers.ModelSerializer):
	cidade = serializers.PrimaryKeyRelatedField(queryset=Cidade.objects.all(), required=False)
	cidade_name = serializers.CharField(source="cidade.name", read_only=True)
	cnpj_completo = serializers.CharField(max_length=14, required=False, allow_blank=True, allow_null=True)
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)

	class Meta:
		model = EstabelecimentoGeo
		fields = [
			"id",
			"cnpj_completo",
			"nome",
			"categoria",
			"endereco",
			"telefone",
			"cidade",
			"cidade_name",
			"latitude",
			"longitude",
			"imagens",
		]
		read_only_fields = ["id", "cidade_name", "imagens"]

	def validate_cnpj_completo(self, value):
		cleaned = (value or "").strip()
		return cleaned or None

	def validate(self, attrs):
		attrs["cidade"] = _resolve_city_in_scope(self.context["request"].user, self.instance, attrs.get("cidade"))
		return attrs


TARGET_MODELS = {
	"cidade": Cidade,
	"igr": IGR,
	"evento": Evento,
	"ponto_turistico": PontoTuristico,
	"noticia": Noticia,
	"local": EstabelecimentoGeo,
	"estado": Estado,
}


class ManagerImagemSerializer(serializers.ModelSerializer):
	target_type = serializers.ChoiceField(
		choices=list(TARGET_MODELS.keys()),
		write_only=True,
		required=False,
	)
	target_id = serializers.IntegerField(write_only=True, required=False)
	entity_type = serializers.SerializerMethodField(read_only=True)
	entity_id = serializers.IntegerField(source="object_id", read_only=True)

	class Meta:
		model = Imagem
		fields = [
			"id",
			"image",
			"alt_text",
			"caption",
			"order",
			"is_cover",
			"target_type",
			"target_id",
			"entity_type",
			"entity_id",
		]
		read_only_fields = ["id", "entity_type", "entity_id"]

	def get_entity_type(self, obj):
		return obj.content_type.model if obj.content_type else None

	def validate_image(self, value):
		if value is None:
			return value
		if getattr(value, "size", 0) > MAX_IMAGE_UPLOAD_BYTES:
			raise serializers.ValidationError("A imagem excede o limite máximo permitido de 10 MB.")
		ext = os.path.splitext(getattr(value, "name", "") or "")[1].lower()
		if ext and ext not in ALLOWED_IMAGE_EXTENSIONS:
			raise serializers.ValidationError("Formato não permitido. Envie apenas JPG, PNG, GIF ou WEBP.")
		return value

	def _ensure_target_in_scope(self, user, target_type: str, target_id: int):
		model_cls = TARGET_MODELS.get(target_type)
		if model_cls is None:
			raise serializers.ValidationError({"target_type": "Tipo de entidade inválido."})
		obj = model_cls.objects.filter(pk=target_id).first()
		if obj is None:
			raise serializers.ValidationError({"target_id": "Registro de destino não encontrado."})

		if user.is_superuser:
			return ContentType.objects.get_for_model(model_cls), obj.pk

		current_city, current_igr = get_manager_scopes(user)
		allowed_city_ids = set(get_manager_allowed_cities(user).values_list("id", flat=True))

		in_scope = False
		if target_type == "cidade":
			in_scope = current_city is not None and obj.pk == current_city.pk
		elif target_type == "igr":
			in_scope = current_igr is not None and obj.pk == current_igr.pk
		elif target_type in {"evento", "ponto_turistico", "local"}:
			in_scope = obj.cidade_id in allowed_city_ids
		elif target_type == "noticia":
			in_scope = (obj.cidade_id and obj.cidade_id in allowed_city_ids) or (
				current_igr is not None and obj.igr_id == current_igr.pk
			)

		if not in_scope:
			raise serializers.ValidationError("Você não tem permissão para gerenciar imagens deste registro.")
		return ContentType.objects.get_for_model(model_cls), obj.pk

	def validate(self, attrs):
		if self.instance is None:
			target_type = attrs.pop("target_type", None)
			target_id = attrs.pop("target_id", None)
			if not target_type or not target_id:
				raise serializers.ValidationError("Informe target_type e target_id para enviar a imagem.")
			ct, obj_id = self._ensure_target_in_scope(self.context["request"].user, target_type, target_id)
			attrs["content_type"] = ct
			attrs["object_id"] = obj_id
		else:
			attrs.pop("target_type", None)
			attrs.pop("target_id", None)
		return attrs

	@transaction.atomic
	def create(self, validated_data):
		if validated_data.get("is_cover"):
			Imagem.objects.filter(
				content_type=validated_data["content_type"],
				object_id=validated_data["object_id"],
				is_cover=True,
			).update(is_cover=False)
		return super().create(validated_data)

	@transaction.atomic
	def update(self, instance, validated_data):
		if validated_data.get("is_cover"):
			Imagem.objects.filter(
				content_type=instance.content_type,
				object_id=instance.object_id,
				is_cover=True,
			).exclude(pk=instance.pk).update(is_cover=False)
		return super().update(instance, validated_data)


# COORDENAÇÃO / SUPERUSUÁRIO: GESTORES =================================================================================
UserModel = get_user_model()


class ManagerAdminGestorSerializer(serializers.ModelSerializer):
	password = serializers.CharField(write_only=True, required=False, allow_blank=False)
	cidade = serializers.PrimaryKeyRelatedField(
		queryset=Cidade.objects.all(), required=False, allow_null=True, write_only=True
	)
	igr = serializers.PrimaryKeyRelatedField(queryset=IGR.objects.all(), required=False, allow_null=True, write_only=True)
	cidade_id = serializers.SerializerMethodField()
	cidade_name = serializers.SerializerMethodField()
	igr_id = serializers.SerializerMethodField()
	igr_name = serializers.SerializerMethodField()
	tipo = serializers.SerializerMethodField()

	class Meta:
		model = UserModel
		fields = [
			"id",
			"username",
			"email",
			"first_name",
			"last_name",
			"is_active",
			"is_staff",
			"date_joined",
			"last_login",
			"password",
			"cidade",
			"igr",
			"cidade_id",
			"cidade_name",
			"igr_id",
			"igr_name",
			"tipo",
		]
		read_only_fields = ["id", "date_joined", "last_login", "cidade_id", "cidade_name", "igr_id", "igr_name", "tipo"]

	def get_cidade_id(self, obj):
		try:
			return obj.gestor_cidade.cidade_id
		except GestorCidade.DoesNotExist:
			return None

	def get_cidade_name(self, obj):
		try:
			return obj.gestor_cidade.cidade.name
		except GestorCidade.DoesNotExist:
			return None

	def get_igr_id(self, obj):
		try:
			return obj.gestor_igr.igr_id
		except GestorIGR.DoesNotExist:
			return None

	def get_igr_name(self, obj):
		try:
			return obj.gestor_igr.igr.name
		except GestorIGR.DoesNotExist:
			return None

	def get_tipo(self, obj):
		has_city = self.get_cidade_id(obj) is not None
		has_igr = self.get_igr_id(obj) is not None
		if has_city and has_igr:
			return "ambos"
		if has_city:
			return "cidade"
		if has_igr:
			return "igr"
		return "sem_vinculo"

	def validate_password(self, value):
		try:
			validate_password(value, user=self.instance)
		except DjangoValidationError as exc:
			raise serializers.ValidationError(list(exc.messages)) from exc
		return value

	def validate(self, attrs):
		if self.instance is None:
			if not attrs.get("password"):
				raise serializers.ValidationError({"password": "Informe uma senha inicial para o gestor."})
			if attrs.get("cidade") is None and attrs.get("igr") is None:
				raise serializers.ValidationError("Associe o gestor a uma cidade e/ou IGR.")
		else:
			next_city = attrs["cidade"] if "cidade" in attrs else self.get_cidade_id(self.instance)
			next_igr = attrs["igr"] if "igr" in attrs else self.get_igr_id(self.instance)
			if next_city is None and next_igr is None:
				raise serializers.ValidationError("O gestor deve permanecer vinculado a uma cidade e/ou IGR.")
		return attrs

	@transaction.atomic
	def create(self, validated_data):
		cidade = validated_data.pop("cidade", None)
		igr = validated_data.pop("igr", None)
		password = validated_data.pop("password")
		user = UserModel.objects.create_user(
			username=validated_data["username"],
			email=validated_data.get("email", ""),
			password=password,
			first_name=validated_data.get("first_name", ""),
			last_name=validated_data.get("last_name", ""),
			is_active=validated_data.get("is_active", True),
			is_staff=bool(validated_data.get("is_staff", False)),
			is_superuser=False,
		)
		if cidade is not None:
			GestorCidade.objects.create(user=user, cidade=cidade)
		if igr is not None:
			GestorIGR.objects.create(user=user, igr=igr)
		return user

	@transaction.atomic
	def update(self, instance, validated_data):
		cidade_sent = "cidade" in validated_data
		igr_sent = "igr" in validated_data
		cidade = validated_data.pop("cidade", None)
		igr = validated_data.pop("igr", None)
		validated_data.pop("password", None)

		for field in ("username", "email", "first_name", "last_name", "is_active", "is_staff"):
			if field in validated_data:
				setattr(instance, field, validated_data[field])
		instance.is_superuser = False
		instance.save()

		if cidade_sent:
			if cidade is None:
				GestorCidade.objects.filter(user=instance).delete()
			else:
				GestorCidade.objects.update_or_create(user=instance, defaults={"cidade": cidade})

		if igr_sent:
			if igr is None:
				GestorIGR.objects.filter(user=instance).delete()
			else:
				GestorIGR.objects.update_or_create(user=instance, defaults={"igr": igr})

		return instance


class ManagerAdminPasswordResetSerializer(serializers.Serializer):
	new_password = serializers.CharField(write_only=True, min_length=8)
	confirm_password = serializers.CharField(write_only=True, required=False, allow_blank=True)

	def validate(self, attrs):
		new_password = attrs["new_password"]
		confirm_password = attrs.get("confirm_password")
		if confirm_password is not None and confirm_password != "" and new_password != confirm_password:
			raise serializers.ValidationError({"confirm_password": "As senhas informadas não coincidem."})

		target_user = self.context.get("target_user")
		try:
			validate_password(new_password, user=target_user)
		except DjangoValidationError as exc:
			raise serializers.ValidationError({"new_password": list(exc.messages)}) from exc
		return attrs


# COORDENAÇÃO / SUPERUSUÁRIO: ESTADOS, IGRs, CIDADES E TASKS ETL ========================================================
class ManagerAdminEstadoSerializer(serializers.ModelSerializer):
	class Meta:
		model = Estado
		fields = ["id", "name", "slug", "abbreviation"]


class ManagerAdminIGRSerializer(serializers.ModelSerializer):
	slug = serializers.SlugField(max_length=255, required=False, allow_blank=True)
	description = serializers.CharField(required=False, allow_blank=True)
	cidades_count = serializers.SerializerMethodField()
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)

	class Meta:
		model = IGR
		fields = ["id", "name", "slug", "description", "cidades_count", "imagens"]
		read_only_fields = ["id", "cidades_count", "imagens"]

	def get_cidades_count(self, obj):
		return getattr(obj, "cidades_count", obj.cidades.count())

	def to_representation(self, instance):
		data = super().to_representation(instance)
		data["description"] = clean_rich_text(data["description"])
		return data

	def validate_description(self, value):
		return clean_rich_text(value)

	def validate(self, attrs):
		raw_slug = attrs.get("slug") or getattr(self.instance, "slug", "")
		name = attrs.get("name") or getattr(self.instance, "name", "")
		base_slug = slugify(raw_slug or name) or "igr"
		qs = IGR.objects.exclude(pk=getattr(self.instance, "pk", None))
		candidate = base_slug
		counter = 2
		while qs.filter(slug=candidate).exists():
			candidate = f"{base_slug[:245]}-{counter}"
			counter += 1
		attrs["slug"] = candidate
		return attrs


class ManagerAdminCidadeSerializer(serializers.ModelSerializer):
	slug = serializers.SlugField(max_length=255, required=False, allow_blank=True)
	description = serializers.CharField(required=False, allow_blank=True)
	ibge_code = serializers.CharField(max_length=7, required=False, allow_blank=True, allow_null=True)
	state_name = serializers.CharField(source="state.name", read_only=True)
	igrs = serializers.PrimaryKeyRelatedField(many=True, queryset=IGR.objects.all(), required=False)
	igrs_info = serializers.SerializerMethodField()
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)

	class Meta:
		model = Cidade
		fields = [
			"id",
			"name",
			"slug",
			"description",
			"ibge_code",
			"latitude",
			"longitude",
			"state",
			"state_name",
			"igrs",
			"igrs_info",
			"imagens",
		]
		read_only_fields = ["id", "state_name", "igrs_info", "imagens"]
		validators = []

	def get_igrs_info(self, obj):
		return [{"id": igr.id, "name": igr.name, "slug": igr.slug} for igr in obj.igrs.all().order_by("name")]

	def to_representation(self, instance):
		data = super().to_representation(instance)
		data["description"] = clean_rich_text(data["description"])
		return data

	def validate_description(self, value):
		return clean_rich_text(value)

	def validate_ibge_code(self, value):
		cleaned = (value or "").strip()
		if not cleaned:
			return None
		if not re.fullmatch(r"\d{7}", cleaned):
			raise serializers.ValidationError("O código IBGE deve conter exatamente 7 dígitos numéricos.")
		qs = Cidade.objects.filter(ibge_code=cleaned).exclude(pk=getattr(self.instance, "pk", None))
		if qs.exists():
			raise serializers.ValidationError("Já existe outra cidade cadastrada com este código IBGE.")
		return cleaned

	def validate(self, attrs):
		state = attrs.get("state") or getattr(self.instance, "state", None)
		if state is None:
			raise serializers.ValidationError({"state": "Selecione o estado da cidade."})
		raw_slug = attrs.get("slug") or getattr(self.instance, "slug", "")
		name = attrs.get("name") or getattr(self.instance, "name", "")
		attrs["slug"] = self._unique_state_slug(state, raw_slug, name)
		return attrs

	def _unique_state_slug(self, state, raw_slug: str, name: str) -> str:
		base_slug = slugify(raw_slug or name) or "cidade"
		qs = Cidade.objects.filter(state=state).exclude(pk=getattr(self.instance, "pk", None))
		candidate = base_slug
		counter = 2
		while qs.filter(slug=candidate).exists():
			candidate = f"{base_slug[:245]}-{counter}"
			counter += 1
		return candidate

	@transaction.atomic
	def create(self, validated_data):
		igrs = validated_data.pop("igrs", [])
		cidade = super().create(validated_data)
		if igrs:
			cidade.igrs.set(igrs)
		return cidade

	@transaction.atomic
	def update(self, instance, validated_data):
		igrs = validated_data.pop("igrs", None)
		cidade = super().update(instance, validated_data)
		if igrs is not None:
			cidade.igrs.set(igrs)
		return cidade


def _parse_task_kwargs(raw_kwargs: str) -> dict:
	try:
		parsed = json.loads(raw_kwargs or "{}")
		return parsed if isinstance(parsed, dict) else {}
	except (json.JSONDecodeError, TypeError):
		return {}


def _format_interval_pt(interval: IntervalSchedule) -> str:
	labels = {
		"minutes": ("minuto", "minutos"),
		"hours": ("hora", "horas"),
		"days": ("dia", "dias"),
		"seconds": ("segundo", "segundos"),
		"microseconds": ("microssegundo", "microssegundos"),
	}
	singular, plural = labels.get(interval.period, (interval.period, interval.period))
	unit = singular if interval.every == 1 else plural
	return f"A cada {interval.every} {unit}"


def _format_crontab_pt(cron: CrontabSchedule) -> str:
	hora = f"{cron.hour.zfill(2) if cron.hour.isdigit() else cron.hour}:{cron.minute.zfill(2) if cron.minute.isdigit() else cron.minute}"
	if cron.day_of_month == "*" and cron.month_of_year == "*" and cron.day_of_week == "*":
		return f"Diariamente às {hora}"
	if cron.day_of_month == "*" and cron.month_of_year == "*":
		return f"Semanalmente (dia {cron.day_of_week}) às {hora}"
	if cron.month_of_year == "*" and cron.day_of_week == "*":
		return f"Mensalmente no dia {cron.day_of_month} às {hora}"
	return f"Cron ({cron.minute} {cron.hour} {cron.day_of_month} {cron.month_of_year} {cron.day_of_week})"


class ManagerAdminPeriodicTaskSerializer(serializers.ModelSerializer):
	label = serializers.SerializerMethodField()
	category = serializers.SerializerMethodField()
	task_description = serializers.SerializerMethodField()
	allowed_params = serializers.SerializerMethodField()
	kwargs_dict = serializers.SerializerMethodField()
	schedule_type = serializers.SerializerMethodField()
	schedule_display = serializers.SerializerMethodField()
	crontab = serializers.SerializerMethodField()
	interval = serializers.SerializerMethodField()
	clocked = serializers.SerializerMethodField()

	class Meta:
		model = PeriodicTask
		fields = [
			"id",
			"name",
			"label",
			"category",
			"task",
			"description",
			"task_description",
			"enabled",
			"one_off",
			"kwargs_dict",
			"allowed_params",
			"schedule_type",
			"schedule_display",
			"crontab",
			"interval",
			"clocked",
			"last_run_at",
			"total_run_count",
			"date_changed",
		]

	def _meta_info(self, obj):
		return ALLOWED_ETL_TASKS.get(obj.task, {})

	def get_label(self, obj):
		meta = self._meta_info(obj)
		kw = _parse_task_kwargs(obj.kwargs)
		arquivo = kw.get("nome_arquivo_servidor")
		base = meta.get("label", obj.name)
		return f"{base} ({arquivo})" if arquivo else base

	def get_category(self, obj):
		return self._meta_info(obj).get("category", "ETL")

	def get_task_description(self, obj):
		return self._meta_info(obj).get("description", obj.description or "")

	def get_allowed_params(self, obj):
		return self._meta_info(obj).get("params", [])

	def get_kwargs_dict(self, obj):
		return _parse_task_kwargs(obj.kwargs)

	def get_schedule_type(self, obj):
		if obj.clocked_id:
			return "clocked"
		if obj.interval_id:
			return "interval"
		return "crontab"

	def get_schedule_display(self, obj):
		if obj.clocked_id and obj.clocked:
			return f"Execução única em {obj.clocked.clocked_time.strftime('%d/%m/%Y %H:%M')}"
		if obj.interval_id and obj.interval:
			return _format_interval_pt(obj.interval)
		if obj.crontab_id and obj.crontab:
			return _format_crontab_pt(obj.crontab)
		return "Sem agendamento"

	def get_crontab(self, obj):
		if not obj.crontab_id or not obj.crontab:
			return None
		return {
			"minute": obj.crontab.minute,
			"hour": obj.crontab.hour,
			"day_of_month": obj.crontab.day_of_month,
			"month_of_year": obj.crontab.month_of_year,
			"day_of_week": obj.crontab.day_of_week,
		}

	def get_interval(self, obj):
		if not obj.interval_id or not obj.interval:
			return None
		return {
			"every": obj.interval.every,
			"period": obj.interval.period,
		}

	def get_clocked(self, obj):
		if not obj.clocked_id or not obj.clocked:
			return None
		return {
			"clocked_time": obj.clocked.clocked_time.isoformat(),
		}


class _CrontabInputSerializer(serializers.Serializer):
	minute = serializers.CharField(max_length=240, default="*")
	hour = serializers.CharField(max_length=96, default="*")
	day_of_month = serializers.CharField(max_length=124, default="*")
	month_of_year = serializers.CharField(max_length=64, default="*")
	day_of_week = serializers.CharField(max_length=64, default="*")

	def validate_minute(self, value):
		minute_validator(value)
		return value

	def validate_hour(self, value):
		hour_validator(value)
		return value

	def validate_day_of_month(self, value):
		day_of_month_validator(value)
		return value

	def validate_month_of_year(self, value):
		month_of_year_validator(value)
		return value

	def validate_day_of_week(self, value):
		day_of_week_validator(value)
		return value


class _IntervalInputSerializer(serializers.Serializer):
	every = serializers.IntegerField(min_value=1, max_value=36500)
	period = serializers.ChoiceField(choices=["minutes", "hours", "days"])


class _ClockedInputSerializer(serializers.Serializer):
	clocked_time = serializers.DateTimeField()


class ManagerAdminTaskUpdateSerializer(serializers.Serializer):
	enabled = serializers.BooleanField(required=False)
	one_off = serializers.BooleanField(required=False)
	schedule_type = serializers.ChoiceField(choices=["crontab", "interval", "clocked"], required=False)
	crontab = _CrontabInputSerializer(required=False)
	interval = _IntervalInputSerializer(required=False)
	clocked = _ClockedInputSerializer(required=False)

	def validate(self, attrs):
		schedule_type = attrs.get("schedule_type")
		if schedule_type == "crontab" and "crontab" not in attrs:
			raise serializers.ValidationError({"crontab": "Informe os campos do agendamento Crontab."})
		if schedule_type == "interval" and "interval" not in attrs:
			raise serializers.ValidationError({"interval": "Informe o intervalo e a unidade de frequência."})
		if schedule_type == "clocked" and "clocked" not in attrs:
			raise serializers.ValidationError({"clocked": "Informe a data e hora de execução."})
		return attrs

	@transaction.atomic
	def update(self, instance, validated_data):
		if "enabled" in validated_data:
			instance.enabled = validated_data["enabled"]

		schedule_type = validated_data.get("schedule_type")
		if schedule_type == "crontab":
			cron_data = validated_data["crontab"]
			tz_name = getattr(settings, "CELERY_TIMEZONE", "America/Sao_Paulo") or "America/Sao_Paulo"
			tz = ZoneInfo(tz_name)
			cron_obj = CrontabSchedule.objects.filter(timezone=tz, **cron_data).first()
			if cron_obj is None:
				cron_obj = CrontabSchedule.objects.create(timezone=tz, **cron_data)
			instance.crontab = cron_obj
			instance.interval = None
			instance.clocked = None
			instance.solar = None
			instance.one_off = bool(validated_data.get("one_off", False))
		elif schedule_type == "interval":
			iv_data = validated_data["interval"]
			iv_obj = IntervalSchedule.objects.filter(**iv_data).first()
			if iv_obj is None:
				iv_obj = IntervalSchedule.objects.create(**iv_data)
			instance.interval = iv_obj
			instance.crontab = None
			instance.clocked = None
			instance.solar = None
			instance.one_off = bool(validated_data.get("one_off", False))
		elif schedule_type == "clocked":
			clocked_time = validated_data["clocked"]["clocked_time"]
			clocked_obj = ClockedSchedule.objects.filter(clocked_time=clocked_time).first()
			if clocked_obj is None:
				clocked_obj = ClockedSchedule.objects.create(clocked_time=clocked_time)
			instance.clocked = clocked_obj
			instance.crontab = None
			instance.interval = None
			instance.solar = None
			instance.one_off = True
		elif "one_off" in validated_data and not instance.clocked_id:
			instance.one_off = validated_data["one_off"]

		instance.save()
		return instance


class ManagerAdminTaskRunSerializer(serializers.Serializer):
	cidade_id = serializers.IntegerField(required=False, allow_null=True, min_value=1)
	data = serializers.CharField(required=False, allow_blank=True, max_length=7)
	ano = serializers.IntegerField(required=False, allow_null=True, min_value=1990, max_value=2100)
	mes = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=12)

	def validate_cidade_id(self, value):
		if value is not None and not Cidade.objects.filter(pk=value).exists():
			raise serializers.ValidationError("Cidade não encontrada.")
		return value

	def validate_data(self, value):
		cleaned = (value or "").strip()
		if cleaned and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", cleaned):
			raise serializers.ValidationError("Informe a competência no formato YYYY-MM (ex.: 2026-09).")
		return cleaned

	def validate(self, attrs):
		task_name = self.context.get("task_name")
		allowed_param_names = {p["name"] for p in ALLOWED_ETL_TASKS.get(task_name, {}).get("params", [])}
		overrides = {}
		for key, val in attrs.items():
			if val is None or val == "":
				continue
			if key not in allowed_param_names:
				raise serializers.ValidationError({key: f"Parâmetro '{key}' não é aceito por esta task."})
			overrides[key] = val
		if task_name == "etl.tasks.task_coletar_arquivos_caged":
			if ("ano" in overrides) != ("mes" in overrides):
				raise serializers.ValidationError(
					"Para coleta manual do CAGED, informe tanto ano quanto mês (ou deixe ambos vazios)."
				)
		return overrides


# COORDENAÇÃO / SUPERUSUÁRIO: CONTEÚDOS E IMAGENS (EVENTOS, NOTÍCIAS, ATRATIVOS, RESTAURANTES/LOCAIS) ===================
class ManagerAdminEventoSerializer(serializers.ModelSerializer):
	description = serializers.CharField(required=False, allow_blank=True)
	slug = serializers.SlugField(max_length=255, required=False, allow_blank=True)
	cidade = serializers.PrimaryKeyRelatedField(queryset=Cidade.objects.all())
	cidade_name = serializers.CharField(source="cidade.name", read_only=True)
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)

	class Meta:
		model = Evento
		fields = [
			"id",
			"name",
			"slug",
			"description",
			"start_date",
			"end_date",
			"is_featured",
			"popularity",
			"latitude",
			"longitude",
			"cidade",
			"cidade_name",
			"imagens",
		]
		read_only_fields = ["id", "cidade_name", "imagens"]
		validators = []

	def to_representation(self, instance):
		data = super().to_representation(instance)
		data["description"] = clean_rich_text(data["description"])
		return data

	def validate_description(self, value):
		return clean_rich_text(value)

	def validate(self, attrs):
		city = attrs.get("cidade") or getattr(self.instance, "cidade", None)
		if city is None:
			raise serializers.ValidationError({"cidade": "Selecione o município do evento."})
		start_date = attrs.get("start_date", getattr(self.instance, "start_date", None))
		end_date = attrs.get("end_date", getattr(self.instance, "end_date", None))
		if start_date and end_date and end_date < start_date:
			raise serializers.ValidationError({"end_date": "A data de término deve ser igual ou posterior à data de início."})
		raw_slug = attrs.get("slug") or getattr(self.instance, "slug", "")
		name = attrs.get("name") or getattr(self.instance, "name", "")
		attrs["slug"] = _unique_city_slug(Evento, city, raw_slug, name, getattr(self.instance, "pk", None))
		return attrs


class ManagerAdminNoticiaSerializer(serializers.ModelSerializer):
	content = serializers.CharField(required=False, allow_blank=True)
	summary = serializers.CharField(required=False, allow_blank=True)
	slug = serializers.SlugField(max_length=255, required=False, allow_blank=True)
	cidade = serializers.PrimaryKeyRelatedField(queryset=Cidade.objects.all(), required=False, allow_null=True)
	igr = serializers.PrimaryKeyRelatedField(queryset=IGR.objects.all(), required=False, allow_null=True)
	cidade_name = serializers.CharField(source="cidade.name", read_only=True, allow_null=True)
	igr_name = serializers.CharField(source="igr.name", read_only=True, allow_null=True)
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)
	tags = serializers.ListField(child=serializers.CharField(max_length=50), required=False, allow_empty=True)

	class Meta:
		model = Noticia
		fields = [
			"id",
			"title",
			"slug",
			"summary",
			"content",
			"published_at",
			"is_featured",
			"cidade",
			"cidade_name",
			"igr",
			"igr_name",
			"category",
			"author",
			"source_url",
			"tags",
			"imagens",
		]
		read_only_fields = ["id", "cidade_name", "igr_name", "imagens"]

	def to_representation(self, instance):
		data = super().to_representation(instance)
		data["content"] = clean_rich_text(data["content"])
		return data

	def validate_content(self, value):
		return clean_rich_text(value)

	def validate(self, attrs):
		raw_slug = attrs.get("slug") or getattr(self.instance, "slug", "")
		title_for_slug = attrs.get("title") or getattr(self.instance, "title", "")
		base_slug = slugify(raw_slug or title_for_slug) or "noticia"
		qs = Noticia.objects.exclude(pk=getattr(self.instance, "pk", None))
		candidate = base_slug
		counter = 2
		while qs.filter(slug=candidate).exists():
			candidate = f"{base_slug[:245]}-{counter}"
			counter += 1
		attrs["slug"] = candidate
		return attrs


class ManagerAdminPontoTuristicoSerializer(serializers.ModelSerializer):
	description = serializers.CharField(required=False, allow_blank=True)
	slug = serializers.SlugField(max_length=255, required=False, allow_blank=True)
	cidade = serializers.PrimaryKeyRelatedField(queryset=Cidade.objects.all())
	cidade_name = serializers.CharField(source="cidade.name", read_only=True)
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)

	class Meta:
		model = PontoTuristico
		fields = [
			"id",
			"name",
			"slug",
			"category",
			"description",
			"is_featured",
			"popularity",
			"latitude",
			"longitude",
			"cidade",
			"cidade_name",
			"imagens",
		]
		read_only_fields = ["id", "cidade_name", "imagens"]
		validators = []

	def to_representation(self, instance):
		data = super().to_representation(instance)
		data["description"] = clean_rich_text(data["description"])
		return data

	def validate_description(self, value):
		return clean_rich_text(value)

	def validate(self, attrs):
		city = attrs.get("cidade") or getattr(self.instance, "cidade", None)
		if city is None:
			raise serializers.ValidationError({"cidade": "Selecione o município do ponto turístico."})
		raw_slug = attrs.get("slug") or getattr(self.instance, "slug", "")
		name = attrs.get("name") or getattr(self.instance, "name", "")
		attrs["slug"] = _unique_city_slug(PontoTuristico, city, raw_slug, name, getattr(self.instance, "pk", None))
		return attrs


class ManagerAdminLocalGeoSerializer(serializers.ModelSerializer):
	cidade = serializers.PrimaryKeyRelatedField(queryset=Cidade.objects.all())
	cidade_name = serializers.CharField(source="cidade.name", read_only=True)
	cnpj_completo = serializers.CharField(max_length=14, required=False, allow_blank=True, allow_null=True)
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)

	class Meta:
		model = EstabelecimentoGeo
		fields = [
			"id",
			"cnpj_completo",
			"nome",
			"categoria",
			"endereco",
			"telefone",
			"cidade",
			"cidade_name",
			"latitude",
			"longitude",
			"imagens",
		]
		read_only_fields = ["id", "cidade_name", "imagens"]

	def validate_cnpj_completo(self, value):
		cleaned = (value or "").strip()
		return cleaned or None


# COORDENAÇÃO / SUPERUSUÁRIO: SOLICITAÇÕES DE CREDENCIAIS ==============================================================
class ManagerAdminSolicitacaoSerializer(serializers.ModelSerializer):
	tipo_vinculo_display = serializers.CharField(source="get_tipo_vinculo_display", read_only=True)
	status_display = serializers.CharField(source="get_status_display", read_only=True)
	tem_documento = serializers.SerializerMethodField()
	documento_nome = serializers.SerializerMethodField()
	usuario_criado_username = serializers.CharField(source="usuario_criado.username", read_only=True, allow_null=True)
	analisado_por_username = serializers.CharField(source="analisado_por.username", read_only=True, allow_null=True)

	class Meta:
		model = SolicitacaoGestor
		fields = [
			"id",
			"protocolo",
			"nome",
			"email",
			"telefone",
			"cargo",
			"orgao",
			"tipo_vinculo",
			"tipo_vinculo_display",
			"cidade_nome",
			"igr_nome",
			"modulos",
			"username_sugerido",
			"email_cadastro",
			"justificativa",
			"tem_documento",
			"documento_nome",
			"status",
			"status_display",
			"observacao_analise",
			"usuario_criado",
			"usuario_criado_username",
			"analisado_por",
			"analisado_por_username",
			"analisado_em",
			"email_enviado",
			"erro_envio_email",
			"created_at",
		]
		read_only_fields = [
			"id",
			"protocolo",
			"tipo_vinculo_display",
			"status",
			"status_display",
			"tem_documento",
			"documento_nome",
			"usuario_criado",
			"usuario_criado_username",
			"analisado_por",
			"analisado_por_username",
			"analisado_em",
			"email_enviado",
			"erro_envio_email",
			"created_at",
		]

	def get_tem_documento(self, obj):
		return bool(obj.documento_comprobatorio and obj.documento_comprobatorio.name)

	def get_documento_nome(self, obj):
		if not obj.documento_comprobatorio or not obj.documento_comprobatorio.name:
			return None
		return os.path.basename(obj.documento_comprobatorio.name)


class ManagerAdminSolicitacaoAprovarSerializer(serializers.Serializer):
	username = serializers.CharField(max_length=150)
	password = serializers.CharField(write_only=True, min_length=8)
	email = serializers.EmailField()
	first_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
	last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
	cidade = serializers.PrimaryKeyRelatedField(queryset=Cidade.objects.all(), required=False, allow_null=True)
	igr = serializers.PrimaryKeyRelatedField(queryset=IGR.objects.all(), required=False, allow_null=True)
	is_staff = serializers.BooleanField(required=False, default=False)
	observacao_analise = serializers.CharField(required=False, allow_blank=True, default="")

	def validate_username(self, value):
		cleaned = (value or "").strip()
		if not cleaned:
			raise serializers.ValidationError("Informe o nome de usuário (login).")
		if UserModel.objects.filter(username__iexact=cleaned).exists():
			raise serializers.ValidationError("Já existe um usuário cadastrado com este login.")
		return cleaned

	def validate_password(self, value):
		try:
			validate_password(value)
		except DjangoValidationError as exc:
			raise serializers.ValidationError(list(exc.messages)) from exc
		return value

	def validate(self, attrs):
		if attrs.get("cidade") is None and attrs.get("igr") is None:
			raise serializers.ValidationError("Vincule o novo gestor a pelo menos um Município e/ou uma IGR.")
		return attrs
