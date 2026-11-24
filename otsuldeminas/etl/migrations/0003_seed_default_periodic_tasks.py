from django.db import migrations


def seed_periodic_tasks(apps, schema_editor):
	from etl.schedule_defaults import ensure_default_periodic_tasks

	CrontabSchedule = apps.get_model("django_celery_beat", "CrontabSchedule")
	PeriodicTask = apps.get_model("django_celery_beat", "PeriodicTask")
	ensure_default_periodic_tasks(crontab_model=CrontabSchedule, periodic_task_model=PeriodicTask)


class Migration(migrations.Migration):
	dependencies = [
		("etl", "0002_logoperacao"),
		("django_celery_beat", "0019_alter_periodictasks_options"),
	]

	operations = [
		migrations.RunPython(seed_periodic_tasks, migrations.RunPython.noop),
	]
