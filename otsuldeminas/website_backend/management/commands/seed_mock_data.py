from datetime import timedelta
from decimal import Decimal
import json
import os
import time
import urllib.parse
import urllib.request

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.files.base import ContentFile
from django.core.management import BaseCommand
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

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
	GestorCidade,
	GestorIGR,
	IGR,
	Imagem,
	Noticia,
	PontoTuristico,
	SolicitacaoGestor,
)

SAMPLE_IMAGES = [
	"website/images/images.jpeg",
	"website/images/images_2.jpg",
	"website/images/images_S8AVZuf.jpeg",
	"website/images/images_VnTMH6s.jpeg",
]

WIKIMEDIA_HEADERS = {
	"User-Agent": "OTSulDeMinasObservatorio/1.0 (https://ifsuldeminas.edu.br; contato@ifsuldeminas.edu.br)"
}
REJECT_IMAGE_WORDS = (
	"brasao",
	"brasão",
	"bandeira",
	"flag",
	"coat",
	"locator",
	"map",
	"mapa",
	"logo",
	"icon",
	"svg",
	"escudo",
	"seal",
)
FALLBACK_IMAGE_QUERIES = [
	"Serra da Mantiqueira Minas Gerais",
	"Sul de Minas paisagem montanhas",
	"Minas Gerais turismo natureza",
	"Fazenda café Minas Gerais",
]

OTHER_STATES = [
	("São Paulo", "sao-paulo", "SP", "Principal mercado emissor de turistas para o Sul de Minas Gerais."),
	("Rio de Janeiro", "rio-de-janeiro", "RJ", "Estado vizinho com forte fluxo de turismo serrano e cultural."),
	("Espírito Santo", "espirito-santo", "ES", "Estado da Região Sudeste com integração turística interestadual."),
	("Bahia", "bahia", "BA", "Destino turístico nacional com intercâmbio de boas práticas de observatórios."),
	("Goiás", "goias", "GO", "Referência em turismo termal e ecoturismo no Centro-Oeste brasileiro."),
	("Paraná", "parana", "PR", "Estado com forte atuação em governança regional de circuitos turísticos."),
	("Santa Catarina", "santa-catarina", "SC", "Referência em turismo de inverno, serras e hospitalidade."),
	(
		"Rio Grande do Sul",
		"rio-grande-do-sul",
		"RS",
		"Modelo nacional em enoturismo, eventos sazonais e roteiros integrados.",
	),
	("Distrito Federal", "distrito-federal", "DF", "Centro articulador de políticas públicas nacionais do turismo."),
]

MOCK_IGRS = [
	(
		"Caminhos Gerais",
		"caminhos-gerais",
		"Instância de governança turística que integra Poços de Caldas, Andradas e municípios do planalto vulcânico.",
	),
	(
		"Circuito das Águas",
		"circuito-das-aguas",
		"Reúne estâncias hidrominerais históricas como Caxambu e São Lourenço, reconhecidas pelas águas minerais e parques.",
	),
	(
		"Circuito Serras Verdes do Sul de Minas",
		"circuito-serras-verdes",
		"Destinos serranos da Mantiqueira como Camanducaia (Monte Verde), Gonçalves e Extrema.",
	),
	(
		"Circuito Nascentes das Gerais e Canastra",
		"circuito-nascentes-gerais",
		"Região do Lago de Furnas e Capitólio, com forte vocação para turismo náutico e ecoturismo.",
	),
	(
		"Circuito Caminhos do Sul de Minas",
		"circuito-caminhos-sul-de-minas",
		"Roteiro de turismo religioso, cultural e gastronômico no coração do Sul de Minas.",
	),
	(
		"Circuito Malhas do Sul de Minas",
		"circuito-malhas-sul-de-minas",
		"Polos de turismo de compras, malharia artesanal e hospitalidade serrana.",
	),
	(
		"Circuito Montanhas Cafeeiras de Minas",
		"circuito-montanhas-cafeeiras",
		"Roteiros de cafés especiais, fazendas históricas e experiências rurais em Guaxupé e região.",
	),
	(
		"Circuito Lago de Furnas",
		"circuito-lago-de-furnas",
		"Municípios banhados pelo Lago de Furnas, incluindo Alfenas e Passos, com lazer náutico.",
	),
	(
		"Circuito Terras Altas da Mantiqueira",
		"circuito-terras-altas-mantiqueira",
		"Altitude, travessias ecológicas e observação da natureza na Serra da Mantiqueira.",
	),
	(
		"Circuito Vale Verde e Quedas D'Água",
		"circuito-vale-verde",
		"Cachoeiras, patrimônio histórico e roteiros rurais integrados no Sul de Minas.",
	),
	(
		"Circuito Serra da Canastra",
		"circuito-serra-da-canastra",
		"Turismo de aventura, queijos artesanais e parques naturais no sudoeste mineiro.",
	),
]

