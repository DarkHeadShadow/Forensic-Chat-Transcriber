"""A saját Python kód dokumentáltságának ellenőrzése, külső eszköz nélkül.

Ellenőrzött követelmény:
    plan.md 13. szakasz: minden modulnak fájlfejléc-docstringje, minden
    osztálynak, függvénynek és metódusnak (a privát segédfüggvényeknek is)
    docstringje van. Hiányos dokumentációval a mérföldkő nem zárható le.

Indoklás:
    A ruff ``D`` szabálycsoportja ugyanezt ellenőrzi, de a ruff telepítése
    jóváhagyásra vár. Ez a teszt csak a standard ``ast`` modult használja,
    így telepítés nélkül, offline is fut; a ruff bevezetése után is hasznos
    másodlagos védelem marad.

Előfeltételek:
    A ``src/engine/fct_engine`` és a ``tests`` mappák a repository gyökerében.

Várt eredmény:
    Egyetlen hiányzó docstring sincs; hiba esetén a lista fájl:sor pontossággal
    megnevezi a hiányzó elemeket.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

#: A repository gyökere.
REPO_ROOT = Path(__file__).resolve().parents[2]

#: Az ellenőrzött saját forráskönyvtárak (generált/külső kód nem tartozik ide).
CHECKED_DIRS = (REPO_ROOT / "src" / "engine" / "fct_engine", REPO_ROOT / "tests")


def missing_docstrings(path: Path) -> list[str]:
    """Felsorolja egy Python fájl dokumentálatlan elemeit.

    Args:
        path: Az elemzendő ``.py`` fájl.

    Returns:
        ``"fájl:sor elemnév"`` alakú bejegyzések listája; üres, ha minden
        modul, osztály és függvény dokumentált.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    rel = path.relative_to(REPO_ROOT).as_posix()
    problems: list[str] = []
    if ast.get_docstring(tree) is None:
        problems.append(f"{rel}:1 <modul>")
    # Az ast.walk a beágyazott (pl. lezárt) függvényeket is bejárja, így
    # azoknak is kötelező a docstring.
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            if ast.get_docstring(node) is None:
                problems.append(f"{rel}:{node.lineno} {node.name}")
    return problems


class DocstringCoverageTest(unittest.TestCase):
    """Minden saját Python elem dokumentált."""

    def test_no_missing_docstrings(self) -> None:
        """Egyetlen modulból, osztályból vagy függvényből sem hiányzik a docstring."""
        files = sorted(p for d in CHECKED_DIRS for p in d.rglob("*.py"))
        self.assertTrue(files, "Nem található ellenőrizhető Python fájl.")
        problems = [item for f in files for item in missing_docstrings(f)]
        self.assertEqual(problems, [], "Dokumentálatlan elemek:\n" + "\n".join(problems))


if __name__ == "__main__":
    unittest.main()
