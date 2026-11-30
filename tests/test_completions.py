from __future__ import annotations

from typing import Any

from hexhound.interface.completions import completion_candidates, run_completions


def test_root_completion_candidates() -> None:
    assert completion_candidates(["vi"]) == ["view"]
    assert "completions" in completion_candidates([""])
    assert completion_candidates(["cloud"]) == []


def test_view_flag_candidates() -> None:
    assert {"--port", "--host", "--no-open"} <= set(completion_candidates(["view", "--"]))
    assert completion_candidates(["view", "--port", ""]) == []


def test_shell_completion_scripts_are_generated(capsys: Any) -> None:
    for shell in ("zsh", "bash", "fish"):
        assert run_completions([shell]) == 0
        assert "completions --candidates" in capsys.readouterr().out


def test_completion_does_not_offer_flags_while_an_option_value_is_empty() -> None:
    assert completion_candidates(["view", "--host", ""]) == []


def test_run_name_completion(tmp_path: Any, monkeypatch: Any) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "hexhound_runs" / "run-1").mkdir(parents=True)
    (tmp_path / "hexhound_runs" / "run-2").mkdir()
    assert completion_candidates(["view", "run-"]) == ["run-1", "run-2"]
