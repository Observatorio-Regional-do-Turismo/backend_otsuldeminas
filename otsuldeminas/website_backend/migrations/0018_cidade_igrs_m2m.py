from django.db import migrations, models


def copy_cidade_igr_to_m2m(apps, schema_editor):
	Cidade = apps.get_model("website_backend", "Cidade")
	for cidade in Cidade.objects.exclude(igr__isnull=True):
		cidade.igrs.add(cidade.igr_id)


def copy_cidade_m2m_to_igr(apps, schema_editor):
	Cidade = apps.get_model("website_backend", "Cidade")
	for cidade in Cidade.objects.prefetch_related("igrs"):
		first_igr = cidade.igrs.first()
		if first_igr is not None:
			cidade.igr_id = first_igr.pk
			cidade.save(update_fields=["igr"])


class Migration(migrations.Migration):
	dependencies = [
		("website_backend", "0017_solicitacaogestor"),
	]

	operations = [
		migrations.AddField(
			model_name="cidade",
			name="igrs",
			field=models.ManyToManyField(blank=True, related_name="cidades", to="website_backend.igr"),
		),
		migrations.RunPython(copy_cidade_igr_to_m2m, copy_cidade_m2m_to_igr),
		migrations.RemoveField(
			model_name="cidade",
			name="igr",
		),
	]
