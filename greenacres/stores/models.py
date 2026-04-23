from django.db import models


class Store(models.Model):
    """A physical or logical store location (e.g. Marietta, Canton)."""

    name = models.CharField(max_length=100, unique=True)
    code = models.SlugField(
        max_length=20,
        unique=True,
        help_text="Short identifier used programmatically (e.g. 'marietta').",
    )
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name
