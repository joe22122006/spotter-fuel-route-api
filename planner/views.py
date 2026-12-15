from urllib.parse import urlencode

from django.db import connection
from django.shortcuts import render
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response
from rest_framework.views import APIView

from stations.index import get_index

from .optimizer import InfeasibleRoute
from .serializers import RouteQuerySerializer, RouteRequestSerializer
from .service import LocationError, RoutingError, TripRequest, plan_trip


def _error(code: str, message: str, http: int, **extra):
    return Response({"error": {"code": code, "message": message, **extra}}, status=http)


def run_plan(data: dict) -> tuple[dict | None, Response | None]:
    try:
        return plan_trip(TripRequest(**data)), None
    except LocationError as e:
        return None, _error("invalid_location", str(e), status.HTTP_400_BAD_REQUEST)
    except InfeasibleRoute as e:
        return None, _error("no_fuel_in_range", str(e), status.HTTP_422_UNPROCESSABLE_ENTITY,
                            gap_start_mile=e.gap_start_mile, gap_miles=e.gap_miles)
    except RoutingError as e:
        return None, _error("routing_unavailable", str(e), status.HTTP_502_BAD_GATEWAY)
    except RuntimeError as e:  # stations not loaded
        return None, _error("not_ready", str(e), status.HTTP_503_SERVICE_UNAVAILABLE)


EXAMPLE = OpenApiExample("Chicago to Houston", value={"start": "Chicago, IL", "finish": "Houston, TX"},
                         request_only=True)


class RouteView(APIView):
    """Plan the cheapest fuel stops for a US road trip."""

    def _respond(self, request, serializer):
        serializer.is_valid(raise_exception=True)
        data, err = run_plan(serializer.validated_data)
        if err:
            return err
        q = {k: v for k, v in serializer.validated_data.items()
             if k in ("start", "finish", "strategy", "stop_cost", "corridor_miles", "start_fuel_gallons")
             and isinstance(v, (str, int, float))}
        for key in ("start", "finish"):
            v = serializer.validated_data[key]
            if isinstance(v, dict):
                q[key] = f"{v['lat']},{v['lng']}"
        data["map_url"] = request.build_absolute_uri("/map/?" + urlencode(q))
        return Response(data)

    @extend_schema(request=RouteRequestSerializer, examples=[EXAMPLE],
                   responses={200: OpenApiResponse(description="Route, fuel stops, cost and map"),
                              400: OpenApiResponse(description="Bad input or unknown place"),
                              422: OpenApiResponse(description="A stretch longer than the range has no station"),
                              502: OpenApiResponse(description="Routing service failed")})
    def post(self, request):
        return self._respond(request, RouteRequestSerializer(data=request.data))

    @extend_schema(parameters=[RouteQuerySerializer], responses={200: OpenApiResponse(description="Same as POST")})
    def get(self, request):
        return self._respond(request, RouteQuerySerializer(data=request.query_params))


@extend_schema(responses={200: OpenApiResponse(description="Service health")})
@api_view(["GET"])
@throttle_classes([])
def health(request):
    try:
        connection.ensure_connection()
        stations = len(get_index())
        ok = stations > 0
    except Exception:  # noqa: BLE001
        stations, ok = 0, False
    return Response({"status": "ok" if ok else "degraded", "stations_loaded": stations},
                    status=200 if ok else 503)


def map_page(request):
    form = RouteQuerySerializer(data=request.GET)
    ctx = {"query": request.GET}
    if request.GET.get("start") and request.GET.get("finish"):
        if form.is_valid():
            data, err = run_plan(form.validated_data)
            ctx["plan"], ctx["error"] = data, (err.data["error"]["message"] if err else None)
        else:
            ctx["error"] = "; ".join(f"{k}: {v[0]}" for k, v in form.errors.items())
    return render(request, "planner/map.html", ctx, status=200)
