from django.db import migrations


def create_initial_organization(apps, schema_editor):
    alias = schema_editor.connection.alias
    college, _ = apps.get_model("accounts", "College").objects.using(alias).get_or_create(
        name="智能科学与技术学院",
    )
    apps.get_model("accounts", "ResearchGroup").objects.using(alias).get_or_create(
        college=college, name="课题组一",
    )


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_research_group_ownership")]
    operations = [migrations.RunPython(create_initial_organization, migrations.RunPython.noop)]
