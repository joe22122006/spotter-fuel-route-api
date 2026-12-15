from django.contrib import admin

from .models import Station


@admin.register(Station)
class StationAdmin(admin.ModelAdmin):
    list_display = ("opis_id", "name", "city", "state", "price", "location_source", "exit_ref")
    list_filter = ("state", "location_source")
    search_fields = ("name", "city", "address", "opis_id")
