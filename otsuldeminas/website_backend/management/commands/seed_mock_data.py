from datetime import timedelta

from django.contrib.contenttypes.models import ContentType
from django.core.management import BaseCommand
from django.db import transaction
from django.utils import timezone

from cadastros.models import CNAE, Municipio
from caged.models import SaldoMensalCaged
from rais.models import EstoqueAnual, EstoqueMensal, SaldoMensal
from receita_federal.models import Estabelecimento
from website_backend.models import (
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
)

# Imagens reais existentes em _media/website/images/ para alternar registros com e sem imagem
SAMPLE_IMAGES = [
	"website/images/images.jpeg",
	"website/images/images_2.jpg",
	"website/images/images_S8AVZuf.jpeg",
	"website/images/images_VnTMH6s.jpeg",
]

MOCK_IGRS = [
	{
		"name": "Circuito Caminhos Gerais",
		"slug": "mock-circuito-caminhos-gerais",
		"description": (
			"<h2>Governança Turística Integrada</h2>"
			"<p>Instância dedicada à articulação entre municípios de tradição termal, cafeicultura e turismo cultural.</p>"
			"<ul><li><strong>Foco:</strong> Turismo termal, gastronomia e eventos regionais</li>"
			"<li><em>Atuação:</em> Qualificação de roteiros e inteligência de dados</li></ul>"
		),
		"with_image": True,
	},
	{
		"name": "Circuito das Águas",
		"slug": "mock-circuito-das-aguas",
		"description": (
			"<h2>Estâncias Hidrominerais e Patrimônio</h2>"
			"<p>Reúne estâncias hidrominerais reconhecidas nacionalmente pela qualidade das águas e parques históricos.</p>"
		),
		"with_image": True,
	},
	{
		"name": "Circuito Serras Verdes",
		"slug": "mock-circuito-serras-verdes",
		"description": (
			"<h2>Ecoturismo e Serra da Mantiqueira</h2>"
			"<p>Destinos serranos voltados ao <strong>turismo de natureza</strong>, trilhas e hospitalidade de montanha.</p>"
		),
		"with_image": False,
	},
	{
		"name": "Circuito Nascentes e Lagos",
		"slug": "mock-circuito-nascentes-lagos",
		"description": ("<p>Roteiros integrados de turismo náutico, mirantes naturais e culinária regional.</p>"),
		"with_image": False,
	},
]