MOCK_CITIES = [
	(
		"Poços de Caldas",
		"pocos-de-caldas",
		"3151800",
		-21.787360,
		-46.566410,
		"caminhos-gerais",
		"Estância termal e polo regional de turismo, cultura, teleférico e eventos no Sul de Minas.",
		163742,
		10732908,
		83,
		690,
		189,
		11629,
		65798,
		546.96,
	),
	(
		"Varginha",
		"varginha",
		"3170700",
		-21.551389,
		-45.430278,
		"circuito-lago-de-furnas",
		"Polo comercial, cafeeiro e de turismo temático e de negócios no Sul de Minas.",
		136467,
		6850000,
		42,
		410,
		98,
		7800,
		48200,
		395.4,
	),
	(
		"Pouso Alegre",
		"pouso-alegre",
		"3152500",
		-22.230000,
		-45.936389,
		"circuito-caminhos-sul-de-minas",
		"Principal entroncamento logístico da Fernão Dias, com forte setor de serviços e eventos.",
		152217,
		9120000,
		49,
		465,
		112,
		9200,
		54900,
		542.8,
	),
	(
		"Passos",
		"passos",
		"3147900",
		-20.718889,
		-46.609722,
		"circuito-lago-de-furnas",
		"Portal do sudoeste mineiro e apoio turístico ao Lago de Furnas e Serra da Canastra.",
		111939,
		4420000,
		34,
		320,
		74,
		5400,
		33100,
		1338.1,
	),
	(
		"Itajubá",
		"itajuba",
		"3132400",
		-22.425556,
		-45.452778,
		"circuito-terras-altas-mantiqueira",
		"Cidade universitária e tecnológica encravada na Serra da Mantiqueira.",
		93073,
		3850000,
		29,
		260,
		64,
		4600,
		29400,
		294.8,
	),
	(
		"Alfenas",
		"alfenas",
		"3101600",
		-21.429167,
		-45.947222,
		"circuito-lago-de-furnas",
		"Polo universitário e de serviços às margens do Lago de Furnas.",
		78974,
		3120000,
		26,
		230,
		58,
		3950,
		24600,
		850.4,
	),
	(
		"São Lourenço",
		"sao-lourenco",
		"3163700",
		-22.116111,
		-45.054167,
		"circuito-das-aguas",
		"Estância hidromineral clássica com Parque das Águas, Trem das Águas e gastronomia.",
		44798,
		1598400,
		54,
		198,
		48,
		1950,
		12450,
		58.02,
	),
	(
		"Caxambu",
		"caxambu",
		"3115500",
		-21.977500,
		-44.933056,
		"circuito-das-aguas",
		"Reconhecida pelas 12 fontes de águas minerais e patrimônio arquitetônico histórico.",
		21056,
		648200,
		31,
		84,
		26,
		790,
		5120,
		100.48,
	),
	(
		"Camanducaia",
		"camanducaia",
		"3110500",
		-22.755278,
		-46.144444,
		"circuito-serras-verdes",
		"Abriga o distrito de Monte Verde, destino referência em turismo de inverno e trilhas.",
		26097,
		1125800,
		146,
		175,
		39,
		1420,
		8910,
		528.7,
	),
	(
		"Andradas",
		"andradas",
		"3102600",
		-22.067900,
		-46.569200,
		"caminhos-gerais",
		"Capital do vinho no Sul de Minas e referência em voo livre no Pico do Gavião.",
		40548,
		1480000,
		22,
		142,
		34,
		1680,
		11200,
		469.4,
	),
	(
		"Capitólio",
		"capitolio",
		"3112800",
		-20.614722,
		-46.049722,
		"circuito-nascentes-gerais",
		"Famosa pelos cânions, cachoeiras e passeios náuticos no Lago de Furnas.",
		10380,
		485000,
		68,
		96,
		24,
		640,
		3450,
		521.8,
	),
	(
		"Gonçalves",
		"goncalves",
		"3127400",
		-22.658889,
		-45.854167,
		"circuito-serras-verdes",
		"Destino de ecoturismo, gastronomia artesanal e paisagens da Mantiqueira.",
		4729,
		195000,
		48,
		54,
		16,
		310,
		1420,
		187.4,
	),
	(
		"Extrema",
		"extrema",
		"3125100",
		-22.854722,
		-46.318333,
		"circuito-serras-verdes",
		"Portal de entrada de Minas Gerais com rotas ecológicas, cachoeiras e parques.",
		53482,
		11400000,
		36,
		210,
		44,
		3200,
		28400,
		244.6,
	),
	(
		"Guaxupé",
		"guaxupe",
		"3128700",
		-21.305278,
		-46.712778,
		"circuito-montanhas-cafeeiras",
		"Referência em cafeicultura especial e patrimônio cultural no sudoeste mineiro.",
		50911,
		2150000,
		20,
		155,
		38,
		2100,
		14800,
		286.4,
	),
	(
		"Três Corações",
		"tres-coracoes",
		"3169300",
		-21.694722,
		-45.255278,
		"circuito-caminhos-sul-de-minas",
		"Cidade histórica com forte identidade cultural, esportiva e de serviços regionais.",
		75485,
		3480000,
		25,
		215,
		52,
		3400,
		21900,
		828.0,
	),
]

