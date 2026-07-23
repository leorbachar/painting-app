"""Tests for applying the checked-in database migrations."""

from pathlib import Path

from sqlalchemy import inspect

from painting_app import create_app
from painting_app.extensions import db


def test_upgrade_and_downgrade_initial_schema(tmp_path: Path) -> None:
    database_path = tmp_path / "migration.sqlite3"
    app = create_app(
        environment={
            "PAINTING_ENV": "testing",
            "PAINTING_DATABASE_URL": f"sqlite:///{database_path}",
            "PAINTING_ASSET_ROOT": str(tmp_path / "assets"),
            "PAINTING_TEMP_ROOT": str(tmp_path / "tmp"),
        }
    )
    runner = app.test_cli_runner()

    upgrade = runner.invoke(args=["db", "upgrade"])

    assert upgrade.exit_code == 0, upgrade.output
    with app.app_context():
        assert set(inspect(db.engine).get_table_names()) == {
            "alembic_version",
            "project_revisions",
            "projects",
            "regions",
            "sketch_versions",
            "sketches",
        }
        sketch_columns = {
            column["name"] for column in inspect(db.engine).get_columns("sketches")
        }
        assert "published_version_id" in sketch_columns

    downgrade = runner.invoke(args=["db", "downgrade", "base"])

    assert downgrade.exit_code == 0, downgrade.output
    with app.app_context():
        assert inspect(db.engine).get_table_names() == ["alembic_version"]
