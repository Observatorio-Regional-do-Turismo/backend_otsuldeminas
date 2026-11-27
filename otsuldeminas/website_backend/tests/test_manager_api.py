from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django_celery_beat.models import PeriodicTask
from rest_framework.test import APIClient

from website_backend.models import (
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
from website_backend.serializers import CidadeSerializer, IGRSerializer, NoticiaSerializer


class ManagerApiTests(TestCase):
	def setUp(self):
		self.state = Estado.objects.create(name="Minas Gerais", slug="minas-gerais", abbreviation="MG")
		self.igr = IGR.objects.create(name="Circuito das Águas", slug="circuito-das-aguas")
		self.city = Cidade.objects.create(
			name="Caxambu",
			slug="caxambu",
			state=self.state,
		)
		self.city.igrs.add(self.igr)
		self.other_city = Cidade.objects.create(
			name="Poços de Caldas",
			slug="pocos-de-caldas",
			state=self.state,
		)
		user_model = get_user_model()
		self.city_manager = user_model.objects.create_user(
			username="city-manager",
			password="A-different-and-strong-password-583!",
		)
		GestorCidade.objects.create(user=self.city_manager, cidade=self.city)
		self.igr_manager = user_model.objects.create_user(
			username="igr-manager",
			password="Another-different-and-strong-password-638!",
		)
		GestorIGR.objects.create(user=self.igr_manager, igr=self.igr)
		self.client = APIClient()

	def test_manager_api_rejects_anonymous_requests(self):
		response = self.client.get("/backend/gestao/cidades/")

		self.assertIn(response.status_code, (401, 403))

	def test_city_manager_only_sees_assigned_city_and_news(self):
		own_news = Noticia.objects.create(
			title="Notícia da cidade",
			slug="noticia-da-cidade",
			cidade=self.city,
		)
		foreign_news = Noticia.objects.create(
			title="Notícia externa",
			slug="noticia-externa",
			cidade=self.other_city,
		)
		self.client.force_authenticate(self.city_manager)

		city_response = self.client.get("/backend/gestao/cidades/")
		foreign_city_response = self.client.get(f"/backend/gestao/cidades/{self.other_city.pk}/")
		news_response = self.client.get("/backend/gestao/noticias/")

		self.assertEqual(city_response.data["count"], 1)
		self.assertEqual(city_response.data["results"][0]["id"], self.city.pk)
		self.assertEqual(foreign_city_response.status_code, 404)
		news_ids = {item["id"] for item in news_response.data["results"]}
		self.assertEqual(news_ids, {own_news.pk})
		self.assertNotIn(foreign_news.pk, news_ids)

	def test_city_manager_cannot_create_news_for_another_city(self):
		self.client.force_authenticate(self.city_manager)

		response = self.client.post(
			"/backend/gestao/noticias/",
			{
				"title": "Tentativa de acesso cruzado",
				"slug": "tentativa-acesso-cruzado",
				"cidade": self.other_city.pk,
				"published_at": "2026-10-08T16:00:00-03:00",
			},
			format="json",
		)

		self.assertEqual(response.status_code, 400)
		self.assertFalse(Noticia.objects.filter(slug="tentativa-acesso-cruzado").exists())

	def test_igr_manager_can_only_edit_igr_news_and_rich_text_is_sanitized(self):
		self.client.force_authenticate(self.igr_manager)

		response = self.client.post(
			"/backend/gestao/noticias/",
			{
				"title": "Notícia da IGR",
				"slug": "noticia-da-igr",
				"content": '<p onclick="alert(1)">Conteúdo <strong>formatado</strong></p><script>alert(1)</script>',
				"published_at": "2026-10-08T16:00:00-03:00",
			},
			format="json",
		)

		self.assertEqual(response.status_code, 201)
		noticia = Noticia.objects.get(slug="noticia-da-igr")
		self.assertEqual(noticia.igr, self.igr)
		self.assertIsNone(noticia.cidade)
		self.assertNotIn("script", noticia.content)
		self.assertNotIn("onclick", noticia.content)
		self.assertIn("<strong>", noticia.content)
		foreign_news = Noticia.objects.create(
			title="Notícia de outra cidade",
			slug="noticia-outra-cidade",
			cidade=self.other_city,
		)
		denied_update = self.client.patch(
			f"/backend/gestao/noticias/{foreign_news.pk}/",
			{"title": "Alteração não permitida"},
			format="json",
		)
		self.assertEqual(denied_update.status_code, 404)
		foreign_news.refresh_from_db()
		self.assertEqual(foreign_news.title, "Notícia de outra cidade")

	def test_public_serializers_sanitize_rich_text_before_returning_html(self):
		self.city.description = '<p onclick="alert(1)">Cidade</p><script>alert(1)</script>'
		self.city.save()
		self.igr.description = "<p>IGR</p><script>alert(1)</script>"
		self.igr.save()
		noticia = Noticia.objects.create(
			title="Conteúdo inseguro",
			slug="conteudo-inseguro",
			content='<p>Notícia</p><img src=x onerror="alert(1)">',
		)

		city_description = CidadeSerializer(self.city).data["description"]
		igr_description = IGRSerializer(self.igr).data["description"]
		news_content = NoticiaSerializer(noticia).data["content"]
		self.client.force_authenticate(self.city_manager)
		manager_city_description = self.client.get(f"/backend/gestao/cidades/{self.city.pk}/").data["description"]

		self.assertNotIn("onclick", city_description)
		self.assertNotIn("script", city_description)
		self.assertNotIn("script", igr_description)
		self.assertNotIn("onerror", news_content)
		self.assertNotIn("onclick", manager_city_description)
		self.assertNotIn("script", manager_city_description)

	def test_manager_login_requires_a_csrf_token_and_valid_manager(self):
		csrf_client = APIClient(enforce_csrf_checks=True)
		csrf_response = csrf_client.get("/backend/auth/csrf/")
		token = csrf_response.json()["csrfToken"]
		rejected_without_csrf = csrf_client.post(
			"/backend/auth/login/",
			{"username": "city-manager", "password": "A-different-and-strong-password-583!"},
			format="json",
		)
		response = csrf_client.post(
			"/backend/auth/login/",
			{"username": "city-manager", "password": "A-different-and-strong-password-583!"},
			format="json",
			HTTP_X_CSRFTOKEN=token,
			HTTP_ORIGIN="http://localhost:3000",
		)

		self.assertEqual(rejected_without_csrf.status_code, 403)
		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.json()["scopes"][0]["type"], "cidade")
		self.assertIn("sessionid", csrf_client.cookies)
		rejected_state_change = csrf_client.post(
			"/backend/gestao/noticias/",
			{
				"title": "Sem CSRF",
				"slug": "sem-csrf",
				"published_at": "2026-10-08T16:00:00-03:00",
			},
			format="json",
		)
		self.assertEqual(rejected_state_change.status_code, 403)

	def test_manager_entities_cannot_be_created_or_deleted_from_the_portal(self):
		self.client.force_authenticate(self.city_manager)

		create_response = self.client.post("/backend/gestao/cidades/", {}, format="json")
		delete_response = self.client.delete(f"/backend/gestao/cidades/{self.city.pk}/")

		self.assertEqual(create_response.status_code, 405)
		self.assertEqual(delete_response.status_code, 405)

	def test_city_and_igr_managers_can_manage_eventos_pontos_and_locais_within_scope(self):
		self.client.force_authenticate(self.city_manager)

		evento_res = self.client.post(
			"/backend/gestao/eventos/",
			{
				"name": "Festival de Café",
				"start_date": "2026-11-25T10:00:00-03:00",
				"end_date": "2026-11-27T20:00:00-03:00",
				"is_featured": True,
				"popularity": 80,
			},
			format="json",
		)
		self.assertEqual(evento_res.status_code, 201)
		self.assertEqual(evento_res.data["cidade"], self.city.pk)
		self.assertEqual(evento_res.data["slug"], "festival-de-cafe")

		ponto_res = self.client.post(
			"/backend/gestao/pontos-turisticos/",
			{
				"name": "Fonte Termal",
				"category": "Parques",
				"is_featured": True,
				"popularity": 75,
				"description": "<p>Área histórica</p>",
			},
			format="json",
		)
		self.assertEqual(ponto_res.status_code, 201)
		self.assertEqual(ponto_res.data["cidade"], self.city.pk)

		local_res = self.client.post(
			"/backend/gestao/locais/",
			{
				"nome": "Restaurante Minas Gerais",
				"categoria": "Alimentação",
				"endereco": "Rua Central, 100",
				"latitude": "-21.977500",
				"longitude": "-44.933100",
			},
			format="json",
		)
		self.assertEqual(local_res.status_code, 201)
		self.assertEqual(local_res.data["cidade"], self.city.pk)

		denied_ponto = self.client.post(
			"/backend/gestao/pontos-turisticos/",
			{"name": "Invasão", "cidade": self.other_city.pk},
			format="json",
		)
		self.assertEqual(denied_ponto.status_code, 400)

		self.client.force_authenticate(self.igr_manager)
		igr_local_res = self.client.post(
			"/backend/gestao/locais/",
			{
				"nome": "Pousada da IGR",
				"categoria": "Hospedagem",
				"cidade": self.city.pk,
				"latitude": "-21.978000",
				"longitude": "-44.934000",
			},
			format="json",
		)
		self.assertEqual(igr_local_res.status_code, 201)
		self.assertEqual(EstabelecimentoGeo.objects.filter(cidade=self.city).count(), 2)
		self.assertEqual(Evento.objects.filter(cidade=self.city).count(), 1)
		self.assertEqual(PontoTuristico.objects.filter(cidade=self.city).count(), 1)

	def test_manager_can_upload_and_toggle_cover_images(self):
		self.client.force_authenticate(self.city_manager)
		gif_bytes = (
			b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!"
			b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
		)
		first = self.client.post(
			"/backend/gestao/imagens/",
			{
				"target_type": "cidade",
				"target_id": self.city.pk,
				"image": SimpleUploadedFile("foto1.gif", gif_bytes, content_type="image/gif"),
				"alt_text": "Foto 1",
				"is_cover": True,
			},
			format="multipart",
		)
		second = self.client.post(
			"/backend/gestao/imagens/",
			{
				"target_type": "cidade",
				"target_id": self.city.pk,
				"image": SimpleUploadedFile("foto2.gif", gif_bytes, content_type="image/gif"),
				"alt_text": "Foto 2",
				"is_cover": True,
			},
			format="multipart",
		)
		self.assertEqual(first.status_code, 201)
		self.assertEqual(second.status_code, 201)
		self.assertEqual(self.city.image_relations.count(), 2)
		self.assertEqual(self.city.image_relations.filter(is_cover=True).count(), 1)
		self.assertTrue(Imagem.objects.get(pk=second.data["id"]).is_cover)

		denied_upload = self.client.post(
			"/backend/gestao/imagens/",
			{
				"target_type": "cidade",
				"target_id": self.other_city.pk,
				"image": SimpleUploadedFile("foto3.gif", gif_bytes, content_type="image/gif"),
			},
			format="multipart",
		)
		self.assertEqual(denied_upload.status_code, 400)

		svg_upload = self.client.post(
			"/backend/gestao/imagens/",
			{
				"target_type": "cidade",
				"target_id": self.city.pk,
				"image": SimpleUploadedFile("xss.svg", b'<svg onload="alert(1)"></svg>', content_type="image/svg+xml"),
			},
			format="multipart",
		)
		self.assertEqual(svg_upload.status_code, 400)

	def test_superuser_admin_gestores_management_and_password_reset(self):
		user_model = get_user_model()
		superuser = user_model.objects.create_superuser(
			username="coordenador-master",
			email="coord@observatorio.local",
			password="Superuser-Strong-Password-999!",
		)

		# Gestores comuns não podem acessar a listagem administrativa (BFLA)
		self.client.force_authenticate(self.city_manager)
		forbidden_res = self.client.get("/backend/gestao/admin-gestores/")
		self.assertEqual(forbidden_res.status_code, 403)

		self.client.force_authenticate(superuser)
		list_res = self.client.get("/backend/gestao/admin-gestores/")
		self.assertEqual(list_res.status_code, 200)
		returned_usernames = {item["username"] for item in list_res.data["results"]}
		self.assertEqual(returned_usernames, {"city-manager", "igr-manager"})
		self.assertNotIn("password", list_res.data["results"][0])

		# Criar novo gestor de cidade
		create_res = self.client.post(
			"/backend/gestao/admin-gestores/",
			{
				"username": "novo-gestor",
				"email": "novo@cidade.mg.gov.br",
				"first_name": "Novo",
				"last_name": "Gestor",
				"cidade": self.other_city.pk,
				"password": "Strong-Initial-Password-741!",
			},
			format="json",
		)
		self.assertEqual(create_res.status_code, 201)
		self.assertEqual(create_res.data["cidade_name"], "Poços de Caldas")
		new_id = create_res.data["id"]

		# Alterar senha sem visualizar a atual + rejeitar senhas fracas
		weak_reset = self.client.post(
			f"/backend/gestao/admin-gestores/{new_id}/alterar-senha/",
			{"new_password": "123", "confirm_password": "123"},
			format="json",
		)
		self.assertEqual(weak_reset.status_code, 400)

		ok_reset = self.client.post(
			f"/backend/gestao/admin-gestores/{new_id}/alterar-senha/",
			{
				"new_password": "Updated-Strong-Password-852!",
				"confirm_password": "Updated-Strong-Password-852!",
			},
			format="json",
		)
		self.assertEqual(ok_reset.status_code, 200)
		self.assertNotIn("password", ok_reset.data)

		updated_user = user_model.objects.get(pk=new_id)
		self.assertFalse(updated_user.check_password("Strong-Initial-Password-741!"))
		self.assertTrue(updated_user.check_password("Updated-Strong-Password-852!"))

	def test_manager_login_rate_limiting_blocks_excessive_failed_attempts(self):
		cache.clear()
		csrf_client = APIClient(enforce_csrf_checks=True)
		token = csrf_client.get("/backend/auth/csrf/").json()["csrfToken"]
		for _ in range(10):
			res = csrf_client.post(
				"/backend/auth/login/",
				{"username": "city-manager", "password": "wrong-password-123"},
				format="json",
				HTTP_X_CSRFTOKEN=token,
			)
			self.assertEqual(res.status_code, 401)

		throttled = csrf_client.post(
			"/backend/auth/login/",
			{"username": "city-manager", "password": "wrong-password-123"},
			format="json",
			HTTP_X_CSRFTOKEN=token,
		)
		self.assertEqual(throttled.status_code, 429)
		cache.clear()

	def test_igr_manager_can_attach_detach_multi_igr_cities_but_never_edit_city(self):
		second_igr = IGR.objects.create(name="Terras Altas da Mantiqueira", slug="terras-altas")
		user_model = get_user_model()
		second_igr_manager = user_model.objects.create_user(
			username="igr2-manager",
			password="Second-IGR-Password-456!",
		)
		GestorIGR.objects.create(user=second_igr_manager, igr=second_igr)

		self.client.force_authenticate(self.igr_manager)
		avail_res = self.client.get("/backend/gestao/igrs/cidades-disponiveis/")
		self.assertEqual(avail_res.status_code, 200)

		# Anexa other_city à IGR 1
		attach1 = self.client.post(
			f"/backend/gestao/igrs/{self.igr.pk}/vincular-cidade/",
			{"cidade_id": self.other_city.pk},
			format="json",
		)
		self.assertEqual(attach1.status_code, 200)
		self.assertTrue(self.other_city.igrs.filter(pk=self.igr.pk).exists())

		# Outra IGR também pode anexar a mesma cidade (múltiplas IGRs permitidas)
		self.client.force_authenticate(second_igr_manager)
		attach2 = self.client.post(
			f"/backend/gestao/igrs/{second_igr.pk}/vincular-cidade/",
			{"cidade_id": self.other_city.pk},
			format="json",
		)
		self.assertEqual(attach2.status_code, 200)
		self.assertEqual(self.other_city.igrs.count(), 2)

		# Gestor de IGR NÃO pode editar dados da cidade nem imagens da cidade
		self.client.force_authenticate(self.igr_manager)
		edit_city_res = self.client.patch(
			f"/backend/gestao/cidades/{self.city.pk}/",
			{"name": "Caxambu Hackeada"},
			format="json",
		)
		self.assertEqual(edit_city_res.status_code, 403)
		self.city.refresh_from_db()
		self.assertEqual(self.city.name, "Caxambu")

		gif_bytes = (
			b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!"
			b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
		)
		city_img_res = self.client.post(
			"/backend/gestao/imagens/",
			{
				"target_type": "cidade",
				"target_id": self.city.pk,
				"image": SimpleUploadedFile("foto.gif", gif_bytes, content_type="image/gif"),
			},
			format="multipart",
		)
		self.assertEqual(city_img_res.status_code, 400)

		# Gestor de IGR pode desvincular cidade da sua IGR sem afetar outras IGRs
		detach_res = self.client.post(
			f"/backend/gestao/igrs/{self.igr.pk}/desvincular-cidade/",
			{"cidade_id": self.other_city.pk},
			format="json",
		)
		self.assertEqual(detach_res.status_code, 200)
		self.assertFalse(self.other_city.igrs.filter(pk=self.igr.pk).exists())
		self.assertTrue(self.other_city.igrs.filter(pk=second_igr.pk).exists())

		# Gestor de cidade continua editando sua cidade normalmente
		self.client.force_authenticate(self.city_manager)
		city_ok = self.client.patch(
			f"/backend/gestao/cidades/{self.city.pk}/",
			{"description": "<p>Descrição atualizada pelo gestor municipal</p>"},
			format="json",
		)
		self.assertEqual(city_ok.status_code, 200)

	def test_city_manager_can_attach_detach_igrs_but_never_edit_igr(self):
		second_igr = IGR.objects.create(name="Caminhos do Sul de Minas", slug="caminhos-do-sul")
		self.client.force_authenticate(self.city_manager)

		avail_res = self.client.get("/backend/gestao/cidades/igrs-disponiveis/")
		self.assertEqual(avail_res.status_code, 200)
		self.assertGreaterEqual(len(avail_res.data), 2)

		attach_res = self.client.post(
			f"/backend/gestao/cidades/{self.city.pk}/vincular-igr/",
			{"igr_id": second_igr.pk},
			format="json",
		)
		self.assertEqual(attach_res.status_code, 200)
		self.assertEqual(self.city.igrs.count(), 2)

		# Gestor de cidade NÃO pode editar a IGR nem imagens da IGR
		edit_igr_res = self.client.patch(
			f"/backend/gestao/igrs/{self.igr.pk}/",
			{"name": "IGR Alterada Indevidamente"},
			format="json",
		)
		self.assertEqual(edit_igr_res.status_code, 404)
		self.igr.refresh_from_db()
		self.assertEqual(self.igr.name, "Circuito das Águas")

		gif_bytes = (
			b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!"
			b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
		)
		igr_img_res = self.client.post(
			"/backend/gestao/imagens/",
			{
				"target_type": "igr",
				"target_id": self.igr.pk,
				"image": SimpleUploadedFile("igr.gif", gif_bytes, content_type="image/gif"),
			},
			format="multipart",
		)
		self.assertEqual(igr_img_res.status_code, 400)

		detach_res = self.client.post(
			f"/backend/gestao/cidades/{self.city.pk}/desvincular-igr/",
			{"igr_id": second_igr.pk},
			format="json",
		)
		self.assertEqual(detach_res.status_code, 200)
		self.assertEqual(list(self.city.igrs.values_list("pk", flat=True)), [self.igr.pk])

		# Gestor de IGR continua editando sua IGR normalmente
		self.client.force_authenticate(self.igr_manager)
		igr_ok = self.client.patch(
			f"/backend/gestao/igrs/{self.igr.pk}/",
			{"description": "<p>Descrição oficial da IGR</p>"},
			format="json",
		)
		self.assertEqual(igr_ok.status_code, 200)

	def test_superuser_can_create_cidades_and_igrs_while_managers_are_forbidden(self):
		user_model = get_user_model()
		superuser = user_model.objects.create_superuser(
			username="master-admin-ent",
			email="master@observatorio.local",
			password="Superuser-Strong-Password-999!",
		)

		self.client.force_authenticate(self.city_manager)
		self.assertEqual(self.client.post("/backend/gestao/admin-igrs/", {"name": "X"}, format="json").status_code, 403)
		self.assertEqual(
			self.client.post(
				"/backend/gestao/admin-cidades/",
				{"name": "X", "state": self.state.pk},
				format="json",
			).status_code,
			403,
		)

		self.client.force_authenticate(superuser)
		igr_res = self.client.post(
			"/backend/gestao/admin-igrs/",
			{"name": "Serras Verdes", "description": "<p>Nova IGR</p>"},
			format="json",
		)
		self.assertEqual(igr_res.status_code, 201)
		new_igr_id = igr_res.data["id"]

		city_res = self.client.post(
			"/backend/gestao/admin-cidades/",
			{
				"name": "São Lourenço",
				"state": self.state.pk,
				"ibge_code": "3163706",
				"igrs": [self.igr.pk, new_igr_id],
				"latitude": "-22.116500",
				"longitude": "-45.054200",
			},
			format="json",
		)
		self.assertEqual(city_res.status_code, 201)
		self.assertEqual(city_res.data["slug"], "sao-lourenco")
		self.assertEqual(len(city_res.data["igrs_info"]), 2)

		public_res = self.client.get(f"/backend/cidades/{city_res.data['id']}/")
		self.assertEqual(public_res.status_code, 200)
		self.assertEqual(set(public_res.data["igr_ids"]), {self.igr.pk, new_igr_id})

	def test_superuser_can_schedule_and_trigger_etl_tasks_while_managers_are_forbidden(self):
		user_model = get_user_model()
		superuser = user_model.objects.create_superuser(
			username="master-admin-tasks",
			email="tasks@observatorio.local",
			password="Superuser-Strong-Password-999!",
		)

		self.client.force_authenticate(self.igr_manager)
		self.assertEqual(self.client.get("/backend/gestao/admin-tasks/").status_code, 403)

		self.client.force_authenticate(superuser)
		list_res = self.client.get("/backend/gestao/admin-tasks/")
		self.assertEqual(list_res.status_code, 200)
		self.assertEqual(len(list_res.data), 13)
		rais_task = next(item for item in list_res.data if item["name"] == "collect-rais-annually")
		self.assertEqual(rais_task["task"], "etl.tasks.task_coletar_arquivos_rais")

		ibge_task = next(item for item in list_res.data if item["name"] == "collect-ibge-city-indicators-monthly")
		cron_patch = self.client.patch(
			f"/backend/gestao/admin-tasks/{ibge_task['id']}/",
			{
				"enabled": True,
				"schedule_type": "crontab",
				"crontab": {
					"minute": "30",
					"hour": "6",
					"day_of_month": "15",
					"month_of_year": "*",
					"day_of_week": "*",
				},
			},
			format="json",
		)
		self.assertEqual(cron_patch.status_code, 200)
		self.assertEqual(cron_patch.data["crontab"]["hour"], "6")

		clocked_patch = self.client.patch(
			f"/backend/gestao/admin-tasks/{ibge_task['id']}/",
			{
				"schedule_type": "clocked",
				"clocked": {"clocked_time": "2026-12-01T08:00:00-03:00"},
			},
			format="json",
		)
		self.assertEqual(clocked_patch.status_code, 200)
		self.assertEqual(clocked_patch.data["schedule_type"], "clocked")
		self.assertTrue(clocked_patch.data["one_off"])
		self.assertTrue(PeriodicTask.objects.get(pk=ibge_task["id"]).one_off)

		with patch("website_backend.manager_views.celery_app.send_task") as mock_send:
			mock_send.return_value = MagicMock(id="mock-celery-task-id")
			run_res = self.client.post(
				f"/backend/gestao/admin-tasks/{ibge_task['id']}/executar/",
				{"cidade_id": self.city.pk},
				format="json",
			)
			self.assertEqual(run_res.status_code, 202)
			self.assertEqual(run_res.data["task_id"], "mock-celery-task-id")
			mock_send.assert_called_once_with(
				"etl.tasks.task_coletar_indicadores_ibge",
				kwargs={"cidade_id": self.city.pk},
			)

		logs_res = self.client.get("/backend/gestao/admin-tasks/logs/")
		self.assertEqual(logs_res.status_code, 200)
		self.assertIn("operacoes", logs_res.data)
		self.assertIn("task_results", logs_res.data)

	def test_superuser_and_manager_can_upload_images_for_all_entities_including_restaurants(self):
		gif_bytes = (
			b"GIF87a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!"
			b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
		)
		user_model = get_user_model()
		superuser = user_model.objects.create_superuser(
			username="master-images",
			email="images@observatorio.local",
			password="Superuser-Strong-Password-999!",
		)
		local = EstabelecimentoGeo.objects.create(
			nome="Restaurante Mineiro",
			categoria="Alimentação",
			cidade=self.city,
			latitude=-21.96,
			longitude=-44.93,
		)
		foreign_local = EstabelecimentoGeo.objects.create(
			nome="Restaurante Externo",
			categoria="Alimentação",
			cidade=self.other_city,
			latitude=-21.78,
			longitude=-46.56,
		)

		# City manager can upload image to own city's restaurant, but NOT another city's restaurant
		self.client.force_authenticate(self.city_manager)
		ok_local_img = self.client.post(
			"/backend/gestao/imagens/",
			{
				"target_type": "local",
				"target_id": local.pk,
				"image": SimpleUploadedFile("rest.gif", gif_bytes, content_type="image/gif"),
				"is_cover": "true",
			},
			format="multipart",
		)
		self.assertEqual(ok_local_img.status_code, 201)

		denied_local_img = self.client.post(
			"/backend/gestao/imagens/",
			{
				"target_type": "local",
				"target_id": foreign_local.pk,
				"image": SimpleUploadedFile("rest2.gif", gif_bytes, content_type="image/gif"),
			},
			format="multipart",
		)
		self.assertEqual(denied_local_img.status_code, 400)

		# Public /backend/locais/ exposes dynamic uploaded image
		public_locais = self.client.get(f"/backend/locais/{local.pk}/")
		self.assertEqual(public_locais.status_code, 200)
		self.assertEqual(len(public_locais.data["imagens"]), 1)

		# Superuser can upload images to ANY entity (IGR, foreign restaurant, etc.)
		self.client.force_authenticate(superuser)
		for target_type, target_id in [("igr", self.igr.pk), ("local", foreign_local.pk), ("cidade", self.other_city.pk)]:
			upload_res = self.client.post(
				"/backend/gestao/imagens/",
				{
					"target_type": target_type,
					"target_id": target_id,
					"image": SimpleUploadedFile(f"{target_type}.gif", gif_bytes, content_type="image/gif"),
					"is_cover": "true",
				},
				format="multipart",
			)
			self.assertEqual(upload_res.status_code, 201)

		self.assertEqual(self.igr.image_relations.count(), 1)
		self.assertEqual(foreign_local.image_relations.count(), 1)
		self.assertEqual(self.other_city.image_relations.count(), 1)

	@override_settings(
		EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
		DEFAULT_FROM_EMAIL="noreply@observatorio.local",
		CONTACT_NOTIFICATION_EMAIL="coord@observatorio.local",
		FRONTEND_URL="https://portal.observatorio.local",
	)
	def test_superuser_can_review_edit_approve_and_deny_credential_requests_with_email(self):
		mail.outbox.clear()
		user_model = get_user_model()
		superuser = user_model.objects.create_superuser(
			username="master-solicitacoes",
			email="coord@observatorio.local",
			password="Superuser-Strong-Password-999!",
		)
		pdf_file = SimpleUploadedFile(
			"oficio_prefeitura.pdf",
			b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n",
			content_type="application/pdf",
		)
		sol = SolicitacaoGestor.objects.create(
			protocolo="SOL-2026-APP01",
			nome="Carlos Almeida",
			email="carlos@caxambu.mg.gov.br",
			telefone="(35) 99999-1111",
			cargo="Secretário de Turismo",
			orgao="Prefeitura de Caxambu",
			tipo_vinculo=SolicitacaoGestor.TipoVinculo.CIDADE,
			cidade_nome="Caxambu",
			username_sugerido="carlos.caxambu",
			email_cadastro="carlos.login@caxambu.mg.gov.br",
			documento_comprobatorio=pdf_file,
		)

		# Regular manager cannot list or download document
		self.client.force_authenticate(self.city_manager)
		self.assertEqual(self.client.get("/backend/gestao/admin-solicitacoes/").status_code, 403)
		self.assertEqual(self.client.get(f"/backend/gestao/admin-solicitacoes/{sol.pk}/documento/").status_code, 403)

		# Superuser lists, downloads document, edits details, and approves
		self.client.force_authenticate(superuser)
		list_res = self.client.get("/backend/gestao/admin-solicitacoes/")
		self.assertEqual(list_res.status_code, 200)
		self.assertEqual(list_res.data["summary"]["pendente"], 1)

		doc_res = self.client.get(f"/backend/gestao/admin-solicitacoes/{sol.pk}/documento/")
		self.assertEqual(doc_res.status_code, 200)
		self.assertEqual(doc_res["X-Content-Type-Options"], "nosniff")
		doc_res.close()

		approve_res = self.client.post(
			f"/backend/gestao/admin-solicitacoes/{sol.pk}/aprovar/",
			{
				"username": "gestor_caxambu_novo",
				"password": "Nova-Senha-Segura-2026!",
				"email": "carlos.login@caxambu.mg.gov.br",
				"first_name": "Carlos",
				"last_name": "Almeida",
				"cidade": self.city.pk,
				"igr": None,
				"is_staff": False,
				"observacao_analise": "Ofício conferido e validado.",
			},
			format="json",
		)
		self.assertEqual(approve_res.status_code, 200)
		self.assertTrue(approve_res.data["email_enviado"])
		sol.refresh_from_db()
		self.assertEqual(sol.status, SolicitacaoGestor.Status.APROVADA)
		self.assertIsNotNone(sol.usuario_criado)
		self.assertEqual(sol.usuario_criado.username, "gestor_caxambu_novo")
		self.assertTrue(sol.usuario_criado.check_password("Nova-Senha-Segura-2026!"))
		self.assertTrue(GestorCidade.objects.filter(user=sol.usuario_criado, cidade=self.city).exists())

		self.assertEqual(len(mail.outbox), 1)
		approved_mail = mail.outbox[0]
		self.assertEqual(approved_mail.to, ["carlos.login@caxambu.mg.gov.br"])
		self.assertIn("gestor_caxambu_novo", approved_mail.body)
		self.assertIn("Nova-Senha-Segura-2026!", approved_mail.body)
		self.assertIn("https://portal.observatorio.local/acesso", approved_mail.body)
		self.assertIn("TUTORIAL", approved_mail.body.upper())

		# Deny another request
		sol2 = SolicitacaoGestor.objects.create(
			protocolo="SOL-2026-DEN01",
			nome="Teste Recusa",
			email="recusa@exemplo.com",
			telefone="(35) 98888-0000",
			cargo="Assessora",
			tipo_vinculo=SolicitacaoGestor.TipoVinculo.IGR,
			igr_nome="Circuito das Águas",
		)
		deny_res = self.client.post(
			f"/backend/gestao/admin-solicitacoes/{sol2.pk}/recusar/",
			{"observacao_analise": "Documento ilegível.", "notificar_solicitante": True},
			format="json",
		)
		self.assertEqual(deny_res.status_code, 200)
		self.assertTrue(deny_res.data["email_enviado"])
		sol2.refresh_from_db()
		self.assertEqual(sol2.status, SolicitacaoGestor.Status.RECUSADA)
		self.assertEqual(len(mail.outbox), 2)
		self.assertIn("Documento ilegível.", mail.outbox[1].body)
