# services/implementations/fantasylabs/FlabsProjectionParser.py


class FlabsProjectionParser:
    def __init__(self, logger):
        self.logger = logger

    def parse(self, data):
        """Return list of normalized projection objects."""
        players = data.get("Players")
        if not players:
            raise RuntimeError("FLabs JSON missing 'Players' array")

        parsed = []
        for p in players:
            try:
                parsed.append(
                    {
                        "name": p.get("PlayerName"),
                        "team": p.get("Team"),
                        "position": p.get("Position"),
                        "salary": p.get("Salary"),
                        "proj_points": p.get("AvgPoints"),
                        "floor": p.get("Floor"),
                        "ceiling": p.get("Ceiling"),
                        "minutes": p.get("Minutes"),
                    }
                )
            except Exception as e:
                self.logger.warning(f"Skipping player due to parse error: {e}")

        self.logger.info(f"Parsed {len(parsed)} FantasyLabs players")
        return parsed
