import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event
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
    assert 'id="figure-3"' in (generation / "pdf/chart-data.html").read_text(encoding="utf-8")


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
    assert cli.main(["--report", "--snapshot", "--output-dir", str(tmp_path)]) == 1
    assert "simulated pointer write failure" in capsys.readouterr().err
    assert _latest(tmp_path) == first
    _check_generation(first, "first")
    assert list((tmp_path / "runs").iterdir()) == [first]
    assert not list(tmp_path.glob(".build-*"))


def test_archive_checksum_mismatch_keeps_previous_generation(tmp_path, renderer, monkeypatch, capsys):
    cli._build(tmp_path, snapshot=True)
    first = _latest(tmp_path)
    dataset = cli.load_snapshot(cli.SNAPSHOT_DIRECTORY)
    monkeypatch.setattr(cli, "load_live_with_archive", lambda: (dataset, b"different archive"))

    assert cli.main(["--report", "--save-source-zip", "--output-dir", str(tmp_path)]) == 1
    assert "Source archive checksum" in capsys.readouterr().err
    assert _latest(tmp_path) == first
    _check_generation(first, "first")
    assert list((tmp_path / "runs").iterdir()) == [first]
    assert not list(tmp_path.glob(".build-*"))


def test_concurrent_writers_publish_only_complete_generations(tmp_path, renderer, monkeypatch):
    replace = cli.os.replace
    waiting = Barrier(2, timeout=5)
    waited = set()

    def synchronized_commit(source, destination):
        # Each writer waits once, so a retried replace does not wait for a partner that has left.
        if destination == tmp_path / "latest.json" and source not in waited:
            waited.add(source)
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


@pytest.mark.parametrize(
    ("custom_cache", "ignore_system_fonts", "expected_ignore"),
    [(False, None, "1"), (False, "", ""), (True, None, None)],
)
def test_report_reruns_reuse_font_cache_and_honor_overrides(
    tmp_path, renderer, monkeypatch, custom_cache, ignore_system_fonts, expected_ignore,
):
    output = tmp_path / "reports"
    expected_cache = tmp_path / "custom-cache" if custom_cache else output / ".matplotlib"
    if not custom_cache and ignore_system_fonts == "":
        expected_cache = output / ".matplotlib" / "system-fonts"
    monkeypatch.delenv("MPLCONFIGDIR")
    if custom_cache:
        monkeypatch.setenv("MPLCONFIGDIR", str(expected_cache))
    monkeypatch.delenv("MPL_IGNORE_SYSTEM_FONTS", raising=False)
    if ignore_system_fonts is not None:
        monkeypatch.setenv("MPL_IGNORE_SYSTEM_FONTS", ignore_system_fonts)

    write_reports = renderer.write_reports
    cache_hits = []

    def check_font_cache(*args):
        cache = Path(os.environ["MPLCONFIGDIR"])
        cache.mkdir(parents=True, exist_ok=True)
        font_list = cache / "fontlist-test.json"
        cache_hits.append(font_list.is_file())
        font_list.touch()
        assert os.getenv("MPL_IGNORE_SYSTEM_FONTS") == expected_ignore
        write_reports(*args)

    monkeypatch.setattr(renderer, "write_reports", check_font_cache)
    for _ in range(2):
        cli._build(output, snapshot=True)
        _check_generation(_latest(output), "first")
        assert os.getenv("MPLCONFIGDIR") == (str(expected_cache) if custom_cache else None)
        assert os.getenv("MPL_IGNORE_SYSTEM_FONTS") == ignore_system_fonts

    assert cache_hits == [False, True]
    assert (expected_cache / "fontlist-test.json").is_file()


def test_concurrent_renders_keep_each_matplotlib_environment_scope(tmp_path, renderer, monkeypatch):
    monkeypatch.delenv("MPLCONFIGDIR")
    first_rendering = Event()
    second_requested = Event()
    second_rendering = Event()
    finish_first = Event()
    observed = {}

    def write_reports(results, provenance, pdf_dir, preview):
        name = pdf_dir.parent.name
        observed[name] = os.environ["MPLCONFIGDIR"]
        if name == "first":
            first_rendering.set()
            assert finish_first.wait(timeout=10)
        else:
            second_rendering.set()

    def render_second():
        second_requested.set()
        cli._render(tmp_path / "second", tmp_path / "second-cache", {}, {})

    monkeypatch.setattr(renderer, "write_reports", write_reports)
    with ThreadPoolExecutor(max_workers=2) as writers:
        first = writers.submit(cli._render, tmp_path / "first", tmp_path / "first-cache", {}, {})
        assert first_rendering.wait(timeout=10)
        second = writers.submit(render_second)
        try:
            assert second_requested.wait(timeout=10)
            second_rendering.wait(timeout=0.2)
        finally:
            finish_first.set()
        first.result(timeout=10)
        second.result(timeout=10)

    assert observed == {
        "first": str((tmp_path / "first-cache").resolve()),
        "second": str((tmp_path / "second-cache").resolve()),
    }
    assert "MPLCONFIGDIR" not in os.environ