MOCK_PONTOS = [
	(
		"Thermas Antônio Carlos",
		"thermas-antonio-carlos",
		"pocos-de-caldas",
		"Turismo Termal",
		True,
		96,
		-21.7892,
		-46.5658,
		"Edifício histórico de banhos termais e arquitetura neoclássica.",
	),
	(
		"Recanto Japonês",
		"recanto-japones",
		"pocos-de-caldas",
		"Parques e Jardins",
		True,
		89,
		-21.7975,
		-46.5784,
		"Jardim oriental tradicional com lago de carpas e casa de chá.",
	),
	(
		"Parque das Águas de Caxambu",
		"parque-das-aguas-caxambu",
		"caxambu",
		"Turismo Termal",
		True,
		94,
		-21.9765,
		-44.9338,
		"Complexo com 12 fontes de águas minerais gasosas e balneário.",
	),
	(
		"Trem das Águas",
		"trem-das-aguas",
		"sao-lourenco",
		"Turismo Cultural",
		True,
		92,
		-22.1155,
		-45.0522,
		"Passeio histórico de maria-fumaça ligando São Lourenço a Soledade de Minas.",
	),
	(
		"Trilha da Pedra Redonda",
		"pedra-redonda-monte-verde",
		"camanducaia",
		"Ecoturismo",
		True,
		95,
		-22.8630,
		-46.0340,
		"Mirante a 1.990m de altitude na Serra da Mantiqueira em Monte Verde.",
	),
	(
		"Pico do Gavião",
		"pico-do-gaviao",
		"andradas",
		"Turismo de Aventura",
		True,
		88,
		-22.0786,
		-46.6328,
		"Rampa internacional de voo livre com vista panorâmica da divisa MG/SP.",
	),
	(
		"Mirante dos Cânions de Capitólio",
		"mirante-canions-capitolio",
		"capitolio",
		"Ecoturismo",
		True,
		98,
		-20.6458,
		-46.2719,
		"Mirante natural sobre os paredões rochosos e águas esmeralda de Furnas.",
	),
	(
		"Cachoeira das Sete Quedas",
		"cachoeira-sete-quedas-goncalves",
		"goncalves",
		"Ecoturismo",
		False,
		84,
		-22.6481,
		-45.8422,
		"Quedas d'água cristalinas cercadas por mata atlântica de altitude.",
	),
	(
		"Parque Municipal de Pouso Alegre",
		"parque-municipal-pouso-alegre",
		"pouso-alegre",
		"Lazer e Cultura",
		False,
		79,
		-22.2281,
		-45.9255,
		"Área verde urbana com trilhas, lago e espaço para eventos culturais.",
	),
	(
		"Parque Zoobotânico de Varginha",
		"parque-zoobotanico-varginha",
		"varginha",
		"Lazer e Cultura",
		False,
		81,
		-21.5594,
		-45.4391,
		"Reserva ecológica urbana e espaço de lazer familiar.",
	),
	(
		"Parque Municipal de Extrema",
		"parque-municipal-extrema",
		"extrema",
		"Ecoturismo",
		False,
		83,
		-22.8520,
		-46.3120,
		"Parque ecológico na rota da Serra do Lopo com infraestrutura para visitantes.",
	),
	(
		"Lago do Parque Ecológico de Alfenas",
		"lago-parque-alfenas",
		"alfenas",
		"Lazer e Cultura",
		False,
		77,
		-21.4342,
		-45.9410,
		"Espaço de convivência, esportes náuticos leves e contemplação.",
	),
]

MOCK_EVENTOS = [
	(
		"Festival de Inverno de Poços de Caldas",
		"festival-inverno-pocos",
		"pocos-de-caldas",
		10,
		15,
		True,
		96,
		-21.7878,
		-46.5613,
	),
	("Encontro das Águas Minerais", "encontro-aguas-caxambu", "caxambu", 18, 21, True, 85, -21.9765, -44.9338),
	(
		"Temporada de Inverno de Monte Verde",
		"temporada-inverno-camanducaia",
		"camanducaia",
		5,
		14,
		True,
		93,
		-22.8630,
		-46.0340,
	),
	(
		"Festival Gastronômico de São Lourenço",
		"festival-gastronomia-sao-lourenco",
		"sao-lourenco",
		25,
		28,
		True,
		84,
		-22.1161,
		-45.0542,
	),
	("Festa do Vinho de Andradas", "festa-do-vinho-andradas", "andradas", 30, 34, True, 88, -22.0679, -46.5692),
	(
		"Fórum Regional de Turismo e Negócios",
		"forum-turismo-pouso-alegre",
		"pouso-alegre",
		7,
		9,
		True,
		89,
		-22.2300,
		-45.9364,
	),
	("Regata dos Cânions de Capitólio", "regata-canions-capitolio", "capitolio", 35, 37, True, 90, -20.6147, -46.0497),
	(
		"Feira de Produtos Orgânicos da Serra",
		"feira-organicos-goncalves",
		"goncalves",
		2,
		4,
		False,
		74,
		-22.6589,
		-45.8542,
	),
	("Expo Sul de Minas", "expo-sul-varginha", "varginha", 40, 44, True, 86, -21.5514, -45.4303),
	(
		"Festival de Cafés Especiais de Guaxupé",
		"festival-cafes-guaxupe",
		"guaxupe",
		20,
		22,
		False,
		79,
		-21.3053,
		-46.7128,
	),
	(
		"Encontro de Ecoturismo da Mantiqueira",
		"ecoturismo-mantiqueira-itajuba",
		"itajuba",
		14,
		16,
		False,
		76,
		-22.4256,
		-45.4528,
	),
	("Circuito Cultural de Passos e Furnas", "circuito-cultural-passos", "passos", 28, 30, False, 72, -20.7189, -46.6097),
]

