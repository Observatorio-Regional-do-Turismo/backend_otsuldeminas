import json
from zoneinfo import ZoneInfo

from django.conf import settings

ALLOWED_ETL_TASKS = {
	"etl.tasks.task_coletar_indicadores_ibge": {
		"label": "IBGE — Indicadores Municipais",
		"category": "IBGE",
		"description": "Coleta indicadores socioeconômicos (população, PIB, área, escolarização, hospedagens, etc.) via API SIDRA/IBGE.",
		"params": [
			{
				"name": "cidade_id",
				"label": "ID da cidade (opcional)",
				"type": "int",
				"placeholder": "Todas as cidades com código IBGE",
			},
		],
	},
	"etl.tasks.task_coletar_arquivo_rf": {
		"label": "Receita Federal — Estabelecimentos",
		"category": "Receita Federal",
		"description": "Baixa, extrai, filtra por CNAEs turísticos e carrega CNPJs de estabelecimentos.",
		"params": [
			{
				"name": "data",
				"label": "Competência YYYY-MM (opcional)",
				"type": "month",
				"placeholder": "Padrão: 2 meses atrás",
			},
		],
	},
	"etl.tasks.task_coletar_arquivos_caged": {
		"label": "CAGED — Movimentação de Empregos",
		"category": "CAGED",
		"description": "Baixa e processa movimentações mensais (CAGEDMOV, CAGEDFOR, CAGEDEXC) e atualiza saldos.",
		"params": [
			{"name": "ano", "label": "Ano (opcional)", "type": "int", "placeholder": "Automático"},
			{"name": "mes", "label": "Mês 1-12 (opcional)", "type": "int", "placeholder": "Automático"},
		],
	},
	"etl.tasks.task_coletar_arquivos_rais": {
		"label": "RAIS — Estoque e Vínculos Anuais",
		"category": "RAIS",
		"description": "Baixa e processa arquivos anuais de vínculos e estabelecimentos da RAIS.",
		"params": [
			{"name": "ano", "label": "Ano base (opcional)", "type": "int", "placeholder": "Padrão: ano atual - 2"},
		],
	},
}

DEFAULT_ETL_BEAT_SCHEDULE = [
	{
		"name": "collect-ibge-city-indicators-monthly",
		"task": "etl.tasks.task_coletar_indicadores_ibge",
		"crontab": {"minute": "0", "hour": "3", "day_of_month": "1", "month_of_year": "*", "day_of_week": "*"},
		"kwargs": {},
		"description": "Coleta mensal de indicadores IBGE para todas as cidades cadastradas.",
	},
	*[
		{
			"name": f"collect-rf-monthly-{idx}",
			"task": "etl.tasks.task_coletar_arquivo_rf",
			"crontab": {"minute": "0", "hour": str(hour), "day_of_month": str(day), "month_of_year": "*", "day_of_week": "*"},
			"kwargs": {"nome_arquivo_servidor": f"Estabelecimentos{idx}.zip"},
			"description": f"Coleta mensal da Receita Federal — Estabelecimentos{idx}.zip.",
		}
		for idx, day, hour in [
			(0, 2, 0),
			(1, 2, 3),
			(2, 2, 5),
			(3, 3, 0),
			(4, 3, 2),
			(5, 3, 4),
			(6, 4, 0),
			(7, 4, 2),
			(8, 4, 4),
			(9, 5, 0),
		]
	],
	{
		"name": "collect-caged-monthly",
		"task": "etl.tasks.task_coletar_arquivos_caged",
		"crontab": {"minute": "0", "hour": "0", "day_of_month": "8", "month_of_year": "*", "day_of_week": "*"},
		"kwargs": {},
		"description": "Coleta mensal automática dos arquivos CAGED.",
	},
	{
		"name": "collect-rais-annually",
		"task": "etl.tasks.task_coletar_arquivos_rais",
		"crontab": {"minute": "0", "hour": "3", "day_of_month": "10", "month_of_year": "2,3,4", "day_of_week": "*"},
		"kwargs": {},
		"description": "Coleta anual automática dos arquivos RAIS (fevereiro a abril).",
	},
]


def ensure_default_periodic_tasks(crontab_model=None, periodic_task_model=None):
	if crontab_model is None or periodic_task_model is None:
		from django_celery_beat.models import CrontabSchedule, PeriodicTask

		crontab_model = CrontabSchedule
		periodic_task_model = PeriodicTask

	# Fix historical typo in task name if already persisted in DB
	periodic_task_model.objects.filter(task="etl.tasks,task_coletar_arquivos_rais").update(
		task="etl.tasks.task_coletar_arquivos_rais"
	)

	tz_name = getattr(settings, "CELERY_TIMEZONE", "America/Sao_Paulo") or "America/Sao_Paulo"
	tz_value = ZoneInfo(tz_name) if crontab_model._meta.app_config is not None else tz_name

	for entry in DEFAULT_ETL_BEAT_SCHEDULE:
		cron_kwargs = {**entry["crontab"], "timezone": tz_value}
		schedule_obj = crontab_model.objects.filter(**cron_kwargs).first()
		if schedule_obj is None:
			schedule_obj = crontab_model.objects.create(**cron_kwargs)

		periodic_task_model.objects.get_or_create(
			name=entry["name"],
			defaults={
				"task": entry["task"],
				"crontab": schedule_obj,
				"args": "[]",
				"kwargs": json.dumps(entry["kwargs"]),
				"enabled": True,
				"description": entry["description"],
			},
		)