MOCK_CITIES = [
	{
		"name": "Poços de Caldas",
		"slug": "pocos-de-caldas",
		"ibge_code": "3151800",
		"igr_slug": "mock-circuito-caminhos-gerais",
		"lat": -21.7878,
		"lon": -46.5613,
		"with_image": True,
		"description": (
			"<h2>Estância Termal e Polo Regional</h2>"
			"<p><strong>Poços de Caldas</strong> destaca-se pelo turismo termal, teleférico, arquitetura histórica "
			"e intensa agenda cultural ao longo do ano.</p>"
			"<ul><li>Infraestrutura hoteleira consolidada</li><li><em>Destaque:</em> Complexo Cristo Redentor e Thermas</li></ul>"
		),
		"info": {
			"populacao": 163742,
			"populacao_estimada": 173100,
			"pib": 10732908,
			"pib_per_capta": 65548,
			"vab_servicos": 5840120,
			"idh": 0.779,
			"idhm": 0.779,
			"hospedagens": 78,
			"leitos": 4850,
			"restaurantes": 594,
			"unidades_cultura_lazer": 142,
			"empresas_atuantes": 6890,
			"pessoal_ocupado": 57428,
			"pessoal_assalariado": 47661,
			"salario_medio_mensal": 2.4,
			"area_territorial": 547.3,
			"densidade_demografica": 299.37,
			"taxa_escolarizacao": 97.4,
		},
	},
	{
		"name": "Caxambu",
		"slug": "caxambu",
		"ibge_code": "3115500",
		"igr_slug": "mock-circuito-das-aguas",
		"lat": -21.9775,
		"lon": -44.9331,
		"with_image": True,
		"description": (
			"<h2>Parque das Águas e Saúde</h2>"
			"<p>Reconhecida internacionalmente pelas <strong>12 fontes de águas minerais</strong> e pelo patrimônio arquitetônico.</p>"
		),
		"info": {
			"populacao": 21056,
			"populacao_estimada": 21490,
			"pib": 648200,
			"pib_per_capta": 30784,
			"vab_servicos": 392400,
			"idh": 0.761,
			"idhm": 0.761,
			"hospedagens": 31,
			"leitos": 1820,
			"restaurantes": 84,
			"unidades_cultura_lazer": 26,
			"empresas_atuantes": 790,
			"pessoal_ocupado": 5120,
			"pessoal_assalariado": 4110,
			"salario_medio_mensal": 1.9,
			"area_territorial": 100.48,
			"densidade_demografica": 209.55,
			"taxa_escolarizacao": 96.8,
		},
	},
	{
		"name": "São Lourenço",
		"slug": "sao-lourenco",
		"ibge_code": "3163706",
		"igr_slug": "mock-circuito-das-aguas",
		"lat": -22.1161,
		"lon": -45.0542,
		"with_image": False,
		"description": (
			"<h2>Estância Hidromineral e Passeios de Trem</h2>"
			"<p>Polo de turismo de bem-estar, gastronomia mineira e passeios turísticos ferroviários.</p>"
		),
		"info": {
			"populacao": 44798,
			"populacao_estimada": 46120,
			"pib": 1598400,
			"pib_per_capta": 35680,
			"vab_servicos": 1012000,
			"idh": 0.758,
			"idhm": 0.758,
			"hospedagens": 54,
			"leitos": 3400,
			"restaurantes": 198,
			"unidades_cultura_lazer": 48,
			"empresas_atuantes": 1950,
			"pessoal_ocupado": 12450,
			"pessoal_assalariado": 9820,
			"salario_medio_mensal": 2.0,
			"area_territorial": 58.02,
			"densidade_demografica": 772.11,
			"taxa_escolarizacao": 97.1,
		},
	},
	{
		"name": "Camanducaia",
		"slug": "camanducaia",
		"ibge_code": "3110500",
		"igr_slug": "mock-circuito-serras-verdes",
		"lat": -22.7552,
		"lon": -46.1444,
		"with_image": True,
		"description": (
			"<h2>Natureza na Mantiqueira e Monte Verde</h2>"
			"<p>Abriga o distrito de <strong>Monte Verde</strong>, referência em turismo de inverno, chalés e trilhas em altitude.</p>"
		),
		"info": {
			"populacao": 26097,
			"populacao_estimada": 27450,
			"pib": 1125800,
			"pib_per_capta": 43139,
			"vab_servicos": 640500,
			"idh": 0.689,
			"idhm": 0.689,
			"hospedagens": 146,
			"leitos": 5200,
			"restaurantes": 175,
			"unidades_cultura_lazer": 39,
			"empresas_atuantes": 1420,
			"pessoal_ocupado": 8910,
			"pessoal_assalariado": 7120,
			"salario_medio_mensal": 2.1,
			"area_territorial": 528.6,
			"densidade_demografica": 49.37,
			"taxa_escolarizacao": 94.9,
		},
	},
	{
		"name": "Andradas",
		"slug": "andradas",
		"ibge_code": "3102600",
		"igr_slug": "mock-circuito-caminhos-gerais",
		"lat": -22.0679,
		"lon": -46.5692,
		"with_image": False,
		"description": (
			"<h2>Capital do Vinho e Voo Livre</h2>"
			"<p>Destaque em <em>enoturismo</em>, vinícolas familiares e rampas de voo livre no Pico do Gavião.</p>"
		),
		"info": {
			"populacao": 40548,
			"populacao_estimada": 41680,
			"pib": 1824000,
			"pib_per_capta": 44983,
			"vab_servicos": 820400,
			"idh": 0.734,
			"idhm": 0.734,
			"hospedagens": 19,
			"leitos": 680,
			"restaurantes": 112,
			"unidades_cultura_lazer": 28,
			"empresas_atuantes": 1540,
			"pessoal_ocupado": 11200,
			"pessoal_assalariado": 9100,
			"salario_medio_mensal": 2.2,
			"area_territorial": 469.39,
			"densidade_demografica": 86.38,
			"taxa_escolarizacao": 96.2,
		},
	},
	{
		"name": "Pouso Alegre",
		"slug": "pouso-alegre",
		"ibge_code": "3152501",
		"igr_slug": "mock-circuito-caminhos-gerais",
		"lat": -22.2300,
		"lon": -45.9364,
		"with_image": False,
		"description": (
			"<h2>Centro Logístico e Turismo de Negócios</h2>"
			"<p>Município de grande porte com forte rede de eventos corporativos, gastronomia e serviços.</p>"
		),
		"info": {
			"populacao": 152217,
			"populacao_estimada": 160800,
			"pib": 11850000,
			"pib_per_capta": 77849,
			"vab_servicos": 6120000,
			"idh": 0.774,
			"idhm": 0.774,
			"hospedagens": 42,
			"leitos": 3100,
			"restaurantes": 520,
			"unidades_cultura_lazer": 95,
			"empresas_atuantes": 7120,
			"pessoal_ocupado": 64300,
			"pessoal_assalariado": 54900,
			"salario_medio_mensal": 2.6,
			"area_territorial": 542.8,
			"densidade_demografica": 280.43,
			"taxa_escolarizacao": 97.6,
		},
	},
	{
		"name": "Capitólio",
		"slug": "capitolio",
		"ibge_code": "3112800",
		"igr_slug": "mock-circuito-nascentes-lagos",
		"lat": -20.6147,
		"lon": -46.0497,
		"with_image": True,
		"description": (
			"<h2>Cânions e Turismo Náutico</h2>"
			"<p>Principal destino de turismo náutico e contemplação às margens do Lago de Furnas.</p>"
		),
		"info": {
			"populacao": 10380,
			"populacao_estimada": 10820,
			"pib": 420500,
			"pib_per_capta": 40510,
			"vab_servicos": 248000,
			"idh": 0.716,
			"idhm": 0.716,
			"hospedagens": 68,
			"leitos": 2700,
			"restaurantes": 96,
			"unidades_cultura_lazer": 44,
			"empresas_atuantes": 620,
			"pessoal_ocupado": 3480,
			"pessoal_assalariado": 2710,
			"salario_medio_mensal": 1.9,
			"area_territorial": 521.8,
			"densidade_demografica": 19.89,
			"taxa_escolarizacao": 95.8,
		},
	},
	{
		"name": "Gonçalves",
		"slug": "goncalves",
		"ibge_code": "3127400",
		"igr_slug": "mock-circuito-serras-verdes",
		"lat": -22.6589,
		"lon": -45.8542,
		"with_image": False,
		"description": (
			"<h2>Gastronomia Artesanal e Montanhas</h2>"
			"<p>Pequeno município serrano com <strong>agricultura orgânica</strong>, cachoeiras e pousadas de charme.</p>"
		),
		"info": {
			"populacao": 4762,
			"populacao_estimada": 4910,
			"pib": 148200,
			"pib_per_capta": 31121,
			"vab_servicos": 82400,
			"idh": 0.701,
			"idhm": 0.701,
			"hospedagens": 49,
			"leitos": 1150,
			"restaurantes": 42,
			"unidades_cultura_lazer": 15,
			"empresas_atuantes": 265,
			"pessoal_ocupado": 1180,
			"pessoal_assalariado": 870,
			"salario_medio_mensal": 1.8,
			"area_territorial": 187.3,
			"densidade_demografica": 25.42,
			"taxa_escolarizacao": 95.3,
		},
	},
]

