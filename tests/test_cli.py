import sys

import pytest

from app.detector.__main__ import main


def test_cli_summary(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["app.detector", "samples/password_request.txt"])
    main()
    output = capsys.readouterr().out
    assert "15/100 (Low)" in output
    assert "+15 Password request [Content]" in output
    assert "Unavailable: Executable attachment" in output
    assert "Heuristic" in output


@pytest.mark.parametrize("path", ["samples/missing.eml", "README.md"])
def test_cli_error(monkeypatch, capsys, path):
    monkeypatch.setattr(sys, "argv", ["app.detector", path])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "error:" in capsys.readouterr().err