MOCK_ESTABELECIMENTOS_GEO = [
	(
		"31518001000101",
		"Hotel Palace Poços",
		"Hospedagem",
		"Praça Pedro Sanches, 110",
		"(35) 3722-1100",
		"pocos-de-caldas",
		-21.7879,
		-46.5649,
	),
	(
		"31518001000102",
		"Cantina do Vulcão",
		"Alimentação",
		"Rua Assis Figueiredo, 840",
		"(35) 3721-2200",
		"pocos-de-caldas",
		-21.7862,
		-46.5671,
	),
	(
		"31155001000103",
		"Hotel Glória Caxambu",
		"Hospedagem",
		"Av. Camilo Soares, 590",
		"(35) 3341-9200",
		"caxambu",
		-21.9760,
		-44.9345,
	),
	(
		"31637001000104",
		"Empório das Águas",
		"Alimentação",
		"Av. Dom Pedro II, 412",
		"(35) 3332-4410",
		"sao-lourenco",
		-22.1170,
		-45.0531,
	),
	(
		"31105001000105",
		"Pousada Serra Alta",
		"Hospedagem",
		"Av. Monte Verde, 1450",
		"(35) 3438-1800",
		"camanducaia",
		-22.8621,
		-46.0362,
	),
	(
		"31105001000106",
		"Restaurante Pinheiro Bravo",
		"Alimentação",
		"Rua Bem-Te-Vi, 220",
		"(35) 3438-2590",
		"camanducaia",
		-22.8610,
		-46.0345,
	),
	(
		"31128001000107",
		"Náutica Cânions Tour",
		"Agência e Operadores",
		"Rod. MG-050, Km 306",
		"(37) 3373-1400",
		"capitolio",
		-20.6311,
		-46.2540,
	),
	(
		"31026001000108",
		"Vinícola Casa Geraldo",
		"Entretenimento",
		"Estrada Andradas-Jaguari, Km 4",
		"(35) 3731-1600",
		"andradas",
		-22.0710,
		-46.5820,
	),
	(
		"31525001000109",
		"Expresso Sul de Minas",
		"Transportes",
		"Av. Prefeito Tuany Toledo, 310",
		"(35) 3422-7700",
		"pouso-alegre",
		-22.2315,
		-45.9370,
	),
	(
		"31707001000110",
		"Café & Memória Varginha",
		"Comércio e Serviços",
		"Rua Presidente Antônio Carlos, 500",
		"(35) 3221-8890",
		"varginha",
		-21.5525,
		-45.4310,
	),
	(
		"31274001000111",
		"Bistrô da Mantiqueira",
		"Alimentação",
		"Rua Coronel João Vieira, 88",
		"(35) 3654-1290",
		"goncalves",
		-22.6591,
		-45.8548,
	),
	(
		"31251001000112",
		"Parque Aventura Extrema",
		"Entretenimento",
		"Estrada da Serra do Lopo, Km 6",
		"(35) 3435-4100",
		"extrema",
		-22.8602,
		-46.3091,
	),
]

MOCK_NOTICIAS = [
	(
		"Poços de Caldas amplia fluxo turístico com agenda cultural integrada",
		"noticia-pocos-agenda",
		"pocos-de-caldas",
		"caminhos-gerais",
		True,
		"Eventos",
	),
	(
		"Circuito das Águas consolida roteiro histórico e hidromineral",
		"noticia-caxambu-aguas",
		"caxambu",
		"circuito-das-aguas",
		True,
		"Governança",
	),
	(
		"Ecoturismo na Mantiqueira registra alta ocupação na temporada",
		"noticia-camanducaia-mantiqueira",
		"camanducaia",
		"circuito-serras-verdes",
		True,
		"Ecoturismo",
	),
	(
		"Capitólio fortalece turismo náutico com novas sinalizações",
		"noticia-capitolio-nautico",
		"capitolio",
		"circuito-nascentes-gerais",
		True,
		"Infraestrutura",
	),
	(
		"Gastronomia artesanal movimenta pequenos municípios serranos",
		"noticia-goncalves-gastronomia",
		"goncalves",
		"circuito-serras-verdes",
		False,
		"Gastronomia",
	),
	(
		"Saldo de empregos no setor de hospedagem cresce no Sul de Minas",
		"noticia-pouso-alegre-empregos",
		"pouso-alegre",
		"circuito-caminhos-sul-de-minas",
		True,
		"Mercado de Trabalho",
	),
	(
		"Andradas impulsiona enoturismo com rotas em vinícolas familiares",
		"noticia-andradas-enoturismo",
		"andradas",
		"caminhos-gerais",
		False,
		"Enoturismo",
	),
	(
		"São Lourenço celebra aumento de visitantes no Trem das Águas",
		"noticia-sao-lourenco-trem",
		"sao-lourenco",
		"circuito-das-aguas",
		False,
		"Cultura",
	),
	(
		"Varginha amplia rede de serviços para turismo de negócios e feiras",
		"noticia-varginha-negocios",
		"varginha",
		"circuito-lago-de-furnas",
		False,
		"Economia",
	),
	(
		"Guaxupé integra roteiro de cafés especiais com fazendas históricas",
		"noticia-guaxupe-cafes",
		"guaxupe",
		"circuito-montanhas-cafeeiras",
		False,
		"Turismo Rural",
	),
	(
		"Itajubá lança calendário de trilhas e observação na Mantiqueira",
		"noticia-itajuba-trilhas",
		"itajuba",
		"circuito-terras-altas-mantiqueira",
		False,
		"Ecoturismo",
	),
	(
		"Extrema investe em sinalização inteligente para parques naturais",
		"noticia-extrema-parques",
		"extrema",
		"circuito-serras-verdes",
		False,
		"Inovação",
	),
]


