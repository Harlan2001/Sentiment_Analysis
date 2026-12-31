"""用测试库验证研报、图表和对话附件各自的可见范围。"""

import pytest

from backend.repositories.file_library_repository import FileLibraryRepository
from backend.repositories.workbench_repository import WorkbenchNotFoundError
from backend.research_report import constants

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("owner", [None, "web", "alice", "admin"])
def test_reports_and_figures_obey_ownership(mysql_conn, clean_tables, tmp_path, monkeypatch, owner):
    clean_tables("report_figure", "research_report")
    monkeypatch.setattr(constants, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(constants, "FIGURE_ROOT", tmp_path)
    report = tmp_path / "test.pdf"
    image = tmp_path / "test.png"
    report.write_bytes(b"test report")
    image.write_bytes(b"test figure")
    with mysql_conn.cursor() as cursor:
        cursor.execute(
            """INSERT INTO research_report (title, file_path, file_hash, uploaded_by)
               VALUES ('研报', %s, 'test-hash', %s)""",
            (report.name, owner),
        )
        report_id = str(cursor.lastrowid)
        cursor.execute(
            """INSERT INTO report_figure (report_id, page_number, figure_order, image_path)
               VALUES (%s, 2, 1, %s)""",
            (report_id, image.name),
        )
        figure_id = str(cursor.lastrowid)
    mysql_conn.commit()

    repo = FileLibraryRepository()
    for user in ("admin", "alice", "bob"):
        for source, identifier, name, path in [
            ("research_report", report_id, "研报.pdf", report),
            ("research_figure", figure_id, "研报图表-2-1.png", image),
        ]:
            if user == owner or (user == "admin" and owner in (None, "web")):
                assert repo.resolve_file(user, source, identifier, for_chat=False) == (name, path)
            else:
                with pytest.raises(WorkbenchNotFoundError):
                    repo.resolve_file(user, source, identifier, for_chat=False)
        if user == owner:
            assert repo.read_for_chat(user, "research_report", report_id) == (
                "研报.pdf",
                b"test report",
            )
        else:
            with pytest.raises(WorkbenchNotFoundError):
                repo.read_for_chat(user, "research_report", report_id)
