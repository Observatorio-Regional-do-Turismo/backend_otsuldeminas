from django.db import models
from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.contrib.contenttypes.models import ContentType
from django.core.validators import MinValueValidator, MaxValueValidator
from django.conf import settings
from django_ckeditor_5.fields import CKEditor5Field
from django.utils import timezone


# INFORMAÇÕES BASICAS ==================================================================================================
class InformacaoBasica(models.Model):
	name = models.CharField(max_length=255)
	slug = models.SlugField(max_length=255)
	description = CKEditor5Field(config_name="default", blank=True)

	class Meta:
		abstract = True

	def __str__(self):
		return self.name


# IMAGENS ==============================================================================================================
class Imagem(models.Model):
	image = models.ImageField(upload_to="website/images/")
	alt_text = models.CharField(
		max_length=255,
		null=True,
		blank=True,
		help_text="Texto alternativo para acessibilidade e SEO.",
	)
	caption = models.CharField(max_length=255, null=True, blank=True)
	order = models.PositiveIntegerField(default=0)
	is_cover = models.BooleanField(default=False)

	content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
	object_id = models.PositiveBigIntegerField()
	content_object = GenericForeignKey("content_type", "object_id")

	class Meta:
		ordering = ["order", "id"]
		indexes = [models.Index(fields=["content_type", "object_id"])]

	def __str__(self):
		return self.image.name


# CONTATOS =============================================================================================================
class Contato(models.Model):
	class Tipo(models.TextChoices):
		WEBSITE = "website", "Site"
		EMAIL = "email", "E-mail"
		PHONE = "phone", "Telefone"
		WHATSAPP = "whatsapp", "WhatsApp"
		INSTAGRAM = "instagram", "Instagram"
		FACEBOOK = "facebook", "Facebook"
		YOUTUBE = "youtube", "YouTube"
		TIKTOK = "tiktok", "TikTok"
		LOCATION = "location", "Localização"

	object_id = models.PositiveBigIntegerField()
	content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
	content_object = GenericForeignKey("content_type", "object_id")

	type = models.CharField(max_length=30, choices=Tipo.choices)
	label = models.CharField(max_length=255)
	value = models.TextField(max_length=500)
	order = models.PositiveIntegerField(default=0)

	latitude = models.DecimalField(
		max_digits=9, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(-90), MaxValueValidator(90)]
	)
	longitude = models.DecimalField(
		max_digits=9, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(-90), MaxValueValidator(90)]
	)

	class Meta:
		ordering = ["order", "id"]
		indexes = [models.Index(fields=["content_type", "object_id"])]

	def __str__(self):
		return f"{self.get_type_display()}: {self.value}"


# ESTADOS ==============================================================================================================
class Estado(InformacaoBasica):
	id = models.BigAutoField(primary_key=True)
	abbreviation = models.CharField(max_length=2, unique=True)

	image_relations = GenericRelation(Imagem, related_query_name="estado")
	contact_relations = GenericRelation(Contato, related_query_name="estado")

	class Meta:
		verbose_name = "Estado"
		verbose_name_plural = "Estados"
		ordering = ["name"]

	def __str__(self):
		return self.name

	@property
	def imagens(self):
		return self.image_relations.all()

	@property
	def contatos(self):
		return self.contact_relations.all()


# IGRs =================================================================================================================
class IGR(InformacaoBasica):
	id = models.BigAutoField(primary_key=True)

	image_relations = GenericRelation(Imagem, related_query_name="igr")
	contact_relations = GenericRelation(Contato, related_query_name="igr")

	class Meta:
		verbose_name = "IGR"
		verbose_name_plural = "IGRs"
		ordering = ["name"]

	def __str__(self):
		return self.name

	@property
	def imagens(self):
		return self.image_relations.all()

	@property
	def contatos(self):
		return self.contact_relations.all()


