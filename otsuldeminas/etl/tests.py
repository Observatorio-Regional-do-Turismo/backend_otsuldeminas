from django.test import TestCase

from etl.services.ibge import INDICATORS, collect_city_indicators, extract_numeric_value
from website_backend.models import Cidade, CidadeData, Estado


class _FakeResponse:
	def __init__(self, payload, status_code=200):
		self._payload = payload
		self.status_code = status_code

	def raise_for_status(self):
		if self.status_code >= 400:
			raise RuntimeError(f"HTTP {self.status_code}")

	def json(self):
		return self._payload


class IbgeServiceTests(TestCase):
	def test_extract_numeric_value_skips_suppression_markers_and_handles_decimals(self):
		payload = [{"resultados": [{"series": [{"serie": {"2021": "299.37", "2022": "-"}}]}]}]
		self.assertEqual(extract_numeric_value(payload, cast_type=float), 299.37)
		self.assertEqual(extract_numeric_value(payload, cast_type=int), 299)

	def test_collect_city_indicators_saves_expanded_metrics_and_computes_pib_per_capita(self):
		estado = Estado.objects.create(name="Minas Gerais", slug="minas-gerais", abbreviation="MG")
		cidade = Cidade.objects.create(name="Poços de Caldas", slug="pocos-de-caldas", state=estado, ibge_code="3151800")

		mock_values = {
			"4714/periodos/-1/variaveis/93": "163742",
			"4714/periodos/-1/variaveis/6318": "547.3",
			"4714/periodos/-1/variaveis/614": "299.37",
			"6579/periodos/-1/variaveis/9324": "173100",
			"5938/periodos/-1/variaveis/37": "10732908",
			"5938/periodos/-1/variaveis/6575": "5840120",
			"9543/periodos/-1/variaveis/2513": "97.4",
			"9528/periodos/-1/variaveis/706": "594",
			"9528/periodos/-1/variaveis/707": "57428",
			"9528/periodos/-1/variaveis/708": "47661",
			"1685/periodos/-1/variaveis/1606": "2.4",
		}

		def fake_get(url, timeout=30):
			for key, val in mock_values.items():
				if key in url:
					return _FakeResponse([{"resultados": [{"series": [{"serie": {"2024": val}}]}]}])
			return _FakeResponse([], status_code=404)

		collect_city_indicators(cidade, request_get=fake_get)
		data = CidadeData.objects.get(cidade=cidade)
		self.assertEqual(data.populacao, 163742)
		self.assertEqual(data.populacao_estimada, 173100)
		self.assertEqual(data.pib, 10732908)
		self.assertEqual(data.pib_per_capta, round((10732908 * 1000) / 163742))
		self.assertEqual(data.vab_servicos, 5840120)
		self.assertEqual(data.area_territorial, 547.3)
		self.assertEqual(data.densidade_demografica, 299.37)
		self.assertEqual(data.taxa_escolarizacao, 97.4)
		self.assertEqual(data.salario_medio_mensal, 2.4)
		self.assertEqual(data.pessoal_ocupado, 57428)
		self.assertIn("empresas_atuantes", INDICATORS)
