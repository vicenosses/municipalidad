from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ('agenda', '0008_merge_resultado_cierre'),
    ]

    operations = [
        migrations.DeleteModel(name='SolicitudAmpliacion'),
    ]
