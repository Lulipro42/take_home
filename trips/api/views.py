import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from trips.api.serializers import TripPlanRequestSerializer
from trips.services.geocoding import (
    GeocodingAuthError,
    GeocodingRateLimitError,
    GeocodingTransientError,
)
from trips.services.routing import (
    RoutingAuthError,
    RoutingRateLimitError,
    RoutingTransientError,
)
from trips.services.trip_planner import (
    FuelPlanningError,
    GeocodingServiceError,
    RoutingServiceError,
    plan_trip,
)

logger = logging.getLogger(__name__)

GEOCODING_UNAVAILABLE_ERRORS = (
    GeocodingAuthError,
    GeocodingRateLimitError,
    GeocodingTransientError,
)

ROUTING_UNAVAILABLE_ERRORS = (
    RoutingAuthError,
    RoutingRateLimitError,
    RoutingTransientError,
)


class TripPlanView(APIView):
    def post(self, request):
        serializer = TripPlanRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        origin = serializer.validated_data["origin"]
        destination = serializer.validated_data["destination"]

        try:
            result = plan_trip(origin=origin, destination=destination)
        except GeocodingServiceError as exc:
            if isinstance(exc.__cause__, GEOCODING_UNAVAILABLE_ERRORS):
                logger.warning("Geocoding provider unavailable: %s", exc)
                return Response(
                    {"detail": "Geocoding provider is temporarily unavailable."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except RoutingServiceError as exc:
            if isinstance(exc.__cause__, ROUTING_UNAVAILABLE_ERRORS):
                logger.warning("Routing provider unavailable: %s", exc)
                return Response(
                    {"detail": "Routing provider is temporarily unavailable."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            logger.warning("Routing failed: %s", exc)
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        except FuelPlanningError as exc:
            logger.warning("Fuel planning failed: %s", exc)
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        except Exception:
            logger.exception("Unexpected error while planning trip.")
            return Response(
                {"detail": "An unexpected error occurred while planning the trip."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(result, status=status.HTTP_200_OK)