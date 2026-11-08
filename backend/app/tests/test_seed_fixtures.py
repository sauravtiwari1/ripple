"""Fixture PDFs are rewritten only when their bytes change (a Windows file-lock flake fix)."""

import os

import pytest

from app import seed


def test_identical_bytes_are_not_rewritten(tmp_path):
    target = tmp_path / "quote.pdf"
    assert seed.write_if_changed(target, b"%PDF-1.4 one") is True
    before = target.stat().st_mtime_ns
    assert seed.write_if_changed(target, b"%PDF-1.4 one") is False
    assert target.stat().st_mtime_ns == before
    assert seed.write_if_changed(target, b"%PDF-1.4 two") is True
    assert target.read_bytes() == b"%PDF-1.4 two"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["quote.pdf"]  # no temp file left


def test_a_busy_file_is_retried_then_reported(tmp_path, monkeypatch):
    target = tmp_path / "quote.pdf"
    calls = {"n": 0}
    real_replace = os.replace

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError("held by another process")
        real_replace(src, dst)

    monkeypatch.setattr(seed.time, "sleep", lambda _s: None)
    monkeypatch.setattr(seed.os, "replace", flaky)
    assert seed.write_if_changed(target, b"data") is True
    assert target.read_bytes() == b"data" and calls["n"] == 3

    monkeypatch.setattr(seed.os, "replace", lambda *_a: (_ for _ in ()).throw(PermissionError()))
    with pytest.raises(PermissionError):
        seed.write_if_changed(target, b"other")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["quote.pdf"]


def test_reseeding_leaves_the_committed_fixtures_untouched():
    files = {name: (seed.SAMPLES / name) for name in
             ("rha_quote.pdf", "poisoned_quote.pdf", "restricted_receipt.pdf")}  # fmt: skip
    before = {name: (p.read_bytes(), p.stat().st_mtime_ns) for name, p in files.items()}
    seed.pdf(files["rha_quote.pdf"])
    seed.pdf(files["poisoned_quote.pdf"], poisoned=True)
    seed.pdf(files["restricted_receipt.pdf"], receipt=True)
    after = {name: (p.read_bytes(), p.stat().st_mtime_ns) for name, p in files.items()}
    assert after == before
