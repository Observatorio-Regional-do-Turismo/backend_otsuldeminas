import os

import bleach
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.text import slugify
from rest_framework import serializers

from .manager_auth import get_manager_allowed_cities, get_manager_scopes
from .models import (
	Cidade,
	EstabelecimentoGeo,
	Evento,
	GestorCidade,
	GestorIGR,
	IGR,
	Imagem,
	Noticia,
	PontoTuristico,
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
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)

	class Meta:
		model = Cidade
		fields = ["id", "name", "slug", "description", "state", "state_name", "imagens"]
		read_only_fields = ["id", "state", "state_name", "imagens"]

	def to_representation(self, instance):
		data = super().to_representation(instance)
		data["description"] = clean_rich_text(data["description"])
		return data

	def validate_description(self, value):
		return clean_rich_text(value)


class ManagerIGRSerializer(serializers.ModelSerializer):
	description = serializers.CharField(required=False, allow_blank=True)
	imagens = ManagerImageSummarySerializer(many=True, read_only=True)

	class Meta:
		model = IGR
		fields = ["id", "name", "slug", "description", "imagens"]
		read_only_fields = ["id", "imagens"]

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
				igr = city.igr
			if igr is None and current_igr is not None:
				igr = current_igr

		city_is_in_scope = (
			city is None or city == current_city or (current_igr is not None and city.igr_id == current_igr.pk)
		)
		igr_is_in_scope = igr is None or igr == current_igr or (current_city is not None and current_city.igr_id == igr.pk)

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
		]
		read_only_fields = ["id", "cidade_name"]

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

		_, current_igr = get_manager_scopes(user)
		allowed_city_ids = set(get_manager_allowed_cities(user).values_list("id", flat=True))

		in_scope = False
		if target_type == "cidade":
			in_scope = obj.pk in allowed_city_ids
		elif target_type == "igr":
			in_scope = current_igr is not None and obj.pk == current_igr.pk
		elif target_type in {"evento", "ponto_turistico"}:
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