# CIDADES ==============================================================================================================
class Cidade(InformacaoBasica):
	id = models.BigAutoField(primary_key=True)

	ibge_code = models.CharField(max_length=7, unique=True, null=True, blank=True)
	latitude = models.DecimalField(
		max_digits=9, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(-90), MaxValueValidator(90)]
	)
	longitude = models.DecimalField(
		max_digits=9, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(-90), MaxValueValidator(90)]
	)

	state = models.ForeignKey(Estado, on_delete=models.CASCADE, related_name="cidades")
	igrs = models.ManyToManyField(IGR, blank=True, related_name="cidades")
	image_relations = GenericRelation(Imagem, related_query_name="cidade")
	contact_relations = GenericRelation(Contato, related_query_name="cidade")

	class Meta:
		verbose_name = "Cidade"
		verbose_name_plural = "Cidades"
		ordering = ["name"]
		constraints = [
			models.UniqueConstraint(
				fields=["state", "slug"],
				name="unique_cidade_slug_por_estado",
			),
		]

	def __str__(self):
		return self.name

	@property
	def imagens(self):
		return self.image_relations.all()

	@property
	def contatos(self):
		return self.contact_relations.all()


class CidadeData(models.Model):
	id = models.BigAutoField(primary_key=True)

	populacao = models.PositiveIntegerField(null=True, blank=True)
	populacao_estimada = models.PositiveIntegerField(null=True, blank=True)
	pib = models.PositiveBigIntegerField(null=True, blank=True)
	pib_per_capta = models.PositiveBigIntegerField(null=True, blank=True)
	vab_servicos = models.PositiveBigIntegerField(null=True, blank=True)
	idh = models.FloatField(null=True, blank=True)
	idhm = models.FloatField(null=True, blank=True)
	hospedagens = models.PositiveIntegerField(null=True, blank=True)
	leitos = models.PositiveIntegerField(null=True, blank=True)
	restaurantes = models.PositiveIntegerField(null=True, blank=True)
	unidades_cultura_lazer = models.PositiveIntegerField(null=True, blank=True)
	empresas_atuantes = models.PositiveIntegerField(null=True, blank=True)
	pessoal_ocupado = models.PositiveIntegerField(null=True, blank=True)
	pessoal_assalariado = models.PositiveIntegerField(null=True, blank=True)
	salario_medio_mensal = models.FloatField(null=True, blank=True)
	munic = models.PositiveIntegerField(null=True, blank=True)
	indicador_cultural_munic = models.PositiveIntegerField(null=True, blank=True)
	munic_cultura = models.PositiveIntegerField(null=True, blank=True)
	pnad = models.PositiveIntegerField(null=True, blank=True)
	estatistica_pnad = models.PositiveIntegerField(null=True, blank=True)
	pnad_rendimento = models.PositiveIntegerField(null=True, blank=True)
	pnad_ocupacao = models.PositiveIntegerField(null=True, blank=True)
	area_territorial = models.FloatField(null=True, blank=True)
	area = models.FloatField(null=True, blank=True)
	densidade_demografica = models.FloatField(null=True, blank=True)
	densidade = models.FloatField(null=True, blank=True)
	escolarizacao = models.FloatField(null=True, blank=True)
	taxa_escolarizacao = models.FloatField(null=True, blank=True)
	updated_at = models.DateTimeField(auto_now=True)

	cidade = models.OneToOneField(Cidade, on_delete=models.CASCADE, related_name="information")


