# services/implementations/fantasylabs/FlabsProjectionMetadataService.py

from datetime import datetime
from zoneinfo import ZoneInfo


class FlabsProjectionMetadataService:
    URL_TEMPLATE = "https://www.fantasylabs.com/api/projections/projections-get/2/{date_str}?refresh=false"

    def __init__(self, session, logger):
        self.session = session
        self.logger = logger

    def fetch(self):
        today = datetime.now()
        date_str = today.strftime("%m-%d-%Y")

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
        created_date = fantasylabs_record.get("CreatedDate") or fantasylabs_record.get(
            "UpdatedDate"
        )

        if not path:
            raise RuntimeError("FLabs metadata missing Path.")

        if not created_date:
            raise RuntimeError("FLabs metadata missing CreatedDate/UpdatedDate.")

        created_utc = datetime.fromisoformat(created_date.replace("Z", "+00:00"))
        created_et = created_utc.astimezone(ZoneInfo("America/New_York"))

        month = created_et.month
        day = created_et.day
        year = created_et.year

        csv_date_str = f"{month}_{day}_{year}"

        self.logger.info(f"FLabs Path = {path}")
        self.logger.info(f"FLabs CreatedDate = {created_date}")
        self.logger.info(f"FLabs csv_date_str = {csv_date_str}")

        return {
            "path": path,
            "created_date": created_date,
            "csv_date_str": csv_date_str,
        }
