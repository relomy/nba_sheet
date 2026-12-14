# services/implementations/fantasylabs/flabs_projection_metadata_service.py

from collections.abc import Callable
from datetime import UTC, datetime
from zoneinfo import ZoneInfo


class FlabsProjectionMetadataService:
    URL_TEMPLATE = "https://www.fantasylabs.com/api/projections/projections-get/2/{date_str}?refresh=false"

    def __init__(self, session, logger):
        self.session = session
        self.logger = logger

    @staticmethod
    def _pick_timestamp(record: dict) -> tuple[str | None, str | None]:
        for key in (
            "CreatedDate",
            "UpdatedDate",
            "DateUpdated",
            "createdDate",
            "updatedDate",
            "LastUpdated",
            "lastUpdated",
            "UpdatedOn",
            "CreatedOn",
        ):
            value = record.get(key)
            if value:
                return str(value), key
        return None, None

    def fetch(self, now: Callable[[], datetime]):
        date_str = now().astimezone().strftime("%m-%d-%Y")

        url = self.URL_TEMPLATE.format(date_str=date_str)
        self.logger.info(f"Fetching FLabs projection metadata: {url}")

        resp = self.session.get(url, timeout=10)
        resp.raise_for_status()

        data = resp.json()
        if not data:
            raise RuntimeError("Unexpected metadata response from FLabs: Empty list")

        fantasylabs_record = next((x for x in data if x.get("Key") == "fantasylabs"), None)
        if not fantasylabs_record:
            raise RuntimeError("FLabs metadata missing fantasylabs projection set.")

        path = fantasylabs_record.get("Path")
        created_date, created_date_source = self._pick_timestamp(fantasylabs_record)

        if not path:
            raise RuntimeError("FLabs metadata missing Path.")

        if not created_date:
            keys = ", ".join(sorted(fantasylabs_record.keys()))
            self.logger.warning(
                "FLabs metadata missing timestamp fields; keys=%s. Falling back to current UTC time.",
                keys,
            )
            created_date = (
                now()
                .astimezone(UTC)
                .replace(microsecond=0)
                .isoformat()
                .replace(
                    "+00:00",
                    "Z",
                )
            )
            created_date_source = "fallback:now_utc"

        created_utc = datetime.fromisoformat(created_date)
        created_et = created_utc.astimezone(ZoneInfo("America/New_York"))

        month = created_et.month
        day = created_et.day
        year = created_et.year

        csv_date_str = f"{month}_{day}_{year}"

        self.logger.info(f"FLabs Path = {path}")
        self.logger.info(f"FLabs CreatedDate = {created_date}")
        self.logger.info(f"FLabs CreatedDate source = {created_date_source}")
        self.logger.info(f"FLabs csv_date_str = {csv_date_str}")

        return {
            "path": path,
            "created_date": created_date,
            "created_date_source": created_date_source,
            "csv_date_str": csv_date_str,
        }
