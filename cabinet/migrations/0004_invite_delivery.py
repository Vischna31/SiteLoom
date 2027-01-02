from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("cabinet", "0003_team_invites"),
    ]

    operations = [
        migrations.AddField(
            model_name="invite",
            name="delivery_token",
            field=models.CharField(blank=True, max_length=128),
        ),
    ]
