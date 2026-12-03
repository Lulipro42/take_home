import time
from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand
from django.utils import timezone

from trips.models import FuelStation
from trips.services.geocoding import (
    GeocodingAuthError,
    GeocodingRateLimitError,
    GeocodingTransientError,
    geocode_location,
    is_coordinate_within_state,
)

COORD_QUANTIZER = Decimal("0.000001")


def _normalize_coord(value):
    return value.quantize(COORD_QUANTIZER)


class Command(BaseCommand):
    help = "Geocode pending FuelStation records in batches with rate limiting."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=None)
        parser.add_argument("--sleep", type=float, default=0.2)
        parser.add_argument("--retry-failed", action="store_true")
        parser.add_argument("--max-attempts", type=int, default=2)
        parser.add_argument("--log-every", type=int, default=50)

    @staticmethod
    def _has_location_data(station: FuelStation) -> bool:
        raw_parts = (station.address, station.city, station.state)
        return any(
            isinstance(part, str) and part.strip()
            for part in raw_parts
        )

    def _get_candidates(self, retry_failed: bool, max_attempts: int):
        queryset = FuelStation.objects.filter(
            geocoded=False
        ).order_by("id")

        if retry_failed:
            return queryset.filter(
                geocode_attempts__lt=max_attempts
            )

        return queryset.filter(geocode_attempts=0)

    def handle(self, *args, **options):
        limit = options["limit"]
        sleep_seconds = max(0.0, options["sleep"])
        retry_failed = options["retry_failed"]
        max_attempts = max(1, options["max_attempts"])
        log_every = max(1, options["log_every"])

        queryset = self._get_candidates(
            retry_failed=retry_failed,
            max_attempts=max_attempts,
        )

        if limit is not None:
            queryset = queryset[:max(0, limit)]

        stations = list(queryset)
        total = len(stations)

        processed_count = 0
        success_count = 0
        failed_count = 0
        consecutive_rate_limits = 0
        max_consecutive_rate_limits = 3
        interrupted = False
        aborted_reason = None

        try:
            for index, station in enumerate(stations):
                original_attempts = station.geocode_attempts
                attempt_time = timezone.now()

                if not self._has_location_data(station):
                    station.geocode_attempts = original_attempts + 1
                    station.last_geocode_attempt_at = attempt_time
                    station.save(update_fields=[
                        "geocode_attempts",
                        "last_geocode_attempt_at",
                        "updated_at",
                    ])

                    failed_count += 1
                    processed_count += 1
                else:
                    try:
                        coords = geocode_location(
                            address=station.address,
                            city=station.city,
                            state=station.state,
                        )
                    except GeocodingAuthError as exc:
                        aborted_reason = (
                            f"Authentication/config error: {exc}"
                        )
                        break
                    except GeocodingRateLimitError:
                        consecutive_rate_limits += 1
                        backoff = max(sleep_seconds * 5, 5.0)

                        self.stderr.write(
                            self.style.WARNING(
                                f"Rate limit hit on station {station.id} "
                                f"({consecutive_rate_limits}/"
                                f"{max_consecutive_rate_limits}). "
                                f"Sleeping {backoff:.1f}s..."
                            )
                        )

                        if consecutive_rate_limits >= max_consecutive_rate_limits:
                            aborted_reason = (
                                "Repeated rate limit (429) responses."
                            )
                            break

                        time.sleep(backoff)
                        continue
                    except GeocodingTransientError as exc:
                        station.geocode_attempts = original_attempts + 1
                        station.last_geocode_attempt_at = attempt_time
                        station.save(update_fields=[
                            "geocode_attempts",
                            "last_geocode_attempt_at",
                            "updated_at",
                        ])

                        failed_count += 1
                        processed_count += 1

                        self.stderr.write(
                            self.style.WARNING(
                                f"Temporary geocoding error for "
                                f"station {station.id}: {exc}"
                            )
                        )

                        if sleep_seconds > 0 and index < total - 1:
                            time.sleep(sleep_seconds)

                        continue

                    consecutive_rate_limits = 0

                    station.geocode_attempts = original_attempts + 1
                    station.last_geocode_attempt_at = attempt_time

                    if coords is not None:
                        lat, lon = coords

                        if not is_coordinate_within_state(lat, lon, station.state):
                            station.geocoded = False

                            station.save(update_fields=[
                                "geocoded",
                                "geocode_attempts",
                                "last_geocode_attempt_at",
                                "updated_at",
                            ])

                            failed_count += 1
                            processed_count += 1
                        else:
                            try:
                                normalized_lat = _normalize_coord(lat)
                                normalized_lon = _normalize_coord(lon)
                            except InvalidOperation:
                                station.geocoded = False
                                station.latitude = None
                                station.longitude = None

                                station.save(update_fields=[
                                    "latitude",
                                    "longitude",
                                    "geocoded",
                                    "geocode_attempts",
                                    "last_geocode_attempt_at",
                                    "updated_at",
                                ])

                                failed_count += 1
                                processed_count += 1
                            else:
                                station.latitude = normalized_lat
                                station.longitude = normalized_lon
                                station.geocoded = True

                                station.save(update_fields=[
                                    "latitude",
                                    "longitude",
                                    "geocoded",
                                    "geocode_attempts",
                                    "last_geocode_attempt_at",
                                    "updated_at",
                                ])

                                success_count += 1
                                processed_count += 1
                    else:
                        # Provider returned no usable coordinates.
                        station.save(update_fields=[
                            "geocode_attempts",
                            "last_geocode_attempt_at",
                            "updated_at",
                        ])

                        failed_count += 1
                        processed_count += 1

                if processed_count % log_every == 0 and processed_count < total:
                    self.stdout.write(
                        f"Progress: {processed_count}/{total} "
                        f"(ok={success_count}, fail={failed_count})"
                    )

                if sleep_seconds > 0 and index < total - 1:
                    time.sleep(sleep_seconds)

        except KeyboardInterrupt:
            interrupted = True

        summary = (
            f"Processed: {processed_count}/{total} | "
            f"Geocoded: {success_count} | "
            f"Failed: {failed_count}"
        )

        if aborted_reason:
            self.stderr.write(
                self.style.ERROR(f"Aborted ({aborted_reason}). {summary}")
            )
        elif interrupted:
            self.stdout.write(
                self.style.WARNING(f"Interrupted. {summary}")
            )
        else:
            self.stdout.write(self.style.SUCCESS(summary))