# EVENTOS ==============================================================================================================
class Evento(InformacaoBasica):
	id = models.BigAutoField(primary_key=True)
	start_date = models.DateTimeField()
	end_date = models.DateTimeField(null=True, blank=True)
	is_featured = models.BooleanField(default=False)
	popularity = models.PositiveIntegerField(default=0)
	latitude = models.DecimalField(
		max_digits=9,
		decimal_places=6,
		null=True,
		blank=True,
		validators=[MinValueValidator(-90), MaxValueValidator(90)],
	)
	longitude = models.DecimalField(
		max_digits=9,
		decimal_places=6,
		null=True,
		blank=True,
		validators=[MinValueValidator(-180), MaxValueValidator(180)],
	)

	cidade = models.ForeignKey(
		Cidade,
		on_delete=models.CASCADE,
		related_name="eventos",
	)
	image_relations = GenericRelation(Imagem, related_query_name="evento")
	contact_relations = GenericRelation(Contato, related_query_name="evento")

	class Meta:
		verbose_name = "Evento"
		verbose_name_plural = "Eventos"
		ordering = ["start_date"]
		constraints = [
			models.UniqueConstraint(fields=["cidade", "slug"], name="unique_evento_slug_por_cidade"),
			models.CheckConstraint(
				condition=(models.Q(end_date__isnull=True) | models.Q(end_date__gte=models.F("start_date"))),
				name="evento_end_date_maior_ou_igual_start_date",
			),
		]

	def __str__(self):
		return self.name

	@property
	def imagens(self):
		return self.image_relations.all()

	@property
	def contatos(self):
		return self.contact_relations.all()


# PONTOS TURÍSTICOS ====================================================================================================
class PontoTuristico(InformacaoBasica):
	id = models.BigAutoField(primary_key=True)
	category = models.CharField(max_length=100, blank=True)
	is_featured = models.BooleanField(default=False)
	popularity = models.PositiveIntegerField(default=0)
	latitude = models.DecimalField(
		max_digits=9,
		decimal_places=6,
		null=True,
		blank=True,
		validators=[MinValueValidator(-90), MaxValueValidator(90)],
	)
	longitude = models.DecimalField(
		max_digits=9,
		decimal_places=6,
		null=True,
		blank=True,
		validators=[MinValueValidator(-180), MaxValueValidator(180)],
	)

	cidade = models.ForeignKey(Cidade, on_delete=models.CASCADE, related_name="pontos_turisticos")
	image_relations = GenericRelation(Imagem, related_query_name="ponto_turistico")
	contact_relations = GenericRelation(Contato, related_query_name="ponto_turistico")

	class Meta:
		verbose_name = "Ponto Turístico"
		verbose_name_plural = "Pontos Turísticos"
		ordering = ["name"]
		constraints = [
			models.UniqueConstraint(
				fields=["cidade", "slug"],
				name="unique_ponto_slug_por_cidade",
			),
		]

	def __str__(self):
		return self.name

	@property
	def imagens(self):
		return self.image_relations.all()

	@property
	def contatos(self):
		return self.contact_relations.all()


# LOCAIS GEORREFERENCIADOS (RESTAURANTES, HOSPEDAGENS E SERVIÇOS NO MAPA) ===============================================
class EstabelecimentoGeo(models.Model):
	id = models.BigAutoField(primary_key=True)
	cnpj_completo = models.CharField(max_length=14, unique=True, null=True, blank=True)
	nome = models.CharField(max_length=255)
	categoria = models.CharField(max_length=100, default="Alimentação")
	endereco = models.CharField(max_length=255, blank=True)
	telefone = models.CharField(max_length=40, blank=True)
	cidade = models.ForeignKey(Cidade, on_delete=models.CASCADE, related_name="locais_mapa")
	latitude = models.DecimalField(
		max_digits=9,
		decimal_places=6,
		validators=[MinValueValidator(-90), MaxValueValidator(90)],
	)
	longitude = models.DecimalField(
		max_digits=9,
		decimal_places=6,
		validators=[MinValueValidator(-180), MaxValueValidator(180)],
	)
	image_relations = GenericRelation(Imagem, related_query_name="estabelecimento_geo")

	class Meta:
		verbose_name = "Local Georreferenciado"
		verbose_name_plural = "Locais Georreferenciados"
		ordering = ["nome"]
		indexes = [models.Index(fields=["cidade", "categoria"])]

	def __str__(self):
		return f"{self.nome} ({self.categoria} - {self.cidade})"

	@property
	def imagens(self):
		return self.image_relations.all()