MOCK_PONTOS = [
	{
		"cidade_slug": "pocos-de-caldas",
		"name": "Teleférico e Cristo Redentor",
		"slug": "mock-cristo-redentor-pocos",
		"category": "Mirante e Lazer",
		"is_featured": True,
		"popularity": 96,
		"lat": -21.7667,
		"lon": -46.5649,
		"with_image": True,
		"description": "<p><strong>Mirante panorâmico</strong> no topo da Serra de São Domingos com acesso por teleférico e trilha.</p>",
		"endereco": "Serra de São Domingos, s/n — Poços de Caldas/MG",
	},
	{
		"cidade_slug": "pocos-de-caldas",
		"name": "Thermas Antônio Carlos",
		"slug": "mock-thermas-antonio-carlos",
		"category": "Patrimônio e Bem-Estar",
		"is_featured": True,
		"popularity": 88,
		"lat": -21.7872,
		"lon": -46.5672,
		"with_image": True,
		"description": "<p>Edifício histórico inaugurado em 1931 dedicado aos <em>banhos sulfurosos</em> e terapias termais.</p>",
		"endereco": "Rua Junqueiras, Centro — Poços de Caldas/MG",
	},
	{
		"cidade_slug": "pocos-de-caldas",
		"name": "Recanto Japonês",
		"slug": "mock-recanto-japones",
		"category": "Parques e Jardins",
		"is_featured": False,
		"popularity": 81,
		"lat": -21.7736,
		"lon": -46.5546,
		"with_image": True,
		"description": "<p>Jardim oriental tradicional com lago de carpas, casa de chá e mirante em meio à mata.</p>",
		"endereco": "Rua Augusto José dos Santos — Poços de Caldas/MG",
	},
	{
		"cidade_slug": "caxambu",
		"name": "Parque das Águas de Caxambu",
		"slug": "mock-parque-das-aguas-caxambu",
		"category": "Parques e Águas Minerais",
		"is_featured": True,
		"popularity": 94,
		"lat": -21.9765,
		"lon": -44.9338,
		"with_image": True,
		"description": "<p>Maior complexo hidromineral do gênero, com <strong>12 fontes de água mineral</strong> e balneário histórico.</p>",
		"endereco": "Praça Duque de Caxias, Centro — Caxambu/MG",
	},
	{
		"cidade_slug": "sao-lourenco",
		"name": "Trem das Águas",
		"slug": "mock-trem-das-aguas",
		"category": "Turismo Cultural e Ferroviário",
		"is_featured": True,
		"popularity": 91,
		"lat": -22.1149,
		"lon": -45.0528,
		"with_image": False,
		"description": "<p>Passeio ferroviário turístico em locomotiva a vapor ligando São Lourenço a Soledade de Minas.</p>",
		"endereco": "Praça Ismael de Souza — São Lourenço/MG",
	},
	{
		"cidade_slug": "camanducaia",
		"name": "Trilha da Pedra Redonda",
		"slug": "mock-pedra-redonda-monte-verde",
		"category": "Ecoturismo e Trilhas",
		"is_featured": True,
		"popularity": 93,
		"lat": -22.8744,
		"lon": -46.0211,
		"with_image": True,
		"description": "<p>Mirante natural a quase 2.000 metros de altitude na divisa serrana da Mantiqueira.</p>",
		"endereco": "Distrito de Monte Verde — Camanducaia/MG",
	},
	{
		"cidade_slug": "andradas",
		"name": "Pico do Gavião",
		"slug": "mock-pico-do-gaviao",
		"category": "Turismo de Aventura",
		"is_featured": False,
		"popularity": 79,
		"lat": -22.0785,
		"lon": -46.6331,
		"with_image": False,
		"description": "<p>Ponto de decolagem para voo livre e contemplação do pôr do sol a 1.663 metros de altitude.</p>",
		"endereco": "Zona Rural — Andradas/MG",
	},
	{
		"cidade_slug": "capitolio",
		"name": "Mirante dos Cânions",
		"slug": "mock-mirante-canions-capitolio",
		"category": "Turismo Náutico e Natureza",
		"is_featured": True,
		"popularity": 98,
		"lat": -20.6401,
		"lon": -46.2358,
		"with_image": True,
		"description": "<p>Paredões rochosos de até 20 metros às margens das águas verde-esmeralda do Lago de Furnas.</p>",
		"endereco": "Rodovia MG-050, km 312 — Capitólio/MG",
	},
	{
		"cidade_slug": "goncalves",
		"name": "Cachoeira das Sete Quedas",
		"slug": "mock-cachoeira-sete-quedas",
		"category": "Cachoeiras e Natureza",
		"is_featured": False,
		"popularity": 77,
		"lat": -22.6481,
		"lon": -45.8404,
		"with_image": False,
		"description": "<p>Sequência de quedas d'água em meio à mata de araucárias com fácil acesso por trilha.</p>",
		"endereco": "Estrada São Sebastião das Três Orelhas — Gonçalves/MG",
	},
	{
		"cidade_slug": "pouso-alegre",
		"name": "Parque Natural Municipal de Pouso Alegre",
		"slug": "mock-parque-municipal-pouso-alegre",
		"category": "Parques e Jardins",
		"is_featured": False,
		"popularity": 72,
		"lat": -22.2121,
		"lon": -45.9255,
		"with_image": False,
		"description": "<p>Área de conservação urbana com trilhas ecológicas e atividades de educação ambiental.</p>",
		"endereco": "Bairro Colinas de Santa Bárbara — Pouso Alegre/MG",
	},
]

