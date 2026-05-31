"""
Shared pytest fixtures for the attendance-system test suite.

Every test that touches the workbook, the ID-card pipeline, or the
`static/` tree gets a clean per-test temp directory mounted as
``database.BASE_DIR``. We rebuild the import-time path constants in
``idcard`` so two tests cannot race on the same on-disk template.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Make the package under test importable when running from any cwd.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """
    Pin every filesystem-bearing module at a fresh tmp dir per test.

    Returns a small handle with the relevant paths so individual tests
    can drop fixtures directly into the right place.
    """
    import database
    import idcard

    # --- database paths ---------------------------------------------------
    monkeypatch.setattr(database, "BASE_DIR", tmp_path, raising=True)
    monkeypatch.setattr(
        database, "_ACTIVE_YEAR_FILE", tmp_path / "active_year.txt",
        raising=True,
    )
    # Force a year file so legacy fallbacks don't kick in.
    db_path = tmp_path / "attendance_test.xlsx"
    (tmp_path / "active_year.txt").write_text(db_path.name, encoding="utf-8")
    # Build a fresh workbook the way init_db does.
    database.create_year_workbook("2025-2026") if False else None
    # init_db creates the workbook AND ensures Calendar / Settings sheets
    database.init_db()

    # --- idcard paths ----------------------------------------------------
    static_dir = tmp_path / "static"
    template_dir = static_dir / "id_templates"
    photos_dir   = static_dir / "student_photos"
    template_dir.mkdir(parents=True, exist_ok=True)
    photos_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(idcard, "_STATIC_DIR",       static_dir,   raising=True)
    monkeypatch.setattr(idcard, "_TEMPLATE_DIR",     template_dir, raising=True)
    monkeypatch.setattr(idcard, "_PHOTOS_DIR",       photos_dir,   raising=True)
    monkeypatch.setattr(idcard, "_CONFIG_PATH",
                        template_dir / "config.json", raising=True)
    monkeypatch.setattr(idcard, "_LEGACY_TEMPLATE",
                        static_dir / "idcard_template.png", raising=True)

    # Plain object — class bodies don't capture function-scope locals,
    # so we attach attributes after instantiation.
    class _Handle: ...
    h = _Handle()
    h.root         = tmp_path
    h.db_path      = database.get_db_path()
    h.template_dir = template_dir
    h.photos_dir   = photos_dir
    h.config_path  = template_dir / "config.json"
    return h


@pytest.fixture
def sample_student() -> dict:
    return {
        "StudentID":   "S0001",
        "Name":        "Aanya Iyer",
        "Class":       "10-A",
        "ParentName":  "Karthik Iyer",
        "Phone":       "+1 555 123 4567",
        "ParentEmail": "karthik@example.com",
        "DateOfBirth": "2010-04-12",
    }


@pytest.fixture
def add_student_to_workbook(isolated_env, sample_student):
    """
    Append sample_student to the Students sheet so renders that pull
    StudentID / Name from the workbook find it.
    """
    import students
    students.add_student(students.validate_student({**sample_student}))
    return sample_student
