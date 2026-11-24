from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode

import requests

from website_backend.models import Cidade, CidadeData

logger = logging.getLogger(__name__)

IBGE_API_URL = "https://servicodados.ibge.gov.br/api/v3/agregados"
NON_NUMERIC_MARKERS = {"", "-", "...", "..", "X", "x"}

INDICATORS: dict[str, dict[str, Any] | None] = {
	# Censo Demográfico 2022 (Agregado 4714)
	"populacao": {"aggregate": 4714, "variable": 93, "cast": int},
	"area_territorial": {"aggregate": 4714, "variable": 6318, "cast": float},
	"densidade_demografica": {"aggregate": 4714, "variable": 614, "cast": float},
	# Estimativas de População (Agregado 6579)
	"populacao_estimada": {"aggregate": 6579, "variable": 9324, "cast": int},
	# PIB dos Municípios (Agregado 5938 — valores em Mil Reais)
	"pib": {"aggregate": 5938, "variable": 37, "cast": int},
	"vab_servicos": {"aggregate": 5938, "variable": 6575, "cast": int},
	# Taxa de alfabetização 15+ anos (Censo 2022 - Agregado 9543)
	"taxa_escolarizacao": {"aggregate": 9543, "variable": 2513, "cast": float},
	# CEMPRE — Unidades locais e pessoal ocupado por CNAE 2.0 (Agregado 9528)
	"hospedagens": {"aggregate": 9528, "variable": 706, "classificacao": "12762[117544]", "cast": int},
	"restaurantes": {"aggregate": 9528, "variable": 706, "classificacao": "12762[117549]", "cast": int},
	"unidades_cultura_lazer": {"aggregate": 9528, "variable": 706, "classificacao": "12762[117838]", "cast": int},
	"empresas_atuantes": {"aggregate": 9528, "variable": 706, "classificacao": "12762[117897]", "cast": int},
	"pessoal_ocupado": {"aggregate": 9528, "variable": 707, "classificacao": "12762[117897]", "cast": int},
	"pessoal_assalariado": {"aggregate": 9528, "variable": 708, "classificacao": "12762[117897]", "cast": int},
	# CEMPRE histórico — Salário médio mensal em salários mínimos (Agregado 1685)
	"salario_medio_mensal": {"aggregate": 1685, "variable": 1606, "cast": float},
	# IDH / IDHM não estão disponíveis na API de Agregados do IBGE
	"idh": None,
	"idhm": None,
}

ALIAS_FIELDS = {
	"area_territorial": "area",
	"densidade_demografica": "densidade",
	"taxa_escolarizacao": "escolarizacao",
	"unidades_cultura_lazer": "indicador_cultural_munic",
}


def _build_url(indicator: dict[str, Any], ibge_code: str) -> str:
	url = f"{IBGE_API_URL}/{indicator['aggregate']}/periodos/-1/variaveis/{indicator['variable']}"
	params = {"localidades": f"N6[{ibge_code}]"}
	if "classificacao" in indicator:
		params["classificacao"] = indicator["classificacao"]
	return f"{url}?{urlencode(params)}"


def extract_numeric_value(payload: Any, cast_type: type[int] | type[float] = float) -> int | float:
	"""Extract the most recent positive numeric value from an IBGE Agregados payload."""
	try:
		series = payload[0]["resultados"][0]["series"][0]["serie"]
		years = [year for year in series if str(year).isdigit()]
		for year in sorted(years, key=int, reverse=True):
			raw_value = str(series[year]).strip()
			if raw_value in NON_NUMERIC_MARKERS:
				continue
			parsed = float(raw_value.replace(",", "."))
			return int(round(parsed)) if cast_type is int else round(parsed, 2)
		raise ValueError("No numeric period found in IBGE series")
	except (IndexError, KeyError, TypeError, ValueError) as exc:
		raise ValueError("Invalid IBGE payload: latest numeric value not found") from exc


def extract_positive_integer(payload: Any) -> int:
	"""Backward-compatible helper returning the latest positive integer from an IBGE payload."""
	value = extract_numeric_value(payload, cast_type=int)
	if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
		raise ValueError("IBGE integer value must be positive")
	return value


def collect_city_indicators(
	cidade: Cidade,
	*,
	request_get: Callable[..., requests.Response] = requests.get,
	value_extractor: Callable[[Any], int | float] | None = None,
) -> None:
	if not cidade.ibge_code:
		return

	cidade_data, _ = CidadeData.objects.get_or_create(cidade=cidade)
	values: dict[str, int | float] = {}

	for field_name, indicator in INDICATORS.items():
		if indicator is None:
			continue
		try:
			response = request_get(_build_url(indicator, cidade.ibge_code), timeout=30)
			response.raise_for_status()
			if value_extractor is not None:
				value = value_extractor(response.json())
			else:
				value = extract_numeric_value(response.json(), cast_type=indicator.get("cast", float))
			if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
				raise ValueError(f"IBGE value for {field_name} must be positive")
			values[field_name] = value
			alias = ALIAS_FIELDS.get(field_name)
			if alias:
				values[alias] = value
		except Exception as exc:
			logger.warning("Unable to extract %s for %s (%s): %s", field_name, cidade.name, cidade.ibge_code, exc)

	pib = values.get("pib") or cidade_data.pib
	pop = values.get("populacao") or values.get("populacao_estimada") or cidade_data.populacao
	if pib and pop and pop > 0:
		values["pib_per_capta"] = int(round((float(pib) * 1000.0) / float(pop)))

	if values:
		for field_name, value in values.items():
			setattr(cidade_data, field_name, value)
		cidade_data.save(update_fields=list(values.keys()))
