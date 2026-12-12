import pyomo.environ as pyo
from pyomo.opt import TerminationCondition

from app.services.optimization import (
    SOLVER_NAME,
    _build_weighted_assignment_model,
    _extract_solution,
    _pareto_points,
    _solve_once,
)


def test_pareto_frontier_discards_dominated_points_and_keeps_tradeoffs() -> None:
    points = [
        {"coverage": 3, "compatibility_score_sum": "200"},
        {"coverage": 2, "compatibility_score_sum": "210"},
        {"coverage": 1, "compatibility_score_sum": "150"},
        {"coverage": 0, "compatibility_score_sum": "0"},
    ]

    frontier = _pareto_points(points)

    assert frontier == [
        {"coverage": 2, "compatibility_score_sum": "210"},
        {"coverage": 3, "compatibility_score_sum": "200"},
    ]


def test_weighted_objective_exposes_coverage_compatibility_tradeoff() -> None:
    pairs = [
        {"student_id": 1, "vacancy_id": 1, "score": 100},
        {"student_id": 1, "vacancy_id": 2, "score": 1},
        {"student_id": 2, "vacancy_id": 1, "score": 1},
    ]
    model = _build_weighted_assignment_model(
        pairs,
        vacancy_capacities={1: 1, 2: 1},
        assignment_upper_bound=2,
    )
    solver = pyo.SolverFactory(SOLVER_NAME)
    assert solver.available(exception_flag=False)

    model.coverage_weight.set_value(0)
    model.compatibility_weight.set_value(1)
    compatibility_result = _solve_once(solver, model, 10)
    assert compatibility_result.solver.termination_condition == TerminationCondition.optimal
    compatibility_solution = _extract_solution(model)
    assert len(compatibility_solution) == 1
    assert pairs[compatibility_solution[0]]["score"] == 100

    model.coverage_weight.set_value(1)
    model.compatibility_weight.set_value(0)
    coverage_result = _solve_once(solver, model, 10)
    assert coverage_result.solver.termination_condition == TerminationCondition.optimal
    coverage_solution = _extract_solution(model)
    assert len(coverage_solution) == 2
    assert sum(pairs[index]["score"] for index in coverage_solution) == 2
