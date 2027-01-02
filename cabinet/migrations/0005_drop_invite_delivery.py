from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("cabinet", "0004_invite_delivery"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="invite",
            name="delivery_token",
        ),
    ]
