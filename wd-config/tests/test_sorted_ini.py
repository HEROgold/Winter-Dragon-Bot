"""Every ini file a scope writes lists its sections and each section's keys alphabetically."""

lazy from typing import TYPE_CHECKING


if TYPE_CHECKING:
    lazy from pathlib import Path

    lazy from conftest import BootConfig


SCOPE = """
from pathlib import Path
from wd_config.config import Config

class Scope[T](Config[T]): ...
Scope.bind(Path("scope.ini"))

class Zebra:
    beta = Scope(2)
    alpha = Scope(1)

class apple:
    zeta = Scope("z")
    discount = Scope("100%")

result = {"discount": apple.discount}
"""


def _sections_and_keys(path: Path) -> list[tuple[str, list[str]]]:
    """Read ``path`` as text and return each section header with its keys, in file order."""
    layout: list[tuple[str, list[str]]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("["):
            layout.append((line.strip("[]"), []))
        elif "=" in line:
            layout[-1][1].append(line.split("=", 1)[0].strip())
    return layout


def test_fresh_file_is_written_sorted(boot_config: BootConfig, tmp_path: Path) -> None:
    """Defaults declared out of order land in the new file sorted, sections case-insensitively."""
    boot_config(SCOPE)

    assert _sections_and_keys(tmp_path / "scope.ini") == [
        ("apple", ["discount", "zeta"]),
        ("Zebra", ["alpha", "beta"]),
    ]


def test_existing_file_is_rewritten_sorted_and_keeps_its_values(boot_config: BootConfig, tmp_path: Path) -> None:
    """An unsorted file the operator wrote is sorted on the next write, without losing keys or changing values."""
    boot = boot_config(
        SCOPE,
        files={"scope.ini": "[Zebra]\nbeta = 5\n\n[Middle]\nzz = 1\naa = 2\n\n[apple]\ndiscount = 50%%\n"},
    )

    assert _sections_and_keys(tmp_path / "scope.ini") == [
        ("apple", ["discount", "zeta"]),
        ("Middle", ["aa", "zz"]),
        ("Zebra", ["alpha", "beta"]),
    ]
    assert boot.values["discount"] == "50%"
    assert boot.files["scope.ini"]["Zebra"]["beta"] == "5"
    assert boot.files["scope.ini"]["apple"]["discount"] == "50%%"


def test_runtime_set_keeps_the_file_sorted(boot_config: BootConfig, tmp_path: Path) -> None:
    """Setting a value while running writes the file sorted again, with a newly added section in place."""
    boot_config(
        SCOPE
        + """
class Mango:
    yes = Scope(True)

apple.zeta = "changed"
""",
    )

    assert _sections_and_keys(tmp_path / "scope.ini") == [
        ("apple", ["discount", "zeta"]),
        ("Mango", ["yes"]),
        ("Zebra", ["alpha", "beta"]),
    ]