MOCK_ESTABELECIMENTOS_GEO = [
	{
		"cnpj": "11111111000101",
		"nome": "Cantina Sabores das Águas",
		"categoria": "Alimentação",
		"cidade_slug": "pocos-de-caldas",
		"endereco": "Rua Pernambuco, 312, Centro",
		"telefone": "(35) 3722-1001",
		"lat": -21.7895,
		"lon": -46.5640,
	},
	{
		"cnpj": "11111111000102",
		"nome": "Café & Bistrô da Praça",
		"categoria": "Alimentação",
		"cidade_slug": "pocos-de-caldas",
		"endereco": "Praça Pedro Sanches, 88",
		"telefone": "(35) 3722-1002",
		"lat": -21.7868,
		"lon": -46.5665,
	},
	{
		"cnpj": "11111111000103",
		"nome": "Hotel Estância Termal Palace",
		"categoria": "Hospedagem",
		"cidade_slug": "pocos-de-caldas",
		"endereco": "Rua Junqueiras, 410",
		"telefone": "(35) 3721-2001",
		"lat": -21.7879,
		"lon": -46.5681,
	},
	{
		"cnpj": "11111111000104",
		"nome": "Empório Mineiro Caxambu",
		"categoria": "Alimentação",
		"cidade_slug": "caxambu",
		"endereco": "Av. Camilo Soares, 190",
		"telefone": "(35) 3341-3001",
		"lat": -21.9788,
		"lon": -44.9319,
	},
	{
		"cnpj": "11111111000105",
		"nome": "Restaurante Estação Gourmet",
		"categoria": "Alimentação",
		"cidade_slug": "sao-lourenco",
		"endereco": "Alameda das Fontes, 45",
		"telefone": "(35) 3332-4001",
		"lat": -22.1155,
		"lon": -45.0558,
	},
	{
		"cnpj": "11111111000106",
		"nome": "Fondue & Truta da Serra",
		"categoria": "Alimentação",
		"cidade_slug": "camanducaia",
		"endereco": "Av. Monte Verde, 920",
		"telefone": "(35) 3438-5001",
		"lat": -22.8632,
		"lon": -46.0345,
	},
	{
		"cnpj": "11111111000107",
		"nome": "Vinícola & Restaurante Serra Alta",
		"categoria": "Alimentação",
		"cidade_slug": "andradas",
		"endereco": "Rodovia MG-455, km 4",
		"telefone": "(35) 3731-6001",
		"lat": -22.0630,
		"lon": -46.5785,
	},
	{
		"cnpj": "11111111000108",
		"nome": "Restaurante Mirante Furnas",
		"categoria": "Alimentação",
		"cidade_slug": "capitolio",
		"endereco": "Orla do Lago, 120",
		"telefone": "(37) 3373-7001",
		"lat": -20.6175,
		"lon": -46.0468,
	},
	{
		"cnpj": "11111111000109",
		"nome": "Cozinha Orgânica Mantiqueira",
		"categoria": "Alimentação",
		"cidade_slug": "goncalves",
		"endereco": "Rua Antônio Carlos, 52",
		"telefone": "(35) 3654-8001",
		"lat": -22.6594,
		"lon": -45.8531,
	},
	{
		"cnpj": "11111111000110",
		"nome": "Mercado Gastronômico do Sul",
		"categoria": "Alimentação",
		"cidade_slug": "pouso-alegre",
		"endereco": "Av. Vicente Simões, 640",
		"telefone": "(35) 3421-9001",
		"lat": -22.2314,
		"lon": -45.9348,
	},
]


