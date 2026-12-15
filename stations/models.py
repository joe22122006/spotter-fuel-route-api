from django.db import models


class Station(models.Model):
    """One truck stop from the price file, deduplicated by OPIS id and placed on the map."""

    class Source(models.TextChoices):
        EXIT = "exit", "Highway exit (OpenStreetMap)"
        TOWN = "town", "Town centre"

    opis_id = models.PositiveIntegerField(unique=True)
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=2, db_index=True)
    rack_id = models.PositiveIntegerField(null=True, blank=True)
    price = models.DecimalField(max_digits=7, decimal_places=4, help_text="Retail $/gallon")
    latitude = models.FloatField()
    longitude = models.FloatField()
    location_source = models.CharField(max_length=8, choices=Source.choices)
    exit_ref = models.CharField(max_length=8, blank=True)

    class Meta:
        ordering = ["state", "city", "name"]

    def __str__(self):
        return f"{self.name} ({self.city}, {self.state}) ${self.price}"
