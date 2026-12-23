from pathlib import Path

import pytest

from stock_scanner.api_keys import ApiKeyError, read_api_key


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / ".env"
    path.write_text(text)
    return path


def test_the_key_is_read_from_the_file(tmp_path: Path) -> None:
    path = write(tmp_path, "# FIRST_KEY=comment\n\nOTHER=x\nFIRST_KEY = 'abc=1' \nEMPTY=\n")
    assert read_api_key("FIRST_KEY", path, {}) == "abc=1"
    assert read_api_key("OTHER", path, {}) == "x"


def test_the_environment_goes_before_the_file(tmp_path: Path) -> None:
    path = write(tmp_path, "FIRST_KEY=file\n")
    assert read_api_key("FIRST_KEY", path, {"FIRST_KEY": "process"}) == "process"
    assert read_api_key("FIRST_KEY", path, {"FIRST_KEY": " "}) == "file"


@pytest.mark.parametrize("text", [None, "", "FIRST_KEY=\n", "#FIRST_KEY=abc\n"])
def test_a_missing_key_says_what_to_set_and_where(tmp_path: Path, text: str | None) -> None:
    path = tmp_path / ".env" if text is None else write(tmp_path, text)
    with pytest.raises(ApiKeyError) as error:
        read_api_key("FIRST_KEY", path, {})
    assert "FIRST_KEY is not set" in str(error.value)
    assert str(path) in str(error.value)


@pytest.mark.parametrize("key", ["se cret", "secrét", "sec\x07ret"])
def test_an_unusable_key_is_refused_without_quoting_it(tmp_path: Path, key: str) -> None:
    with pytest.raises(ApiKeyError) as error:
        read_api_key("FIRST_KEY", write(tmp_path, f"FIRST_KEY={key}\n"), {})
    assert key not in str(error.value)