# GESTOR CIDADE ========================================================================================================
class GestorCidade(models.Model):
	user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="gestor_cidade")

	cidade = models.ForeignKey(Cidade, on_delete=models.CASCADE, related_name="gestores")

	class Meta:
		verbose_name = "Gestor de Cidade"
		verbose_name_plural = "Gestores de Cidade"

	def __str__(self):
		return f"{self.user} → {self.cidade}"


# GESTOR IGR ===========================================================================================================
class GestorIGR(models.Model):
	user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="gestor_igr")

	igr = models.ForeignKey(IGR, on_delete=models.CASCADE, related_name="gestores")

	class Meta:
		verbose_name = "Gestor de IGR"
		verbose_name_plural = "Gestores de IGR"

	def __str__(self):
		return f"{self.user} → {self.igr}"


# NOTÍCIAS =============================================================================================================
class Noticia(models.Model):
	id = models.BigAutoField(primary_key=True)
	title = models.CharField(max_length=255)
	slug = models.SlugField(max_length=255, unique=True)
	summary = models.TextField(blank=True)
	content = CKEditor5Field(config_name="default", blank=True)
	published_at = models.DateTimeField(default=timezone.now)
	is_featured = models.BooleanField(default=False)
	category = models.CharField(max_length=100, blank=True)
	author = models.CharField(max_length=255, blank=True)
	source_url = models.URLField(max_length=500, blank=True)
	tags = models.JSONField(default=list, blank=True)

	cidade = models.ForeignKey(Cidade, on_delete=models.SET_NULL, null=True, blank=True, related_name="noticias")
	igr = models.ForeignKey(IGR, on_delete=models.SET_NULL, null=True, blank=True, related_name="noticias")
	image_relations = GenericRelation(Imagem, related_query_name="noticia")

	class Meta:
		verbose_name = "Notícia"
		verbose_name_plural = "Notícias"
		ordering = ["-published_at", "-id"]

	def __str__(self):
		return self.title

	@property
	def imagens(self):
		return self.image_relations.all()


# SOLICITAÇÕES DE ACESSO / FALE CONOSCO =================================================================================
class SolicitacaoGestor(models.Model):
	class TipoVinculo(models.TextChoices):
		CIDADE = "cidade", "Município"
		IGR = "igr", "IGR"
		AMBAS = "ambas", "Município e IGR"

	class Status(models.TextChoices):
		PENDENTE = "pendente", "Pendente"
		APROVADA = "aprovada", "Aprovada"
		RECUSADA = "recusada", "Recusada"

	id = models.BigAutoField(primary_key=True)
	protocolo = models.CharField(max_length=40, unique=True)
	nome = models.CharField(max_length=255)
	email = models.EmailField()
	telefone = models.CharField(max_length=60)
	cargo = models.CharField(max_length=150)
	orgao = models.CharField(max_length=255, blank=True)
	tipo_vinculo = models.CharField(max_length=20, choices=TipoVinculo.choices, default=TipoVinculo.CIDADE)
	cidade_nome = models.CharField(max_length=255, blank=True)
	igr_nome = models.CharField(max_length=255, blank=True)
	modulos = models.JSONField(default=list, blank=True)
	username_sugerido = models.CharField(max_length=150, blank=True)
	email_cadastro = models.EmailField(blank=True)
	justificativa = models.TextField(blank=True)
	documento_comprobatorio = models.FileField(
		upload_to="website/solicitacoes_documentos/",
		null=True,
		blank=True,
	)
	status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDENTE)
	observacao_analise = models.TextField(blank=True)
	usuario_criado = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="solicitacoes_aprovadas",
	)
	analisado_por = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="solicitacoes_analisadas",
	)
	analisado_em = models.DateTimeField(null=True, blank=True)
	email_enviado = models.BooleanField(default=False)
	erro_envio_email = models.TextField(blank=True)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		verbose_name = "Solicitação de Gestor"
		verbose_name_plural = "Solicitações de Gestores"
		ordering = ["-created_at", "-id"]
		indexes = [models.Index(fields=["status", "-created_at"])]

	def __str__(self):
		return f"{self.protocolo} — {self.nome} ({self.email})"
