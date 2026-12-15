from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .optimizer import STRATEGIES


class LatLngSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lng = serializers.FloatField(min_value=-180, max_value=180)


@extend_schema_field(OpenApiTypes.STR)
class LocationField(serializers.Field):
    """Accepts 'City, ST', 'lat,lng' or {"lat": .., "lng": ..}."""

    default_error_messages = {"invalid": "Use 'City, ST', 'lat,lng' or an object with lat and lng."}

    def to_internal_value(self, data):
        if isinstance(data, dict):
            s = LatLngSerializer(data=data)
            if not s.is_valid():
                self.fail("invalid")
            return dict(s.validated_data)
        if isinstance(data, str) and data.strip():
            return data.strip()
        self.fail("invalid")

    def to_representation(self, value):
        return value


class RouteRequestSerializer(serializers.Serializer):
    start = LocationField(help_text="Start in the USA: 'Chicago, IL', 'lat,lng' or {lat, lng}.")
    finish = LocationField(help_text="Finish in the USA, same formats as start.")
    strategy = serializers.ChoiceField(choices=list(STRATEGIES), default="balanced",
                                       help_text="cheapest: lowest fuel bill. balanced: near-cheapest with "
                                                 "fewer stops (default). fewest_stops: as few stops as possible, "
                                                 "then cheapest.")
    stop_cost = serializers.FloatField(required=False, min_value=0, max_value=1000,
                                       help_text="Dollar value of one stop's time, used by 'balanced'.")
    corridor_miles = serializers.FloatField(required=False, min_value=0.5, max_value=25,
                                            help_text="How far off the route a station may be (default 10).")
    start_fuel_gallons = serializers.FloatField(required=False, default=0, min_value=0, max_value=50,
                                                help_text="Fuel already in the tank. Default 0, so the plan "
                                                          "includes filling up at the start.")
    geometry = serializers.ChoiceField(choices=["simplified", "full", "none"], default="simplified")


class RouteQuerySerializer(RouteRequestSerializer):
    """Same fields from the query string, for GET and the map page."""
