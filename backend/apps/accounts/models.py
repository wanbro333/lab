from django.contrib.auth.models import AbstractUser
from django.db import models


class College(models.Model):
    name = models.CharField("学院名称", max_length=120, unique=True)
    is_active = models.BooleanField("启用", default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "学院"
        verbose_name_plural = "学院"

    def __str__(self):
        return self.name


class ResearchGroup(models.Model):
    college = models.ForeignKey(
        College, on_delete=models.PROTECT, related_name="research_groups", verbose_name="学院",
    )
    name = models.CharField("课题组名称", max_length=120)
    is_active = models.BooleanField("启用", default=True)

    class Meta:
        ordering = ["college__name", "name"]
        verbose_name = "课题组"
        verbose_name_plural = "课题组"
        constraints = [
            models.UniqueConstraint(fields=["college", "name"], name="unique_group_name_in_college")
        ]

    def __str__(self):
        return f"{self.college} · {self.name}"


class User(AbstractUser):
    """Keep an extensible user model from the first migration."""

    display_name = models.CharField("显示名称", max_length=80, blank=True)
    research_group = models.ForeignKey(
        ResearchGroup, on_delete=models.PROTECT, related_name="members", verbose_name="所属课题组",
    )
    # The createsuperuser command passes the selected group's primary key.
    REQUIRED_FIELDS = [*AbstractUser.REQUIRED_FIELDS, "research_group_id"]

    @property
    def active_research_group_id(self):
        group = self.research_group
        if group.is_active and group.college.is_active and self.is_active:
            return group.pk
        return None

    def __str__(self):
        return self.display_name or self.username
