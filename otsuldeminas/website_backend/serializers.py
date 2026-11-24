from rest_framework import serializers
from .manager_serializers import clean_rich_text
from .models import (
	Cidade,
	CidadeData,
	Contato,
	EstabelecimentoGeo,
	Estado,
	Evento,
	IGR,
	Imagem,
	Noticia,
	PontoTuristico,
	SolicitacaoGestor,
)


# IMAGENS ==============================================================================================================
class ImagemSerializer(serializers.ModelSerializer):
	class Meta:
		model = Imagem
		fields = [field.name for field in Imagem._meta.fields]


# CONTATOS =============================================================================================================
class ContatoSerializer(serializers.ModelSerializer):
	type_display = serializers.CharField(source="get_type_display", read_only=True)

	class Meta:
		model = Contato
		fields = [field.name for field in Contato._meta.fields] + ["type_display"]


# ESTADOS ==============================================================================================================
class EstadoSerializer(serializers.ModelSerializer):
	imagens = ImagemSerializer(many=True, required=False)
	contatos = ContatoSerializer(many=True, required=False)

	class Meta:
		model = Estado
		fields = [field.name for field in Estado._meta.fields] + ["imagens", "contatos"]


# IGRs ==============================================================================================================
class IGRSerializer(serializers.ModelSerializer):
	imagens = ImagemSerializer(many=True, required=False)
	contatos = ContatoSerializer(many=True, required=False)
	description = serializers.SerializerMethodField()

	class Meta:
		model = IGR
		fields = [field.name for field in IGR._meta.fields] + ["imagens", "contatos"]

	def get_description(self, obj):
		return clean_rich_text(obj.description)


# CIDADES ==============================================================================================================
class CidadeDataSerializer(serializers.ModelSerializer):
	class Meta:
		model = CidadeData
		fields = [field.name for field in CidadeData._meta.fields if field.name != "cidade"]


class CidadeSerializer(serializers.ModelSerializer):
	imagens = ImagemSerializer(many=True, required=False)
	contatos = ContatoSerializer(many=True, required=False)
	state_name = serializers.CharField(source="state.name", read_only=True)
	igr = serializers.SerializerMethodField()
	igr_ids = serializers.SerializerMethodField()
	igr_name = serializers.SerializerMethodField()
	igrs = serializers.SerializerMethodField()
	description = serializers.SerializerMethodField()

	class Meta:
		model = Cidade
		fields = [field.name for field in Cidade._meta.fields] + [
			"state_name",
			"igr",
			"igr_ids",
			"igr_name",
			"igrs",
			"contatos",
			"imagens",
		]
		read_only_fields = ()

	def get_igr(self, obj):
		first = obj.igrs.first()
		return first.id if first else None

	def get_igr_ids(self, obj):
		return [igr.id for igr in obj.igrs.all()]

	def get_igr_name(self, obj):
		names = [igr.name for igr in obj.igrs.all()]
		return ", ".join(names) if names else None

	def get_igrs(self, obj):
		return [{"id": igr.id, "name": igr.name, "slug": igr.slug} for igr in obj.igrs.all()]

	def get_description(self, obj):
		return clean_rich_text(obj.description)


class CidadeDetailSerializer(CidadeSerializer):
	information = CidadeDataSerializer(read_only=True)

	class Meta(CidadeSerializer.Meta):
		fields = CidadeSerializer.Meta.fields + ["information"]