class Command(BaseCommand):
	help = "Popula dados realistas e idempotentes (>=10 registros por modelo) em website_backend."

	def add_arguments(self, parser):
		parser.add_argument(
			"--with-labor-sample",
			action="store_true",
			help="Também popula amostras leves de CNAE, Estabelecimento (RF), RAIS e CAGED para testes do dashboard.",
		)
		parser.add_argument(
			"--replace",
			action="store_true",
			help="Sobrescreve descrição, coordenadas e indicadores já preenchidos nos registros mockados.",
		)
		parser.add_argument(
			"--fetch-real-images",
			action="store_true",
			help="Busca fotos reais no Wikimedia Commons e salva em MEDIA_ROOT/website/images/.",
		)

	@transaction.atomic
	def handle(self, *args, **options):
		self._used_urls: set[str] = set()
		self._search_cache: dict[str, list[tuple[str, str]]] = {}
		replace = options["replace"]
		fetch_real = options["fetch_real_images"]

		# 1. Estados (10)
		mg, _ = Estado.objects.get_or_create(
			abbreviation="MG",
			defaults={
				"name": "Minas Gerais",
				"slug": "minas-gerais",
				"description": (
					"<h2>Minas Gerais — Sul de Minas</h2>"
					"<p>Estado referência em turismo cultural, estâncias hidrominerais, serras e cafeicultura de altitude.</p>"
				),
			},
		)
		if replace or not mg.description:
			mg.description = (
				"<h2>Minas Gerais — Sul de Minas</h2>"
				"<p>Estado referência em turismo cultural, estâncias hidrominerais, serras e cafeicultura de altitude.</p>"
			)
			mg.save()

		estado_ct = ContentType.objects.get_for_model(Estado)
		self._ensure_gallery(estado_ct, mg.id, "estado", mg.name, 0, [f"{mg.name} turismo"], count=2, fetch_real=fetch_real)
		Contato.objects.get_or_create(
			content_type=estado_ct,
			object_id=mg.id,
			type=Contato.Tipo.WEBSITE,
			defaults={
				"label": "Portal de Turismo de Minas Gerais",
				"value": "https://www.minasgerais.com.br",
				"order": 0,
				"latitude": Decimal("-19.916681"),
				"longitude": Decimal("-43.934493"),
			},
		)
		for idx, (name, slug, abbr, desc) in enumerate(OTHER_STATES):
			est, _ = Estado.objects.get_or_create(
				abbreviation=abbr,
				defaults={"name": name, "slug": slug, "description": f"<h2>{name}</h2><p>{desc}</p>"},
			)
			if replace or not est.description:
				est.description = f"<h2>{name}</h2><p>{desc}</p>"
				est.save()
			self._ensure_gallery(
				estado_ct, est.id, "estado", name, idx + 1, [f"{name} Brasil"], count=1, fetch_real=fetch_real
			)

		# 2. IGRs (11)
		igr_ct = ContentType.objects.get_for_model(IGR)
		igrs_by_slug: dict[str, IGR] = {}
		for idx, (name, slug, desc) in enumerate(MOCK_IGRS):
			igr, _ = IGR.objects.get_or_create(
				slug=slug,
				defaults={"name": name, "description": f"<h2>{name}</h2><p>{desc}</p>"},
			)
			if replace or not igr.description:
				igr.name = name
				igr.description = f"<h2>{name}</h2><p>{desc}</p>"
				igr.save()
			igrs_by_slug[slug] = igr
			self._ensure_gallery(igr_ct, igr.id, "igr", name, idx, [f"{name} Minas Gerais"], count=2, fetch_real=fetch_real)
			Contato.objects.get_or_create(
				content_type=igr_ct,
				object_id=igr.id,
				type=Contato.Tipo.EMAIL,
				defaults={
					"label": f"Contato {name}",
					"value": f"contato@{slug}.org.br",
					"order": 0,
					"latitude": Decimal("-21.787360"),
					"longitude": Decimal("-46.566410"),
				},
			)

		# 3. Cidades & CidadeData (15)
		city_ct = ContentType.objects.get_for_model(Cidade)
		city_by_slug: dict[str, Cidade] = {}
		for idx, (name, slug, ibge, lat, lon, igr_slug, desc, pop, pib, hosp, rest, cult, emp, ocup, area) in enumerate(
			MOCK_CITIES
		):
			cidade, _ = Cidade.objects.get_or_create(
				state=mg,
				slug=slug,
				defaults={
					"name": name,
					"ibge_code": ibge,
					"latitude": Decimal(f"{lat:.6f}"),
					"longitude": Decimal(f"{lon:.6f}"),
					"description": f"<h2>{name}</h2><p>{desc}</p>",
				},
			)
			changed_city = False
			if replace or cidade.latitude is None:
				cidade.latitude = Decimal(f"{lat:.6f}")
				changed_city = True
			if replace or cidade.longitude is None:
				cidade.longitude = Decimal(f"{lon:.6f}")
				changed_city = True
			if replace or not cidade.description:
				cidade.description = f"<h2>{name}</h2><p>{desc}</p>"
				changed_city = True
			if changed_city:
				cidade.save()

			cidade.igrs.add(igrs_by_slug[igr_slug])
			city_by_slug[slug] = cidade

			self._ensure_gallery(
				city_ct, cidade.id, "cidade", name, idx, [f"{name} Minas Gerais"], count=2, fetch_real=fetch_real
			)
			Contato.objects.get_or_create(
				content_type=city_ct,
				object_id=cidade.id,
				type=Contato.Tipo.WEBSITE,
				defaults={
					"label": f"Turismo {name}",
					"value": f"https://turismo.{slug}.mg.gov.br",
					"order": 0,
					"latitude": cidade.latitude,
					"longitude": cidade.longitude,
				},
			)

			cd, _ = CidadeData.objects.get_or_create(cidade=cidade)
			effective_pop = cd.populacao or pop
			effective_pib = cd.pib or pib
			effective_hosp = cd.hospedagens or hosp
			effective_cult = cd.unidades_cultura_lazer or cult
			effective_emp = cd.empresas_atuantes or emp
			effective_ocup = cd.pessoal_ocupado or ocup
			effective_area = cd.area_territorial or area
			info_defaults = {
				"populacao": effective_pop,
				"populacao_estimada": int(effective_pop * 1.04),
				"pib": effective_pib,
				"pib_per_capta": int(effective_pib / max(effective_pop, 1)),
				"vab_servicos": int(effective_pib * 0.56),
				"idh": 0.745,
				"idhm": 0.745,
				"hospedagens": effective_hosp,
				"leitos": effective_hosp * 48,
				"restaurantes": cd.restaurantes or rest,
				"unidades_cultura_lazer": effective_cult,
				"empresas_atuantes": effective_emp,
				"pessoal_ocupado": effective_ocup,
				"pessoal_assalariado": int(effective_ocup * 0.78),
				"salario_medio_mensal": 2.1,
				"munic": effective_cult,
				"indicador_cultural_munic": effective_cult,
				"munic_cultura": max(1, effective_cult // 2),
				"pnad": int(effective_pop * 0.62),
				"estatistica_pnad": int(effective_pop * 0.58),
				"pnad_rendimento": 2650,
				"pnad_ocupacao": int(effective_pop * 0.49),
				"area_territorial": effective_area,
				"area": effective_area,
				"densidade_demografica": round(effective_pop / max(effective_area, 1.0), 2),
				"densidade": round(effective_pop / max(effective_area, 1.0), 2),
				"escolarizacao": 97.2,
				"taxa_escolarizacao": 97.2,
			}
			cd_changed = False
			for field_name, val in info_defaults.items():
				if replace or getattr(cd, field_name) is None:
					setattr(cd, field_name, val)
					cd_changed = True
			if cd_changed:
				cd.save()

		# 4. Pontos Turísticos (12)
		ponto_ct = ContentType.objects.get_for_model(PontoTuristico)
		for idx, (name, slug, c_slug, cat, feat, pop, lat, lon, desc) in enumerate(MOCK_PONTOS):
			c = city_by_slug[c_slug]
			pt, _ = PontoTuristico.objects.update_or_create(
				cidade=c,
				slug=slug,
				defaults={
					"name": name,
					"category": cat,
					"is_featured": feat,
					"popularity": pop,
					"latitude": Decimal(f"{lat:.6f}"),
					"longitude": Decimal(f"{lon:.6f}"),
					"description": f"<h2>{name}</h2><p>{desc}</p>",
				},
			)
			self._ensure_gallery(ponto_ct, pt.id, "ponto", name, idx, [f"{name} {c.name}"], count=2, fetch_real=fetch_real)
			Contato.objects.get_or_create(
				content_type=ponto_ct,
				object_id=pt.id,
				type=Contato.Tipo.LOCATION,
				defaults={
					"label": f"{name} — {c.name}/MG",
					"value": f"Zona Turística Central, {c.name} - MG",
					"order": 0,
					"latitude": pt.latitude,
					"longitude": pt.longitude,
				},
			)

		# 5. Eventos (12)
		now = timezone.now()
		evento_ct = ContentType.objects.get_for_model(Evento)
		for idx, (name, slug, c_slug, s_d, e_d, feat, pop, lat, lon) in enumerate(MOCK_EVENTOS):
			c = city_by_slug[c_slug]
			ev, _ = Evento.objects.update_or_create(
				cidade=c,
				slug=slug,
				defaults={
					"name": name,
					"description": f"<h2>{name}</h2><p>Evento turístico e cultural realizado em {c.name}/MG.</p>",
					"start_date": now + timedelta(days=s_d),
					"end_date": now + timedelta(days=e_d),
					"is_featured": feat,
					"popularity": pop,
					"latitude": Decimal(f"{lat:.6f}"),
					"longitude": Decimal(f"{lon:.6f}"),
				},
			)
			self._ensure_gallery(evento_ct, ev.id, "evento", name, idx, [f"{name} {c.name}"], count=2, fetch_real=fetch_real)
			Contato.objects.get_or_create(
				content_type=evento_ct,
				object_id=ev.id,
				type=Contato.Tipo.WHATSAPP,
				defaults={
					"label": f"Informações — {name}",
					"value": f"+55 35 999{idx:02d}-10{idx:02d}",
					"order": 0,
					"latitude": ev.latitude,
					"longitude": ev.longitude,
				},
			)

		# 6. EstabelecimentosGeo (12)
		estab_ct = ContentType.objects.get_for_model(EstabelecimentoGeo)
		for idx, (cnpj, nome, cat, end, tel, c_slug, lat, lon) in enumerate(MOCK_ESTABELECIMENTOS_GEO):
			c = city_by_slug[c_slug]
			eg, _ = EstabelecimentoGeo.objects.update_or_create(
				cnpj_completo=cnpj,
				defaults={
					"nome": nome,
					"categoria": cat,
					"endereco": end,
					"telefone": tel,
					"cidade": c,
					"latitude": Decimal(f"{lat:.6f}"),
					"longitude": Decimal(f"{lon:.6f}"),
				},
			)
			self._ensure_gallery(estab_ct, eg.id, "local", nome, idx, [f"{cat} {c.name}"], count=1, fetch_real=fetch_real)

		# 7. Notícias (12)
		noticia_ct = ContentType.objects.get_for_model(Noticia)
		for idx, (title, slug, c_slug, i_slug, feat, cat) in enumerate(MOCK_NOTICIAS):
			c = city_by_slug[c_slug]
			igr = igrs_by_slug[i_slug]
			nt, _ = Noticia.objects.update_or_create(
				slug=slug,
				defaults={
					"title": title,
					"summary": f"Acompanhamento regional de indicadores e iniciativas turísticas em {c.name}.",
					"content": (
						f"<h2>{title}</h2>"
						f"<p>Levantamento do Observatório Regional do Turismo do Sul de Minas destaca avanços em "
						f"<strong>{c.name}</strong> e na governança de <em>{igr.name}</em>.</p>"
					),
					"published_at": now - timedelta(days=idx + 1),
					"is_featured": feat,
					"category": cat,
					"author": "Redação Observatório Regional",
					"source_url": f"https://observatorio.ifsuldeminas.edu.br/noticias/{slug}",
					"tags": ["turismo", "sul-de-minas", cat.lower(), c.name],
					"cidade": c,
					"igr": igr,
				},
			)
			self._ensure_gallery(
				noticia_ct, nt.id, "noticia", title, idx, [f"{cat} {c.name}"], count=1, fetch_real=fetch_real
			)

		# 8. Contatos sociais extras para cobrir todos os tipos
		extra_contacts = [
			(Contato.Tipo.INSTAGRAM, "Instagram Oficial", "@turismosuldeminas", "pocos-de-caldas"),
			(Contato.Tipo.FACEBOOK, "Página Facebook", "https://facebook.com/turismocaxambu", "caxambu"),
			(Contato.Tipo.YOUTUBE, "Canal YouTube", "https://youtube.com/@turismosaolourenco", "sao-lourenco"),
			(Contato.Tipo.TIKTOK, "TikTok Turismo", "@monteverdeoficial", "camanducaia"),
			(Contato.Tipo.PHONE, "Central de Atendimento", "(35) 3729-7000", "pouso-alegre"),
		]
		for idx, (ctype, label, val, c_slug) in enumerate(extra_contacts):
			c = city_by_slug[c_slug]
			Contato.objects.get_or_create(
				content_type=city_ct,
				object_id=c.id,
				type=ctype,
				defaults={
					"label": label,
					"value": val,
					"order": idx + 1,
					"latitude": c.latitude,
					"longitude": c.longitude,
				},
			)

		# 9. Gestores (10 Cidade + 10 IGR)
		User = get_user_model()
		cidade_keys = list(city_by_slug.keys())[:10]
		for idx, c_slug in enumerate(cidade_keys):
			c = city_by_slug[c_slug]
			uname = f"gestor_cidade_{idx + 1:02d}"
			user, created = User.objects.get_or_create(
				username=uname,
				defaults={
					"email": f"{uname}@observatorio.mg.gov.br",
					"first_name": "Gestor",
					"last_name": c.name[:30],
					"is_staff": False,
					"is_superuser": False,
					"is_active": True,
				},
			)
			if created:
				user.set_unusable_password()
				user.save()
			GestorCidade.objects.update_or_create(user=user, defaults={"cidade": c})

		igr_keys = list(igrs_by_slug.keys())[:10]
		for idx, i_slug in enumerate(igr_keys):
			igr = igrs_by_slug[i_slug]
			uname = f"gestor_igr_{idx + 1:02d}"
			user, created = User.objects.get_or_create(
				username=uname,
				defaults={
					"email": f"{uname}@observatorio.mg.gov.br",
					"first_name": "Gestor",
					"last_name": igr.name[:30],
					"is_staff": False,
					"is_superuser": False,
					"is_active": True,
				},
			)
			if created:
				user.set_unusable_password()
				user.save()
			GestorIGR.objects.update_or_create(user=user, defaults={"igr": igr})

		# 10. Solicitações de Gestor (10)
		admin_user = User.objects.filter(is_superuser=True).first() or User.objects.first()
		statuses = [
			SolicitacaoGestor.Status.PENDENTE,
			SolicitacaoGestor.Status.APROVADA,
			SolicitacaoGestor.Status.RECUSADA,
		]
		tipos = [
			SolicitacaoGestor.TipoVinculo.CIDADE,
			SolicitacaoGestor.TipoVinculo.IGR,
			SolicitacaoGestor.TipoVinculo.AMBAS,
		]
		for idx in range(10):
			c = city_by_slug[cidade_keys[idx]]
			igr = igrs_by_slug[igr_keys[idx]]
			st = statuses[idx % len(statuses)]
			tp = tipos[idx % len(tipos)]
			prot = f"OTSM-2026-{idx + 101:04d}"
			sol, created = SolicitacaoGestor.objects.get_or_create(
				protocolo=prot,
				defaults={
					"nome": f"Responsável Técnico {idx + 1} ({c.name})",
					"email": f"solicitante{idx + 1}@turismo.mg.gov.br",
					"telefone": f"(35) 998{idx:02d}-40{idx:02d}",
					"cargo": "Diretor(a) Municipal de Turismo",
					"orgao": f"Secretaria de Turismo de {c.name}",
					"tipo_vinculo": tp,
					"cidade_nome": c.name,
					"igr_nome": igr.name,
					"modulos": ["eventos", "pontos_turisticos", "noticias"],
					"username_sugerido": f"gestor_cidade_{idx + 1:02d}",
					"email_cadastro": f"gestor_cidade_{idx + 1:02d}@observatorio.mg.gov.br",
					"justificativa": f"Solicitação institucional para atualização dos indicadores e agenda turística de {c.name}.",
					"status": st,
					"observacao_analise": (
						"Análise registrada pela coordenação do Observatório."
						if st != SolicitacaoGestor.Status.PENDENTE
						else "Aguardando conferência documental."
					),
					"usuario_criado": (
						User.objects.filter(username=f"gestor_cidade_{idx + 1:02d}").first()
						if st == SolicitacaoGestor.Status.APROVADA
						else None
					),
					"analisado_por": admin_user if st != SolicitacaoGestor.Status.PENDENTE else None,
					"analisado_em": now - timedelta(days=idx) if st != SolicitacaoGestor.Status.PENDENTE else None,
					"email_enviado": st != SolicitacaoGestor.Status.PENDENTE,
					"erro_envio_email": "" if st != SolicitacaoGestor.Status.RECUSADA else "Recusa por documentação incompleta.",
				},
			)
			if created and not sol.documento_comprobatorio:
				sol.documento_comprobatorio.save(
					f"oficio_{prot.lower()}.pdf",
					ContentFile(b"%PDF-1.4\n%Mock oficio comprovatorio\n"),
					save=True,
				)

		if options["with_labor_sample"]:
			self._seed_labor_sample(city_by_slug)

		self.stdout.write(self.style.SUCCESS("Mock data seeded successfully across website_backend models."))

	def _ensure_gallery(
		self,
		content_type: ContentType,
		object_id: int,
		prefix: str,
		label: str,
		start_idx: int,
		queries: list[str],
		count: int = 2,
		fetch_real: bool = False,
	):
		existing = Imagem.objects.filter(content_type=content_type, object_id=object_id)
		if existing.count() >= count:
			return

		needed = count - existing.count()
		start_order = existing.count()
		has_cover = existing.filter(is_cover=True).exists()

		if fetch_real:
			downloaded = self._download_distinct_images(queries, needed)
			for offset, (data, ext) in enumerate(downloaded):
				order = start_order + offset
				is_cover = order == 0 and not has_cover
				fname = f"{prefix}-{slugify(label)[:45]}-{order + 1}.{ext}"
				im = Imagem(
					content_type=content_type,
					object_id=object_id,
					alt_text=f"{label} ({order + 1})",
					caption=f"{label} — {'Capa' if is_cover else f'Galeria {order + 1}'}",
					is_cover=is_cover,
					order=order,
				)
				im.image.save(fname, ContentFile(data), save=True)
				if is_cover:
					has_cover = True
			return

		for offset in range(needed):
			order = start_order + offset
			is_cover = order == 0 and not has_cover
			image_path = self._resolve_local_or_sample_image(prefix, label, order, start_idx + offset)
			Imagem.objects.get_or_create(
				content_type=content_type,
				object_id=object_id,
				order=order,
				defaults={
					"image": image_path,
					"alt_text": f"{label} ({order + 1})",
					"caption": f"{label} — {'Capa' if is_cover else f'Galeria {order + 1}'}",
					"is_cover": is_cover,
				},
			)
			if is_cover:
				has_cover = True

	def _resolve_local_or_sample_image(self, prefix: str, label: str, order: int, fallback_idx: int) -> str:
		slug_part = slugify(label)[:45]
		for ext in ("jpg", "png", "webp"):
			rel = f"website/images/{prefix}-{slug_part}-{order + 1}.{ext}"
			if os.path.isfile(os.path.join(settings.MEDIA_ROOT, rel)):
				return rel
		return SAMPLE_IMAGES[fallback_idx % len(SAMPLE_IMAGES)]

	def _search_commons(self, query: str) -> list[tuple[str, str]]:
		if query in self._search_cache:
			return self._search_cache[query]
		params = urllib.parse.urlencode(
			{
				"action": "query",
				"generator": "search",
				"gsrsearch": query,
				"gsrnamespace": "6",
				"gsrlimit": "12",
				"prop": "imageinfo",
				"iiprop": "url|mime|size",
				"iiurlwidth": "960",
				"format": "json",
			}
		)
		time.sleep(0.35)
		candidates: list[tuple[str, str]] = []
		try:
			req = urllib.request.Request(f"https://commons.wikimedia.org/w/api.php?{params}", headers=WIKIMEDIA_HEADERS)
			with urllib.request.urlopen(req, timeout=15) as resp:
				payload = json.loads(resp.read().decode("utf-8"))
			pages = payload.get("query", {}).get("pages", {})
			for _, page in sorted(pages.items(), key=lambda kv: kv[1].get("index", 999)):
				title = (page.get("title") or "").lower()
				if any(w in title for w in REJECT_IMAGE_WORDS):
					continue
				ii = (page.get("imageinfo") or [{}])[0]
				mime = (ii.get("mime") or "").lower()
				if mime not in {"image/jpeg", "image/png", "image/webp"}:
					continue
				dl_url = ii.get("thumburl")
				if not dl_url and (ii.get("size") or 0) < 8_000_000:
					dl_url = ii.get("url")
				if dl_url:
					candidates.append((dl_url, mime))
		except Exception:
			pass
		self._search_cache[query] = candidates
		return candidates

	def _download_distinct_images(self, queries: list[str], count: int) -> list[tuple[bytes, str]]:
		results: list[tuple[bytes, str]] = []
		for q in queries + FALLBACK_IMAGE_QUERIES:
			if len(results) >= count:
				break
			for dl_url, mime in self._search_commons(q):
				if len(results) >= count:
					break
				if dl_url in self._used_urls:
					continue
				time.sleep(0.35)
				try:
					req = urllib.request.Request(dl_url, headers=WIKIMEDIA_HEADERS)
					with urllib.request.urlopen(req, timeout=20) as resp:
						data = resp.read()
					if len(data) > 2048 and (data[:2] == b"\xff\xd8" or data[:4] == b"\x89PNG" or data[:4] == b"RIFF"):
						self._used_urls.add(dl_url)
						ext = "png" if mime == "image/png" else "webp" if mime == "image/webp" else "jpg"
						results.append((data, ext))
				except Exception:
					pass
		return results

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
