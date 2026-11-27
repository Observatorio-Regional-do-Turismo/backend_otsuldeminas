from datetime import timedelta

from django.contrib.contenttypes.models import ContentType
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from website_backend.manager_serializers import clean_rich_text
from website_backend.models import (
	Cidade,
	CidadeData,
	Contato,
	EstabelecimentoGeo,
	Estado,
	Evento,
	Noticia,
	PontoTuristico,
)


class PublicApiAndSeedTests(TestCase):
	def setUp(self):
		self.client = APIClient()
		self.state = Estado.objects.create(name="Minas Gerais", slug="minas-gerais", abbreviation="MG")
		self.city = Cidade.objects.create(
			name="Poços de Caldas",
			slug="pocos-de-caldas",
			ibge_code="3151800",
			state=self.state,
			latitude=-21.7878,
			longitude=-46.5613,
			description="<h2>Titulo</h2><p>Texto em <b>negrito</b> e <i>italico</i></p>",
		)
		CidadeData.objects.create(cidade=self.city, populacao=163742, pib=10732908)

	def test_rich_text_preserves_formatting_tags_and_strips_xss(self):
		raw = (
			"<h1>Título</h1><h2>Sub</h2><p><b>Negrito</b> <strong>Forte</strong> "
			"<i>Itálico</i> <em>Ênfase</em> <u>Sublinhado</u></p>"
			"<ul><li>Item 1</li></ul><blockquote>Citação</blockquote>"
			'<script>alert(1)</script><p onclick="evil()">Limpo</p>'
		)
		cleaned = clean_rich_text(raw)
		self.assertIn("<h1>Título</h1>", cleaned)
		self.assertIn("<b>Negrito</b>", cleaned)
		self.assertIn("<i>Itálico</i>", cleaned)
		self.assertIn("<ul><li>Item 1</li></ul>", cleaned)
		self.assertIn("<blockquote>Citação</blockquote>", cleaned)
		self.assertNotIn("<script>", cleaned)
		self.assertNotIn("onclick", cleaned)

	def test_evento_endpoint_exposes_popularity_and_city_geo_fields(self):
		now = timezone.now()
		Evento.objects.create(
			name="Evento Popular",
			slug="evento-popular",
			cidade=self.city,
			start_date=now + timedelta(days=5),
			is_featured=True,
			popularity=90,
		)
		Evento.objects.create(
			name="Evento Comum",
			slug="evento-comum",
			cidade=self.city,
			start_date=now + timedelta(days=2),
			is_featured=False,
			popularity=10,
		)

		response = self.client.get("/backend/eventos/?ordering=-popularity")
		self.assertEqual(response.status_code, 200)
		results = response.data["results"]
		self.assertEqual(results[0]["slug"], "evento-popular")
		self.assertEqual(results[0]["cidade_populacao"], 163742)
		self.assertEqual(float(results[0]["cidade_latitude"]), -21.7878)

	def test_mapa_endpoint_returns_cities_spots_events_and_establishments(self):
		ponto = PontoTuristico.objects.create(
			name="Cristo",
			slug="cristo",
			cidade=self.city,
			description="<b>Mirante</b>",
		)
		ponto_ct = ContentType.objects.get_for_model(PontoTuristico)
		Contato.objects.create(
			content_type=ponto_ct,
			object_id=ponto.id,
			type=Contato.Tipo.LOCATION,
			label="Serra",
			value="Serra de São Domingos",
			latitude=-21.7667,
			longitude=-46.5649,
		)
		EstabelecimentoGeo.objects.create(
			cnpj_completo="12345678000199",
			nome="Restaurante Teste",
			categoria="Alimentação",
			cidade=self.city,
			latitude=-21.788,
			longitude=-46.562,
		)

		response = self.client.get("/backend/mapa/")
		self.assertEqual(response.status_code, 200)
		self.assertEqual(len(response.data["cidades"]), 1)
		self.assertEqual(response.data["cidades"][0]["pontos_count"], 1)
		self.assertEqual(float(response.data["pontos_turisticos"][0]["latitude"]), -21.7667)
		self.assertEqual(len(response.data["estabelecimentos"]), 1)

	def test_seed_mock_data_is_idempotent(self):
		call_command("seed_mock_data", "--with-labor-sample")
		first_counts = (
			Cidade.objects.count(),
			PontoTuristico.objects.count(),
			Evento.objects.count(),
			Noticia.objects.count(),
			EstabelecimentoGeo.objects.count(),
		)
		call_command("seed_mock_data", "--with-labor-sample")
		second_counts = (
			Cidade.objects.count(),
			PontoTuristico.objects.count(),
			Evento.objects.count(),
			Noticia.objects.count(),
			EstabelecimentoGeo.objects.count(),
		)
		self.assertEqual(first_counts, second_counts)
		self.assertGreaterEqual(first_counts[1], 8)
		self.assertGreaterEqual(first_counts[4], 8)
		pocos = Cidade.objects.get(slug="pocos-de-caldas")
		self.assertGreaterEqual(pocos.image_relations.count(), 2)
		self.assertEqual(pocos.image_relations.filter(is_cover=True).count(), 1)

	def test_ponto_turistico_filters_slug_featured_and_category(self):
		PontoTuristico.objects.create(
			name="Mirante Principal",
			slug="mirante-principal",
			category="Mirante e Lazer",
			is_featured=True,
			popularity=95,
			cidade=self.city,
		)
		PontoTuristico.objects.create(
			name="Parque Secundário",
			slug="parque-secundario",
			category="Parques",
			is_featured=False,
			popularity=20,
			cidade=self.city,
		)

		featured_res = self.client.get("/backend/pontos-turisticos/?is_featured=true")
		self.assertEqual(featured_res.status_code, 200)
		self.assertEqual(featured_res.data["count"], 1)
		self.assertEqual(featured_res.data["results"][0]["slug"], "mirante-principal")

		slug_res = self.client.get("/backend/pontos-turisticos/?slug=parque-secundario")
		self.assertEqual(slug_res.status_code, 200)
		self.assertEqual(slug_res.data["count"], 1)
		self.assertEqual(slug_res.data["results"][0]["category"], "Parques")

	def test_locais_endpoint_lists_and_filters_establishments(self):
		EstabelecimentoGeo.objects.create(
			cnpj_completo="12345678000188",
			nome="Cantina da Serra",
			categoria="Alimentação",
			endereco="Rua A, 10",
			telefone="(35) 3721-1111",
			cidade=self.city,
			latitude=-21.788,
			longitude=-46.562,
		)
		EstabelecimentoGeo.objects.create(
			cnpj_completo="12345678000177",
			nome="Hotel Termal",
			categoria="Hospedagem",
			cidade=self.city,
			latitude=-21.789,
			longitude=-46.563,
		)

		res = self.client.get("/backend/locais/?categoria=Alimenta")
		self.assertEqual(res.status_code, 200)
		self.assertEqual(res.data["count"], 1)
		self.assertEqual(res.data["results"][0]["nome"], "Cantina da Serra")
		self.assertEqual(res.data["results"][0]["cidade_name"], "Poços de Caldas")

	@override_settings(
		EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
		CONTACT_NOTIFICATION_EMAIL="observatoriodoturismomg@gmail.com",
		DEFAULT_FROM_EMAIL="noreply@observatorio.local",
	)
	def test_solicitacao_gestor_sends_notification_email_and_saves_record(self):
		mail.outbox.clear()
		# Missing document must be rejected
		missing_doc = self.client.post(
			"/backend/solicitacoes-gestor/",
			{
				"nome": "Maria Silva",
				"email": "maria@prefeitura.mg.gov.br",
				"telefone": "(35) 99999-0000",
				"cargo": "Diretora de Turismo",
				"tipoVinculo": "cidade",
				"cidadeNome": "Poços de Caldas",
			},
			format="multipart",
		)
		self.assertEqual(missing_doc.status_code, 400)
		self.assertIn("documento_comprobatorio", missing_doc.data)

		# Spoofed PDF must be rejected
		spoofed = SimpleUploadedFile("oficio.pdf", b"NOT-A-PDF", content_type="application/pdf")
		spoof_res = self.client.post(
			"/backend/solicitacoes-gestor/",
			{
				"nome": "Maria Silva",
				"email": "maria@prefeitura.mg.gov.br",
				"telefone": "(35) 99999-0000",
				"cargo": "Diretora de Turismo",
				"tipoVinculo": "cidade",
				"cidadeNome": "Poços de Caldas",
				"documento_comprobatorio": spoofed,
			},
			format="multipart",
		)
		self.assertEqual(spoof_res.status_code, 400)

		# Valid PDF document succeeds and sends branded HTML + plaintext email with attachment
		valid_pdf = SimpleUploadedFile(
			"portaria_nomeacao.pdf",
			b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n",
			content_type="application/pdf",
		)
		res = self.client.post(
			"/backend/solicitacoes-gestor/",
			{
				"nome": "Maria Silva",
				"email": "maria@prefeitura.mg.gov.br",
				"telefone": "(35) 99999-0000",
				"cargo": "Diretora de Turismo",
				"orgao": "Secretaria de Turismo",
				"tipoVinculo": "cidade",
				"cidadeNome": "Poços de Caldas",
				"usernameSugerido": "maria.pocos",
				"modulos": '["eventos", "noticias"]',
				"justificativa": "Cadastro de agenda municipal.",
				"protocolo": "SOL-2026-TEST1",
				"documento_comprobatorio": valid_pdf,
			},
			format="multipart",
		)
		self.assertEqual(res.status_code, 201)
		self.assertTrue(res.data["email_enviado"])
		self.assertEqual(res.data["destinatario"], "observatoriodoturismomg@gmail.com")
		self.assertEqual(len(mail.outbox), 1)
		sent = mail.outbox[0]
		self.assertEqual(sent.to, ["observatoriodoturismomg@gmail.com"])
		self.assertEqual(sent.reply_to, ["maria@prefeitura.mg.gov.br"])
		self.assertIn("SOL-2026-TEST1", sent.subject)
		self.assertIn("Maria Silva", sent.body)
		self.assertIn("Poços de Caldas", sent.body)
		self.assertEqual(len(sent.attachments), 1)

	def test_flexible_pagination_supports_10_for_carousels_and_20_for_lists(self):
		now = timezone.now()
		Evento.objects.bulk_create(
			[
				Evento(
					name=f"Evento {i}",
					slug=f"evento-{i}",
					cidade=self.city,
					start_date=now + timedelta(days=i),
				)
				for i in range(25)
			]
		)
		default_res = self.client.get("/backend/eventos/")
		self.assertEqual(default_res.status_code, 200)
		self.assertEqual(default_res.data["count"], 25)
		self.assertEqual(len(default_res.data["results"]), 20)

		carousel_res = self.client.get("/backend/eventos/?page_size=10")
		self.assertEqual(carousel_res.status_code, 200)
		self.assertEqual(len(carousel_res.data["results"]), 10)
