"""Phase 7 unit & integration tests for python/batch_runner.py and colab/run_colab_scoring.ipynb."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

import batch_runner as br
from sdkb_io import HEADER_SIZE, RECORD_SIZE, iter_records, write_sdkb

REPO_ROOT = Path(__file__).resolve().parents[2]
GOLDEN_SDKB = REPO_ROOT / "golden" / "golden_2000.sdkb"
COLAB_NB = REPO_ROOT / "colab" / "run_colab_scoring.ipynb"


def _find_cpp_scorer() -> Path | None:
    for rel in ("cpp/build/sudoku-scorer.exe", "cpp/build/sudoku-scorer"):
        p = REPO_ROOT / rel
        if p.is_file():
            return p
    return None


def _write_subset_shard(dst: Path, start: int, count: int, *, dedup_mode: int = 0, flags: int = 1) -> None:
    recs = []
    for idx, r in enumerate(iter_records(GOLDEN_SDKB)):
        if idx < start:
            continue
        recs.append(r)
        if len(recs) >= count:
            break
    write_sdkb(dst, recs, dedup_mode=dedup_mode, flags=flags, zero_payload=True)


def test_colab_notebook_structure_and_python_syntax() -> None:
    assert COLAB_NB.is_file(), f"Missing Colab notebook: {COLAB_NB}"
    nb = json.loads(COLAB_NB.read_text(encoding="utf-8"))

    assert nb["nbformat"] == 4
    assert nb["metadata"]["kernelspec"]["name"] == "python3"
    assert len(nb["cells"]) == 8

    all_code = []
    for i, cell in enumerate(nb["cells"]):
        src = "".join(cell["source"])
        assert src.strip(), f"Cell {i} is empty"
        if cell["cell_type"] == "code":
            # Strip any Colab magic lines if ever added, then verify valid Python AST
            clean = "\n".join(
                line for line in src.splitlines() if not line.lstrip().startswith(("%", "!"))
            )
            ast.parse(clean, filename=f"{COLAB_NB.name}#cell_{i}")
            all_code.append(src)

    joined = "\n".join(all_code)
    assert 'REPO_SOURCE = "git"' in joined
    assert "VERIFY_ORACLE = True" in joined
    assert "nvidia-smi" in joined
    assert "ALLOW_GPU" in joined
    assert '"-O3"' in joined and '"-march=native"' in joined and '"-std=c++20"' in joined
    assert '"-pthread"' in joined
    for src_name in (
        "solver.cpp",
        "sdkb.cpp",
        "tier1.cpp",
        "tier2.cpp",
        "tier3.cpp",
        "tier4.cpp",
        "engine.cpp",
    ):
        assert src_name in joined, f"Missing {src_name} in Colab g++ compile list"
    assert "test_parity" in joined
    assert "verify-parity" in joined
    assert "batch_runner.py" in joined
    assert '"score"' in joined and '"summarize"' in joined and '"verify"' in joined


@pytest.mark.skipif(_find_cpp_scorer() is None, reason="C++20 sudoku-scorer binary not built")
def test_score_resume_corrupt_recovery_overwrite_guard_and_summarize(tmp_path: Path) -> None:
    scorer_bin = _find_cpp_scorer()
    assert scorer_bin is not None

    in_dir = tmp_path / "in_shards"
    out_dir = tmp_path / "out_shards"
    work_dir = tmp_path / "work"
    in_dir.mkdir()

    shard_a = in_dir / "bank_000.sdkb"
    shard_b = in_dir / "bank_001.sdkb"
    _write_subset_shard(shard_a, start=0, count=12, dedup_mode=0, flags=1)
    _write_subset_shard(shard_b, start=20, count=10, dedup_mode=0, flags=0)

    # 1. Overwrite guard: output_dir == input_dir MUST fail fast
    with pytest.raises(ValueError, match="Refusing to overwrite input shard"):
        br.main(
            [
                "score",
                "--scorer",
                str(scorer_bin),
                "--input",
                str(in_dir),
                "--output-dir",
                str(in_dir),
                "--threads",
                "2",
            ]
        )

    # 2. First full sharded run (oracle ON by default)
    rc = br.main(
        [
            "score",
            "--scorer",
            str(scorer_bin),
            "--input",
            str(in_dir),
            "--output-dir",
            str(out_dir),
            "--work-dir",
            str(work_dir),
            "--threads",
            "2",
        ]
    )
    assert rc == 0
    assert (out_dir / "bank_000.sdkb").is_file()
    assert (out_dir / "bank_000.csv").is_file()
    assert (out_dir / "bank_001.sdkb").is_file()
    assert (out_dir / "bank_001.csv").is_file()
    # Local work dir temp files must be cleaned up
    assert list(work_dir.iterdir()) == []

    cp_lines = [
        json.loads(line)
        for line in (out_dir / "checkpoint.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [r["status"] for r in cp_lines] == ["scored", "scored"]
    assert cp_lines[0]["flags"] == 1 and cp_lines[1]["flags"] == 0
    assert cp_lines[0]["oracle_verified"] is True

    # 3. Idempotent resume: second run skips both shards cleanly
    rc2 = br.main(
        [
            "score",
            "--scorer",
            str(scorer_bin),
            "--input",
            str(in_dir),
            "--output-dir",
            str(out_dir),
            "--threads",
            "2",
        ]
    )
    assert rc2 == 0
    cp_lines2 = [
        json.loads(line)
        for line in (out_dir / "checkpoint.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [r["status"] for r in cp_lines2[-2:]] == ["skipped", "skipped"]

    # 4. Corrupt recovery: truncate bank_001.sdkb & plant a leftover .tmp file -> auto re-scores shard 1 only
    (out_dir / "bank_001.sdkb").write_bytes(b"SDKB_TRUNCATED")
    leftover_tmp = out_dir / ".bank_001.sdkb.99999.tmp"
    leftover_tmp.write_bytes(b"stale")

    rc3 = br.main(
        [
            "score",
            "--scorer",
            str(scorer_bin),
            "--input",
            str(in_dir),
            "--output-dir",
            str(out_dir),
            "--threads",
            "2",
        ]
    )
    assert rc3 == 0
    assert not leftover_tmp.exists()
    cp_lines3 = [
        json.loads(line)
        for line in (out_dir / "checkpoint.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [r["status"] for r in cp_lines3[-2:]] == ["skipped", "scored"]

    # 5. Independent verify subcommand passes
    assert br.main(["verify", "--input", str(in_dir), "--output-dir", str(out_dir)]) == 0

    # 6. Summarize + offline threshold preview
    assert (
        br.main(
            [
                "summarize",
                "--output-dir",
                str(out_dir),
                "--preview-thresh",
                "6,4,7",
            ]
        )
        == 0
    )
    summary = json.loads((out_dir / "bank_summary.json").read_text(encoding="utf-8"))
    md_text = (out_dir / "bank_summary.md").read_text(encoding="utf-8")
    assert summary["shard_count"] == 2
    assert summary["total_records"] == 22
    assert sum(summary["final_tier_hist"].values()) == 22
    assert sum(summary["preview_final_tier_hist"].values()) == 22
    assert "Ref: Phase 4 105k Generated Bank" in md_text
    assert "Offline Threshold Preview" in md_text


@pytest.mark.skipif(_find_cpp_scorer() is None, reason="C++20 sudoku-scorer binary not built")
def test_dedup_mode_mismatch_guard_and_single_file_input(tmp_path: Path) -> None:
    scorer_bin = _find_cpp_scorer()
    assert scorer_bin is not None

    in_dir = tmp_path / "mixed"
    out_dir = tmp_path / "out"
    in_dir.mkdir()
    _write_subset_shard(in_dir / "s0.sdkb", start=0, count=5, dedup_mode=0, flags=1)
    _write_subset_shard(in_dir / "s1.sdkb", start=5, count=5, dedup_mode=1, flags=0)

    # Default refuses mixed dedup_mode shards
    with pytest.raises(ValueError, match="Mixed dedup_mode"):
        br.main(
            [
                "score",
                "--scorer",
                str(scorer_bin),
                "--input",
                str(in_dir),
                "--output-dir",
                str(out_dir),
            ]
        )

    # Single-file input works seamlessly without needing a directory
    single_out = tmp_path / "single_out"
    assert (
        br.main(
            [
                "score",
                "--scorer",
                str(scorer_bin),
                "--input",
                str(in_dir / "s1.sdkb"),
                "--output-dir",
                str(single_out),
                "--threads",
                "1",
            ]
        )
        == 0
    )
    assert (single_out / "s1.sdkb").stat().st_size == HEADER_SIZE + 5 * RECORD_SIZE
    assert br.main(["verify", "--input", str(in_dir / "s1.sdkb"), "--output-dir", str(single_out)]) == 0
