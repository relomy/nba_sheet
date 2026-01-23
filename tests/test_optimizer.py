from services.implementations.optimizer import Optimizer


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
    constraints = {"PG": 1, "SG": 1, "SF": 1, "PF": 1, "C": 1, "G": 1, "F": 1, "UTIL": 1}
    optimizer = Optimizer(players, constraints, scoring_metric="DK Points")
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    assert len(lineup["Lineup"]) == 8
