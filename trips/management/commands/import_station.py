import csv
import hashlib
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from trips.models import FuelStation

REQUIRED_COLUMNS: tuple[str, ...] = (
    "OPIS Truckstop ID",
    "Truckstop Name",
    "Address",
    "City",
    "State",
    "Retail Price",
)


US_STATES: set[str] = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
    "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
    "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
    "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
    "DC",
}

MAX_PRICE = Decimal("999.999")
QUANTIZER = Decimal("0.001")


def _normalize_text(value: str | None) -> str:
    return " ".join((value or "").strip().lower().split())


def build_external_key(opis_id: str, name: str, address: str, city: str, state: str) -> str:
    raw_key = "|".join([
        _normalize_text(opis_id),
        _normalize_text(name),
        _normalize_text(address),
        _normalize_text(city),
        _normalize_text(state),
    ])
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

def _calculate_median_decimal(prices: list[Decimal]) -> Decimal:
    ordered = sorted(prices)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / Decimal("2")


def _parse_price(raw_price: str | None) -> Decimal | None:
    cleaned = (raw_price or "").strip()
    if not cleaned:
        return None

    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None

    if not value.is_finite() or value <= 0:
        return None

    quantized = value.quantize(QUANTIZER)

    if not quantized.is_finite() or quantized <= 0 or quantized > MAX_PRICE:
        return None

    return quantized


class Command(BaseCommand):
    help = "Importa estaciones de servicio desde un CSV de forma idempotente"

    def add_arguments(self, parser):
        base_dir = Path(getattr(settings, "BASE_DIR", Path(__file__).resolve().parents[3]))
        default_csv = base_dir / "data" / "fuel-prices-for-be-assessment.csv"
        parser.add_argument(
            "--file",
            type=str,
            default=str(default_csv),
            help="Ruta al archivo CSV de estaciones de combustible",
        )

    def handle(self, *args, **options):
        csv_path = Path(options["file"])
        if not csv_path.is_absolute():
            base_dir = Path(getattr(settings, "BASE_DIR", Path(__file__).resolve().parents[3]))
            csv_path = base_dir / csv_path

        if not csv_path.is_file():
            raise CommandError(f"No se encontró el archivo CSV en: {csv_path}")

        stations_meta: dict[str, dict[str, str]] = {}
        prices_by_key: dict[str, list[Decimal]] = {}
        skipped_rows = 0
        skipped_non_us = 0
        skipped_stations = 0

        with csv_path.open(mode="r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)

            if not reader.fieldnames:
                raise CommandError("El archivo CSV está vacío o no tiene encabezados.")

            actual_columns = {col.strip() for col in reader.fieldnames if col}
            missing_columns = [col for col in REQUIRED_COLUMNS if col not in actual_columns]
            if missing_columns:
                raise CommandError(
                    f"Faltan columnas requeridas en el CSV: {', '.join(missing_columns)}"
                )

            for row in reader:
                state = (row.get("State") or "").strip().upper()
                opis_id = (row.get("OPIS Truckstop ID") or "").strip()
                name = (row.get("Truckstop Name") or "").strip()
                address = (row.get("Address") or "").strip()
                city = (row.get("City") or "").strip()
                price = _parse_price(row.get("Retail Price"))

                if state not in US_STATES:
                    skipped_non_us += 1
                    continue

                if not name or price is None:
                    skipped_rows += 1
                    continue

                key = build_external_key(opis_id, name, address, city, state)

                if key not in stations_meta:
                    stations_meta[key] = {
                        "name": name,
                        "address": address,
                        "city": city,
                        "state": state,
                    }

                prices_by_key.setdefault(key, []).append(price)

        stations: list[FuelStation] = []
        for key, meta in stations_meta.items():
            median_price = _calculate_median_decimal(prices_by_key[key]).quantize(QUANTIZER)

            if not median_price.is_finite() or median_price <= 0 or median_price > MAX_PRICE:
                skipped_stations += 1
                continue

            stations.append(
                FuelStation(
                    external_key=key,
                    name=meta["name"],
                    address=meta["address"],
                    city=meta["city"],
                    state=meta["state"],
                    price_per_gallon=median_price,
                )
            )

        FuelStation.objects.bulk_create(
            stations,
            batch_size=1000,
            update_conflicts=True,
            unique_fields=["external_key"],
            update_fields=["name", "address", "city", "state", "price_per_gallon"],
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Listo: {len(stations)} estaciones procesadas "
                f"({skipped_rows} filas inválidas, {skipped_non_us} fuera de EE. UU.)."
                f"{skipped_stations} estaciones descartadas"
            )
        )