class Command(BaseCommand):
	help = "Popula dados mockados idempotentes para todos os modelos em ambiente local."

	def add_arguments(self, parser):
		parser.add_argument(
			"--with-labor-sample",
			action="store_true",
			help="Também popula amostras leves de CNAE, Estabelecimento (RF), RAIS e CAGED para testes do dashboard.",
		)

	@transaction.atomic
	def handle(self, *args, **options):
		estado, _ = Estado.objects.get_or_create(
			abbreviation="MG",
			defaults={
				"name": "Minas Gerais",
				"slug": "minas-gerais",
				"description": "<p>Estado brasileiro com forte vocação em turismo histórico, natural, gastronômico e de águas.</p>",
			},
		)

		igr_by_slug: dict[str, IGR] = {}
		igr_ct = ContentType.objects.get_for_model(IGR)
		for idx, item in enumerate(MOCK_IGRS):
			igr, _ = IGR.objects.update_or_create(
				slug=item["slug"],
				defaults={"name": item["name"], "description": item["description"]},
			)
			igr_by_slug[item["slug"]] = igr
			if item["with_image"]:
				self._ensure_gallery(igr_ct, igr.id, idx, item["name"])

		city_by_slug: dict[str, Cidade] = {}
		city_ct = ContentType.objects.get_for_model(Cidade)
		for idx, item in enumerate(MOCK_CITIES):
			cidade, _ = Cidade.objects.update_or_create(
				state=estado,
				slug=item["slug"],
				defaults={
					"name": item["name"],
					"ibge_code": item["ibge_code"],
					"latitude": item["lat"],
					"longitude": item["lon"],
					"description": item["description"],
				},
			)
			igr_obj = igr_by_slug.get(item["igr_slug"])
			if igr_obj is not None:
				cidade.igrs.add(igr_obj)
			city_by_slug[item["slug"]] = cidade
			CidadeData.objects.update_or_create(cidade=cidade, defaults=item["info"])
			if item["with_image"]:
				self._ensure_gallery(city_ct, cidade.id, idx, item["name"])
			Contato.objects.get_or_create(
				content_type=city_ct,
				object_id=cidade.id,
				type=Contato.Tipo.WEBSITE,
				defaults={
					"label": f"Portal Turístico de {item['name']}",
					"value": f"https://turismo.{item['slug']}.mg.gov.br",
					"latitude": item["lat"],
					"longitude": item["lon"],
				},
			)

		ponto_ct = ContentType.objects.get_for_model(PontoTuristico)
		for idx, item in enumerate(MOCK_PONTOS):
			cidade = city_by_slug[item["cidade_slug"]]
			ponto, _ = PontoTuristico.objects.update_or_create(
				cidade=cidade,
				slug=item["slug"],
				defaults={
					"name": item["name"],
					"category": item["category"],
					"is_featured": item["is_featured"],
					"popularity": item["popularity"],
					"description": item["description"],
					"latitude": item["lat"],
					"longitude": item["lon"],
				},
			)
			if item["with_image"]:
				self._ensure_gallery(ponto_ct, ponto.id, idx, item["name"])
			Contato.objects.get_or_create(
				content_type=ponto_ct,
				object_id=ponto.id,
				type=Contato.Tipo.LOCATION,
				defaults={
					"label": item["endereco"],
					"value": item["endereco"],
					"latitude": item["lat"],
					"longitude": item["lon"],
				},
			)

		now = timezone.now()
		mock_eventos = [
			(
				"Festival de Inverno",
				"mock-festival-inverno-pocos",
				"pocos-de-caldas",
				10,
				14,
				True,
				95,
				True,
				-21.7878,
				-46.5613,
			),
			(
				"Encontro das Águas Minerais",
				"mock-encontro-aguas-caxambu",
				"caxambu",
				18,
				20,
				True,
				82,
				True,
				-21.9765,
				-44.9338,
			),
			(
				"Temporada de Inverno na Serra",
				"mock-temporada-serra-camanducaia",
				"camanducaia",
				5,
				12,
				True,
				91,
				True,
				-22.8630,
				-46.0340,
			),
			(
				"Festival Gastronômico da Estância",
				"mock-festival-gastronomia-sao-lourenco",
				"sao-lourenco",
				25,
				28,
				False,
				76,
				False,
				-22.1161,
				-45.0542,
			),
			(
				"Feira Regional de Vinhos",
				"mock-feira-vinhos-andradas",
				"andradas",
				-15,
				-13,
				False,
				68,
				False,
				-22.0679,
				-46.5692,
			),
			(
				"Fórum de Negócios e Turismo",
				"mock-forum-negocios-pouso-alegre",
				"pouso-alegre",
				7,
				9,
				True,
				88,
				True,
				-22.2300,
				-45.9364,
			),
			("Regata dos Cânions", "mock-regata-canions-capitolio", "capitolio", 32, 34, True, 85, True, -20.6147, -46.0497),
			(
				"Feira de Produtos Orgânicos da Serra",
				"mock-feira-organicos-goncalves",
				"goncalves",
				-1,
				2,
				False,
				64,
				False,
				-22.6589,
				-45.8542,
			),
		]
		evento_ct = ContentType.objects.get_for_model(Evento)
		for idx, (name, slug, c_slug, start_d, end_d, featured, pop, with_img, lat, lon) in enumerate(mock_eventos):
			cidade = city_by_slug[c_slug]
			evento, _ = Evento.objects.update_or_create(
				cidade=cidade,
				slug=slug,
				defaults={
					"name": name,
					"description": (
						f"<h2>{name}</h2>"
						f"<p>Programação cultural e turística em <strong>{cidade.name}</strong>, reunindo gastronomia, "
						"roteiros regionais e apresentações abertas ao público.</p>"
					),
					"start_date": now + timedelta(days=start_d),
					"end_date": now + timedelta(days=end_d),
					"is_featured": featured,
					"popularity": pop,
					"latitude": lat,
					"longitude": lon,
				},
			)
			if with_img:
				self._ensure_gallery(evento_ct, evento.id, idx, name)
			Contato.objects.get_or_create(
				content_type=evento_ct,
				object_id=evento.id,
				type=Contato.Tipo.LOCATION,
				defaults={
					"label": f"Centro de Eventos — {cidade.name}",
					"value": f"Centro de Eventos — {cidade.name}/MG",
					"latitude": lat,
					"longitude": lon,
				},
			)

		mock_noticias = [
			(
				"Poços de Caldas amplia fluxo turístico com agenda cultural integrada",
				"mock-noticia-pocos-agenda",
				"pocos-de-caldas",
				"mock-circuito-caminhos-gerais",
				True,
				"Eventos",
				True,
			),
			(
				"IGR Circuito das Águas consolida roteiro histórico e hidromineral",
				"mock-noticia-igr-aguas",
				"caxambu",
				"mock-circuito-das-aguas",
				True,
				"Governança",
				True,
			),
			(
				"Ecoturismo na Mantiqueira registra alta ocupação na temporada",
				"mock-noticia-mantiqueira-ocupacao",
				"camanducaia",
				"mock-circuito-serras-verdes",
				True,
				"Ecoturismo",
				False,
			),
			(
				"Capitólio fortalece turismo náutico com novas sinalizações",
				"mock-noticia-capitolio-nautico",
				"capitolio",
				"mock-circuito-nascentes-lagos",
				False,
				"Turismo",
				True,
			),
			(
				"Gastronomia artesanal movimenta pequenos municípios serranos",
				"mock-noticia-goncalves-gastronomia",
				"goncalves",
				"mock-circuito-serras-verdes",
				False,
				"Gastronomia",
				False,
			),
		]
		noticia_ct = ContentType.objects.get_for_model(Noticia)
		for idx, (title, slug, c_slug, i_slug, featured, cat, with_img) in enumerate(mock_noticias):
			cidade = city_by_slug[c_slug]
			igr = igr_by_slug[i_slug]
			noticia, _ = Noticia.objects.update_or_create(
				slug=slug,
				defaults={
					"title": title,
					"summary": f"Acompanhamento regional de indicadores e programação turística em {cidade.name}.",
					"content": (
						f"<h2>{title}</h2>"
						f"<p>Os dados monitorados pelo <strong>Observatório Regional do Turismo</strong> indicam "
						f"crescimento sustentável em <em>{cidade.name}</em> e nos municípios integrados à {igr.name}.</p>"
						"<ul><li>Integração entre setor público e trade turístico</li>"
						"<li>Qualificação contínua dos serviços de hospedagem e alimentação</li></ul>"
					),
					"published_at": now - timedelta(days=idx + 1),
					"is_featured": featured,
					"category": cat,
					"author": "Redação Observatório Regional",
					"tags": ["turismo", "regional", cidade.name],
					"cidade": cidade,
					"igr": igr,
				},
			)
			if with_img:
				self._ensure_gallery(noticia_ct, noticia.id, idx, title)

		for est in MOCK_ESTABELECIMENTOS_GEO:
			cidade = city_by_slug[est["cidade_slug"]]
			EstabelecimentoGeo.objects.update_or_create(
				cnpj_completo=est["cnpj"],
				defaults={
					"nome": est["nome"],
					"categoria": est["categoria"],
					"endereco": est["endereco"],
					"telefone": est["telefone"],
					"cidade": cidade,
					"latitude": est["lat"],
					"longitude": est["lon"],
				},
			)

		if options["with_labor_sample"]:
			self._seed_labor_sample(city_by_slug)

		self.stdout.write(self.style.SUCCESS("Mock data seeded successfully across website_backend models."))

	def _ensure_gallery(self, content_type: ContentType, object_id: int, start_idx: int, label: str, count: int = 3):
		for offset in range(count):
			image_path = SAMPLE_IMAGES[(start_idx + offset) % len(SAMPLE_IMAGES)]
			is_cover = offset == 0
			caption = f"{label} — Capa" if is_cover else f"{label} — Galeria {offset}"
			Imagem.objects.get_or_create(
				content_type=content_type,
				object_id=object_id,
				image=image_path,
				defaults={
					"alt_text": f"{label} ({offset + 1})",
					"caption": caption,
					"is_cover": is_cover,
					"order": offset,
				},
			)

	def _seed_labor_sample(self, city_by_slug: dict[str, Cidade]):
		cnae_defs = [
			("56112", "Restaurantes e outros estabelecimentos de serviços de alimentação e bebidas", "Alimentação"),
			("55108", "Hotéis e similares", "Hospedagem"),
			("79112", "Agências de viagens", "Agência e Operadores"),
			("93298", "Atividades de recreação e lazer", "Entretenimento"),
			("49299", "Transporte rodoviário coletivo de passageiros", "Transportes"),
			("47636", "Comércio varejista de artigos recreativos", "Comércio e Serviços"),
		]
		cnaes = {}
		for codigo, desc, otmg in cnae_defs:
			cnae, _ = CNAE.objects.get_or_create(
				codigo=codigo,
				defaults={"descricao": desc, "classificacao_otmg": otmg},
			)
			cnaes[otmg] = cnae

		rf_codes = {
			"pocos-de-caldas": 5035,
			"caxambu": 4309,
			"sao-lourenco": 5273,
			"camanducaia": 4209,
			"pouso-alegre": 5049,
		}
		today = timezone.now().date().replace(day=1)
		for slug, rf_cod in rf_codes.items():
			cidade = city_by_slug[slug]
			mun, _ = Municipio.objects.get_or_create(
				codigo_ibge=cidade.ibge_code[:6],
				defaults={"codigo_receita_federal": rf_cod, "nome": cidade.name, "uf": "MG"},
			)
			for idx, (otmg, cnae) in enumerate(cnaes.items()):
				cnpj = f"{cidade.ibge_code[:6]}{idx:02d}000199"
				Estabelecimento.objects.get_or_create(
					cnpj_completo=cnpj,
					defaults={
						"cnpj_basico": cnpj[:8],
						"cnpj_ordem": cnpj[8:12],
						"cnpj_dv": cnpj[12:14],
						"identidade_matriz_ou_filial": 1,
						"nome_fantasia": f"{otmg} Modelo {cidade.name}",
						"situacao_cadastral": "02",
						"classe_cnae": cnae,
						"cnae_fiscal_principal": f"{cnae.codigo}00",
						"codigo_municipio_rf": mun,
						"uf": "MG",
					},
				)
				ref_rais = today.replace(year=today.year - 1, month=12, day=1)
				EstoqueAnual.objects.get_or_create(
					municipio=mun,
					cnae=cnae,
					referencia=ref_rais,
					defaults={"estoque": 25 + idx * 10},
				)
				for m_offset in range(6):
					ref_m = (today - timedelta(days=30 * m_offset)).replace(day=1)
					EstoqueMensal.objects.get_or_create(
						municipio=mun,
						cnae=cnae,
						referencia=ref_m,
						defaults={"estoque": 28 + idx * 10 + m_offset},
					)
					SaldoMensal.objects.get_or_create(
						municipio=mun,
						cnae=cnae,
						referencia=ref_m,
						defaults={"saldo": 2 if m_offset % 2 == 0 else -1},
					)
					SaldoMensalCaged.objects.get_or_create(
						municipio=mun,
						cnae=cnae,
						referencia=ref_m,
						defaults={"saldo_caged": 3 - (m_offset % 3)},
					)
