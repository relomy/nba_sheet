from nba_sheet.services.implementations.optimizer import Optimizer


def test_optimizer_builds_lineup() -> None:
    players = {
        "PG1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 30, "Team": "A"},
        "SG1": {"DK Salary": "5000", "DK Position": "SG", "DK Points": 29, "Team": "B"},
        "SF1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 28, "Team": "C"},
        "PF1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 27, "Team": "D"},
        "C1": {"DK Salary": "5000", "DK Position": "C", "DK Points": 26, "Team": "E"},
        "G1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 25, "Team": "F"},
        "F1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 24, "Team": "G"},
        "U1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 23, "Team": "H"},
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="DK Points")
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    assert len(lineup["Lineup"]) == 8


def test_optimizer_requires_players() -> None:
    players = {
        "PG1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 30, "Team": "A"},
        "SG1": {"DK Salary": "5000", "DK Position": "SG", "DK Points": 29, "Team": "B"},
        "SF1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 28, "Team": "C"},
        "PF1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 27, "Team": "D"},
        "C1": {"DK Salary": "5000", "DK Position": "C", "DK Points": 26, "Team": "E"},
        "G1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 25, "Team": "F"},
        "F1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 24, "Team": "G"},
        "U1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 23, "Team": "H"},
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(
        players, constraints, scoring_metric="DK Points", required_players=["PG1"]
    )
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    names = [p["Name"] for p in lineup["Lineup"]]
    assert "PG1" in names


def test_optimizer_ignores_players() -> None:
    players = {
        "PG1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 30, "Team": "A"},
        "SG1": {"DK Salary": "5000", "DK Position": "SG", "DK Points": 29, "Team": "B"},
        "SF1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 28, "Team": "C"},
        "PF1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 27, "Team": "D"},
        "C1": {"DK Salary": "5000", "DK Position": "C", "DK Points": 26, "Team": "E"},
        "G1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 25, "Team": "F"},
        "F1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 24, "Team": "G"},
        "U1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 23, "Team": "H"},
        "PG2": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 22, "Team": "I"},
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(
        players, constraints, scoring_metric="DK Points", ignored_players=["PG1"]
    )
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    names = [p["Name"] for p in lineup["Lineup"]]
    assert "PG1" not in names


def test_optimizer_infeasible_returns_none() -> None:
    players = {
        "PG1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 30, "Team": "A"},
    }
    constraints = {
        "PG": 2,
        "SG": 0,
        "SF": 0,
        "PF": 0,
        "C": 0,
        "G": 0,
        "F": 0,
        "UTIL": 0,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="DK Points")
    lineup = optimizer.get_optimal_lineup()
    # current behavior: pulp returns not optimal -> get_optimal_lineup returns None
    assert lineup is None


def test_optimizer_allows_zero_salary_players() -> None:
    players = {
        "PG1": {"DK Salary": "0", "DK Position": "PG", "DK Points": 50, "Team": "A"},
        "SG1": {"DK Salary": "5000", "DK Position": "SG", "DK Points": 10, "Team": "B"},
        "SF1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 9, "Team": "C"},
        "PF1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 8, "Team": "D"},
        "C1": {"DK Salary": "5000", "DK Position": "C", "DK Points": 7, "Team": "E"},
        "G1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 6, "Team": "F"},
        "F1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 5, "Team": "G"},
        "U1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 4, "Team": "H"},
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="DK Points")
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    names = [p["Name"] for p in lineup["Lineup"]]
    # current behavior: zero-salary players are still eligible
    assert "PG1" in names  # zero salary not filtered out


def test_optimizer_uses_selected_metric_values() -> None:
    players = {
        "PG1": {
            "DK Salary": "5000",
            "DK Position": "PG",
            "DK Points": 10,
            "Alt": 30,
            "Team": "A",
        },
        "SG1": {
            "DK Salary": "5000",
            "DK Position": "SG",
            "DK Points": 20,
            "Alt": 5,
            "Team": "B",
        },
        "SF1": {
            "DK Salary": "5000",
            "DK Position": "SF",
            "DK Points": 15,
            "Alt": 25,
            "Team": "C",
        },
        "PF1": {
            "DK Salary": "5000",
            "DK Position": "PF",
            "DK Points": 12,
            "Alt": 24,
            "Team": "D",
        },
        "C1": {
            "DK Salary": "5000",
            "DK Position": "C",
            "DK Points": 11,
            "Alt": 23,
            "Team": "E",
        },
        "G1": {
            "DK Salary": "5000",
            "DK Position": "PG",
            "DK Points": 9,
            "Alt": 22,
            "Team": "F",
        },
        "F1": {
            "DK Salary": "5000",
            "DK Position": "PF",
            "DK Points": 8,
            "Alt": 21,
            "Team": "G",
        },
        "U1": {
            "DK Salary": "5000",
            "DK Position": "SF",
            "DK Points": 7,
            "Alt": 20,
            "Team": "H",
        },
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="Alt")
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    total_alt = lineup["Total Alt"]
    # ensure scoring uses Alt metric; DK total not present
    assert total_alt > 0
    assert "Total DK Points" not in lineup


def test_optimizer_handles_salary_with_commas() -> None:
    players = {
        "PG1": {
            "DK Salary": "5,000",
            "DK Position": "PG",
            "DK Points": 30,
            "Team": "A",
        },
        "SG1": {
            "DK Salary": "5,000",
            "DK Position": "SG",
            "DK Points": 29,
            "Team": "B",
        },
        "SF1": {
            "DK Salary": "5,000",
            "DK Position": "SF",
            "DK Points": 28,
            "Team": "C",
        },
        "PF1": {
            "DK Salary": "5,000",
            "DK Position": "PF",
            "DK Points": 27,
            "Team": "D",
        },
        "C1": {"DK Salary": "5,000", "DK Position": "C", "DK Points": 26, "Team": "E"},
        "G1": {"DK Salary": "5,000", "DK Position": "PG", "DK Points": 25, "Team": "F"},
        "F1": {"DK Salary": "5,000", "DK Position": "PF", "DK Points": 24, "Team": "G"},
        "U1": {"DK Salary": "5,000", "DK Position": "SF", "DK Points": 23, "Team": "H"},
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="DK Points")
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    assert lineup["Total Salary"] == 40000


def test_optimizer_parses_metric_percent_values() -> None:
    players = {
        "PG1": {
            "DK Salary": "5000",
            "DK Position": "PG",
            "DK Points": "10%",
            "Team": "A",
        },
        "SG1": {
            "DK Salary": "5000",
            "DK Position": "SG",
            "DK Points": "10%",
            "Team": "B",
        },
        "SF1": {
            "DK Salary": "5000",
            "DK Position": "SF",
            "DK Points": "10%",
            "Team": "C",
        },
        "PF1": {
            "DK Salary": "5000",
            "DK Position": "PF",
            "DK Points": "10%",
            "Team": "D",
        },
        "C1": {
            "DK Salary": "5000",
            "DK Position": "C",
            "DK Points": "10%",
            "Team": "E",
        },
        "G1": {
            "DK Salary": "5000",
            "DK Position": "PG",
            "DK Points": "10%",
            "Team": "F",
        },
        "F1": {
            "DK Salary": "5000",
            "DK Position": "PF",
            "DK Points": "10%",
            "Team": "G",
        },
        "U1": {
            "DK Salary": "5000",
            "DK Position": "SF",
            "DK Points": "10%",
            "Team": "H",
        },
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="DK Points")
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    assert lineup["Total DK Points"] > 0