# EVENTOS ==============================================================================================================
class EventoSerializer(serializers.ModelSerializer):
	imagens = ImagemSerializer(many=True, required=False)
	contatos = ContatoSerializer(many=True, required=False)
	cidade_name = serializers.CharField(source="cidade.name", read_only=True)
	cidade_slug = serializers.CharField(source="cidade.slug", read_only=True)
	cidade_state_name = serializers.CharField(source="cidade.state.name", read_only=True)
	cidade_populacao = serializers.SerializerMethodField()
	cidade_latitude = serializers.DecimalField(source="cidade.latitude", max_digits=9, decimal_places=6, read_only=True)
	cidade_longitude = serializers.DecimalField(source="cidade.longitude", max_digits=9, decimal_places=6, read_only=True)
	latitude = serializers.SerializerMethodField()
	longitude = serializers.SerializerMethodField()
	description = serializers.SerializerMethodField()

	class Meta:
		model = Evento
		fields = [field.name for field in Evento._meta.fields] + [
			"cidade_name",
			"cidade_slug",
			"cidade_state_name",
			"cidade_populacao",
			"cidade_latitude",
			"cidade_longitude",
			"imagens",
			"contatos",
		]

	def get_description(self, obj):
		return clean_rich_text(obj.description)

	def get_cidade_populacao(self, obj):
		info = getattr(obj.cidade, "information", None)
		if info is None:
			return None
		return info.populacao or info.populacao_estimada

	def get_latitude(self, obj):
		if obj.latitude is not None:
			return obj.latitude
		contato = next((c for c in obj.contatos if c.latitude is not None), None)
		return contato.latitude if contato else obj.cidade.latitude

	def get_longitude(self, obj):
		if obj.longitude is not None:
			return obj.longitude
		contato = next((c for c in obj.contatos if c.longitude is not None), None)
		return contato.longitude if contato else obj.cidade.longitude

	def validate(self, attrs):
		start_date = attrs.get("start_date", getattr(self.instance, "start_date", None))
		end_date = attrs.get("end_date", getattr(self.instance, "end_date", None))
		if end_date and start_date and end_date < start_date:
			raise serializers.ValidationError({"end_date": "end_date must be greater than or equal to start_date."})
		return attrs


# PONTOS TURÍSTICOS ====================================================================================================
class PontoTuristicoSerializer(serializers.ModelSerializer):
	imagens = ImagemSerializer(many=True, required=False)
	contatos = ContatoSerializer(many=True, required=False)
	cidade_name = serializers.CharField(source="cidade.name", read_only=True)
	cidade_slug = serializers.CharField(source="cidade.slug", read_only=True)
	cidade_state_name = serializers.CharField(source="cidade.state.name", read_only=True)
	igr_id = serializers.SerializerMethodField()
	igr_ids = serializers.SerializerMethodField()
	igr_name = serializers.SerializerMethodField()
	latitude = serializers.SerializerMethodField()
	longitude = serializers.SerializerMethodField()
	description = serializers.SerializerMethodField()

	class Meta:
		model = PontoTuristico
		fields = [field.name for field in PontoTuristico._meta.fields] + [
			"cidade_name",
			"cidade_slug",
			"cidade_state_name",
			"igr_id",
			"igr_ids",
			"igr_name",
			"imagens",
			"contatos",
		]

	def get_igr_id(self, obj):
		first = obj.cidade.igrs.first()
		return first.id if first else None

	def get_igr_ids(self, obj):
		return [igr.id for igr in obj.cidade.igrs.all()]

	def get_igr_name(self, obj):
		names = [igr.name for igr in obj.cidade.igrs.all()]
		return ", ".join(names) if names else None

	def get_description(self, obj):
		return clean_rich_text(obj.description)

	def get_latitude(self, obj):
		if obj.latitude is not None:
			return obj.latitude
		contato = next((c for c in obj.contatos if c.latitude is not None), None)
		return contato.latitude if contato else None

	def get_longitude(self, obj):
		if obj.longitude is not None:
			return obj.longitude
		contato = next((c for c in obj.contatos if c.longitude is not None), None)
		return contato.longitude if contato else None


