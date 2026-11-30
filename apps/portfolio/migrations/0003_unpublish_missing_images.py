from django.db import migrations
from django.db.models import Q

def unpublish_missing(apps, schema_editor):
    Item = apps.get_model("portfolio", "PortfolioItem")
    Item.objects.using(schema_editor.connection.alias).filter(Q(image="") | Q(image__isnull=True), is_published=True).update(is_published=False)

class Migration(migrations.Migration):
    dependencies = [("portfolio", "0002_initial")]
    operations = [migrations.RunPython(unpublish_missing, migrations.RunPython.noop)]
