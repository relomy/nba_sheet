from services.implementations.etr_service import EtrService
from services.implementations.etr_html_parser import EtrParser
from services.implementations.dfs_dk_sheet import DfsDkSheet


def main():
    # Usage
    username = ""
    password = ""

    # Instantiate the service
    etr_service = EtrService(username, password)

    # Log in
    etr_service.login()

    # After logging in, you can make authenticated requests
    response = etr_service.get(
        "https://establishtherun.com/draftkings-nba-projections/"
    )

    data_dict = {}
    injury_data_dict = {}
    if response:
        etr_parser = EtrParser()
        data = etr_parser.parse_etr_data(response.text)
        injury_data_dict = etr_parser.parse_injury_table(response.text)

        data_dict = etr_parser.list_to_dict(data)

    sheet = DfsDkSheet()

    filename = "DKSalaries.csv"
    values = []
    with open(filename, "r", encoding="utf-8") as file:
        # read entire file into memory
        lines = file.readlines()

        for i, line in enumerate(lines):
            # skip header
            if i == 0:
                values.append(
                    [
                        "Team",
                        "Name",
                        "Position",
                        "Salary",
                        "Eligible Pos",
                        "Minutes",
                        "DK Pts",
                        "PTS/$1k",
                        "DK Floor",
                        "DK Ceiling",
                        "DK Own",
                        "Status",
                    ]
                )
                continue

            fields = line.rstrip().split(",")

            # check if player has ECR
            position = fields[0]
            name = fields[2]
            eligible_positions = fields[4]
            salary = int(fields[5])
            mins = 0
            dk_floor = 0.0
            dk_ceiling = 0.0
            dk_points = 0.0
            dk_own = 0
            pts_per_dollar = 0.0
            status = ""
            team = ""

            if name in injury_data_dict:
                player_injury_data = injury_data_dict[name]
                ailment = player_injury_data["Ailment"]
                status = player_injury_data["Designation"] + " - " + ailment

            if name in data_dict:
                player_data = data_dict[name]
                team = player_data["Team"]
                mins = player_data["Minutes"]
                dk_floor = player_data["DKFloor"]
                dk_ceiling = player_data["DK Ceiling"]
                dk_points = float(player_data["DK Points"])
                dk_own = player_data["DK Own"]
                pts_per_dollar = dk_points / (salary / 1000)

            values.append(
                [
                    team,
                    name,
                    position,
                    salary,
                    eligible_positions,
                    mins,
                    dk_points,
                    pts_per_dollar,
                    dk_floor,
                    dk_ceiling,
                    dk_own,
                    status,
                ]
            )

    sheet.write_values_to_sheet_range(values, "A1:Z999")


if __name__ == "__main__":
    main()