# LOCAIS GEORREFERENCIADOS =============================================================================================
class EstabelecimentoGeoSerializer(serializers.ModelSerializer):
	cidade_name = serializers.CharField(source="cidade.name", read_only=True)
	cidade_slug = serializers.CharField(source="cidade.slug", read_only=True)
	cidade_state_name = serializers.CharField(source="cidade.state.name", read_only=True)
	igr_id = serializers.SerializerMethodField()
	igr_ids = serializers.SerializerMethodField()
	igr_name = serializers.SerializerMethodField()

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
			"cidade_slug",
			"cidade_state_name",
			"igr_id",
			"igr_ids",
			"igr_name",
			"latitude",
			"longitude",
		]

	def get_igr_id(self, obj):
		first = obj.cidade.igrs.first()
		return first.id if first else None

	def get_igr_ids(self, obj):
		return [igr.id for igr in obj.cidade.igrs.all()]

	def get_igr_name(self, obj):
		names = [igr.name for igr in obj.cidade.igrs.all()]
		return ", ".join(names) if names else None


# NOTÍCIAS =============================================================================================================
class NoticiaSerializer(serializers.ModelSerializer):
	imagens = ImagemSerializer(many=True, read_only=True)
	cidade_name = serializers.CharField(source="cidade.name", read_only=True, allow_null=True)
	cidade_slug = serializers.CharField(source="cidade.slug", read_only=True, allow_null=True)
	igr_name = serializers.CharField(source="igr.name", read_only=True, allow_null=True)
	igr_slug = serializers.CharField(source="igr.slug", read_only=True, allow_null=True)
	image = serializers.SerializerMethodField()
	content = serializers.SerializerMethodField()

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
			"cidade_slug",
			"igr",
			"igr_name",
			"igr_slug",
			"category",
			"author",
			"image",
			"imagens",
			"tags",
			"source_url",
		]

	def get_image(self, obj):
		image = obj.imagens.filter(is_cover=True).first() or obj.imagens.first()
		if image is None:
			return None
		request = self.context.get("request")
		return request.build_absolute_uri(image.image.url) if request else image.image.url

	def get_content(self, obj):
		return clean_rich_text(obj.content)


# SOLICITAÇÕES DE ACESSO ===============================================================================================
def _strip_header_newlines(value: str) -> str:
	return (value or "").replace("\r", " ").replace("\n", " ").strip()


class SolicitacaoGestorSerializer(serializers.ModelSerializer):
	tipoVinculo = serializers.ChoiceField(
		choices=SolicitacaoGestor.TipoVinculo.choices,
		source="tipo_vinculo",
		required=False,
	)
	cidadeNome = serializers.CharField(source="cidade_nome", required=False, allow_blank=True)
	igrNome = serializers.CharField(source="igr_nome", required=False, allow_blank=True)
	emailCadastro = serializers.EmailField(source="email_cadastro", required=False, allow_blank=True)
	protocolo = serializers.CharField(max_length=40, required=False, allow_blank=True)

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
			"tipoVinculo",
			"cidade_nome",
			"cidadeNome",
			"igr_nome",
			"igrNome",
			"modulos",
			"email_cadastro",
			"emailCadastro",
			"justificativa",
			"status",
			"email_enviado",
			"created_at",
		]
		read_only_fields = ["id", "status", "email_enviado", "created_at"]
		extra_kwargs = {
			"tipo_vinculo": {"required": False},
			"cidade_nome": {"required": False, "allow_blank": True},
			"igr_nome": {"required": False, "allow_blank": True},
			"email_cadastro": {"required": False, "allow_blank": True},
			"orgao": {"required": False, "allow_blank": True},
			"justificativa": {"required": False, "allow_blank": True},
		}

	def validate_nome(self, value):
		return _strip_header_newlines(value)

	def validate_cargo(self, value):
		return _strip_header_newlines(value)

	def validate_cidade_nome(self, value):
		return _strip_header_newlines(value)

	def validate_igr_nome(self, value):
		return _strip_header_newlines(value)

	def validate(self, attrs):
		if not attrs.get("tipo_vinculo"):
			attrs["tipo_vinculo"] = SolicitacaoGestor.TipoVinculo.CIDADE
		if not attrs.get("email_cadastro"):
			attrs["email_cadastro"] = attrs.get("email", "")
		return attrs
