import json
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import ModuleType

import pytest

from data_report import __main__ as cli


def _latest(output):
    pointer = json.loads((output / "latest.json").read_text(encoding="utf-8"))
    return output / pointer["generation"]


def _check_generation(generation, marker):
    files = {path.relative_to(generation) for path in generation.rglob("*") if path.is_file()}
    assert files == set(cli.REPORT_FILES)
    assert (generation / "pdf/summary.pdf").read_text(encoding="utf-8") == marker


@pytest.fixture
def renderer(monkeypatch, tmp_path):
    def write_reports(results, provenance, pdf_dir, preview):
        for filename in ("ontario-restaurant-seasonality.pdf", "summary.pdf"):
            if filename != report.omit:
                (pdf_dir / filename).write_text(report.marker, encoding="utf-8")
        preview.write_text(report.marker, encoding="utf-8")

    report = ModuleType("data_report.report")
    report.write_reports = write_reports
    report.marker = "first"
    report.omit = None
    monkeypatch.setitem(sys.modules, "data_report.report", report)
    monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path / "mpl-cache"))
    return report


def test_rerun_switches_to_complete_generation_and_keeps_old_files(tmp_path, renderer, capsys):
    output = tmp_path / "output with spaces"
    cli._build(output, snapshot=True)
    first = _latest(output)

    # An unrelated root entry with an artifact's name must not interfere with a run.
    unrelated = output / "seasonal-profile.csv"
    unrelated.mkdir()
    (unrelated / "keep").touch()

    renderer.marker = "second"
    cli._build(output, snapshot=True)
    second = _latest(output)
    assert first != second
    assert first.parent == second.parent == output / "runs"
    _check_generation(first, "first")
    _check_generation(second, "second")
    assert (unrelated / "keep").is_file()
    assert str(output / "latest.json") in capsys.readouterr().out


def test_missing_artifact_keeps_previous_generation(tmp_path, renderer):
    cli._build(tmp_path, snapshot=True)
    first = _latest(tmp_path)
    renderer.omit = "summary.pdf"

    with pytest.raises(ValueError, match="summary[.]pdf"):
        cli._build(tmp_path, snapshot=True)

    assert _latest(tmp_path) == first
    _check_generation(first, "first")
    assert list((tmp_path / "runs").iterdir()) == [first]
    assert not list(tmp_path.glob(".build-*"))


def test_pointer_write_failure_keeps_previous_generation(tmp_path, renderer, monkeypatch, capsys):
    cli._build(tmp_path, snapshot=True)
    first = _latest(tmp_path)
    replace = cli.os.replace

    def fail_commit(source, destination):
        if destination == tmp_path / "latest.json":
            generation = tmp_path / json.loads(source.read_text(encoding="utf-8"))["generation"]
            _check_generation(generation, "second")
            raise OSError("simulated pointer write failure")
        return replace(source, destination)

    renderer.marker = "second"
    monkeypatch.setattr(cli.os, "replace", fail_commit)
    assert cli.main(["--snapshot", "--output-dir", str(tmp_path)]) == 1
    assert "simulated pointer write failure" in capsys.readouterr().err
    assert _latest(tmp_path) == first
    _check_generation(first, "first")
    assert list((tmp_path / "runs").iterdir()) == [first]
    assert not list(tmp_path.glob(".build-*"))


def test_concurrent_writers_publish_only_complete_generations(tmp_path, renderer, monkeypatch):
    replace = cli.os.replace
    waiting = Barrier(2, timeout=5)

    def synchronized_commit(source, destination):
        if destination == tmp_path / "latest.json":
            generation = tmp_path / json.loads(source.read_text(encoding="utf-8"))["generation"]
            _check_generation(generation, "first")
            waiting.wait()
        return replace(source, destination)

    monkeypatch.setattr(cli.os, "replace", synchronized_commit)
    with ThreadPoolExecutor(max_workers=2) as writers:
        builds = [writers.submit(cli._build, tmp_path, True) for _ in range(2)]
        for build in builds:
            build.result(timeout=10)

    generations = list((tmp_path / "runs").iterdir())
    assert len(generations) == 2
    assert _latest(tmp_path) in generations
    for generation in generations:
        _check_generation(generation, "first")
