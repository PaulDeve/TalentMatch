from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app.core.config import settings


def test_role_seed_migration_has_all_roles_and_reverses(
    monkeypatch, tmp_path: Path
) -> None:
    database_url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    monkeypatch.setattr(settings, "database_url", database_url)
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
    config.set_main_option("sqlalchemy.url", database_url)

    command.upgrade(config, "head")
    engine = create_engine(database_url)
    with engine.connect() as connection:
        roles = set(connection.scalars(text("SELECT name FROM roles")))
        tables = set(
            connection.scalars(
                text("SELECT name FROM sqlite_master WHERE type = 'table'")
            )
        )
    assert roles == {"admin", "coordinator", "company", "student"}
    assert "matching_runs" in tables
    assert "decision_role" in {
        column["name"] for column in inspect(engine).get_columns("assignment_decisions")
    }
    assert "auth_version" in {
        column["name"] for column in inspect(engine).get_columns("users")
    }
    assert "pareto_frontier_analyses" in tables
    assert "optimization_sensitivity_analyses" in tables
    assert "optimization_scenario_comparisons" in tables
    inspector = inspect(engine)
    assert "professional_summary" in {
        column["name"] for column in inspector.get_columns("students")
    }
    assert "published_at" in {
        column["name"] for column in inspector.get_columns("vacancies")
    }
    for table in ("recruitment_applications", "recruitment_invitations"):
        assert not any(
            set(constraint["column_names"]) == {"vacancy_id", "student_id"}
            for constraint in inspector.get_unique_constraints(table)
        )
    assert any(
        set(constraint["column_names"]) == {"vacancy_id", "student_id"}
        for constraint in inspector.get_unique_constraints("recruitment_linkages")
    )

    command.downgrade(config, "base")
    with engine.connect() as connection:
        tables = set(
            connection.scalars(
                text("SELECT name FROM sqlite_master WHERE type = 'table'")
            )
        )
    engine.dispose()
    assert "roles" not in tables
