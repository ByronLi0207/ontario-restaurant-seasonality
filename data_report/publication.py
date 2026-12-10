"""Make complete versions available through one atomic pointer."""

import json
import os
from contextlib import contextmanager
from pathlib import Path
from shutil import rmtree
from tempfile import TemporaryDirectory
from time import sleep
from uuid import uuid4


def generation_from_latest(output_root):
    output_root = output_root.resolve()
    pointer = json.loads((output_root / "latest.json").read_text(encoding="utf-8"))
    relative = pointer.get("generation") if isinstance(pointer, dict) else None
    if not isinstance(relative, str):
        raise ValueError("The latest pointer must name a generation")
    generation = (output_root / relative).resolve()
    if generation.parent != output_root / "runs" or not generation.is_dir():
        raise ValueError("The generation must be a direct directory within runs")
    return generation


def release_directory(path):
    """Accept a release pointer root or an already resolved directory."""
    return generation_from_latest(path) if (path / "latest.json").exists() else path


def _replace_pointer(pending, latest):
    # Windows refuses a replace while another writer is replacing the same file.
    for attempt in range(20):
        try:
            os.replace(pending, latest)
            return
        except PermissionError:
            if attempt == 19:
                raise
            sleep(0.05)


@contextmanager
def stage_generation(output_root, expected_files):
    """Yield a scratch directory and final path, then publish the complete files."""
    runs = output_root / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    generation = runs / uuid4().hex
    latest = output_root / "latest.json"
    with TemporaryDirectory(prefix=".build-", dir=output_root) as scratch:
        bundle = Path(scratch) / "bundle"
        yield bundle, generation
        for name in expected_files:
            artifact = bundle / name
            if not artifact.is_file() or artifact.stat().st_size == 0:
                raise ValueError(f"Missing or empty report artifact: {name}")
        pending = bundle.parent / latest.name
        pointer = {"generation": generation.relative_to(output_root).as_posix()}
        pending.write_text(json.dumps(pointer) + "\n", encoding="utf-8")

        # Readers can continue using an earlier complete directory after a rerun.
        bundle.rename(generation)
        try:
            _replace_pointer(pending, latest)
        except OSError:
            rmtree(generation, ignore_errors=True)
            raise
