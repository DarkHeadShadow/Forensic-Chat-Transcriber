"""A streaming hash-számítás egységtesztjei.

Ellenőrzött követelmények (plan.md 5. és 9. szakasz, M1):
    - „Ismert hash”: szabványos tesztvektorokon a SHA-256/SHA-512 helyes.
    - Streaming: a blokkhatárok nem befolyásolják az eredményt.
    - A másolás soha nem írhat felül meglévő fájlt.

Előfeltételek: nincs (csak standard könyvtár és ideiglenes mappa).
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from fct_engine.evidence.hashing import copy_and_hash, hash_file, hash_stream

#: FIPS 180-2 tesztvektor: SHA-256("abc").
SHA256_ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
#: FIPS 180-2 tesztvektor: SHA-512("abc").
SHA512_ABC = (
    "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a"
    "2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f"
)
#: SHA-256 üres bemenetre.
SHA256_EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def test_known_vectors(tmp_path: Path) -> None:
    """Ismert bemenetre a szabványos SHA-256 és SHA-512 értéket kapjuk."""
    path = tmp_path / "abc.bin"
    path.write_bytes(b"abc")
    digest = hash_file(path, with_sha512=True)
    assert digest.sha256 == SHA256_ABC
    assert digest.sha512 == SHA512_ABC
    assert digest.size_bytes == 3


def test_sha512_optional(tmp_path: Path) -> None:
    """SHA-512 csak kérésre készül; alapértelmezésben ``None``."""
    path = tmp_path / "abc.bin"
    path.write_bytes(b"abc")
    assert hash_file(path).sha512 is None


def test_empty_stream() -> None:
    """Üres folyam lenyomata az üres bemenet szabványos hash-e, méret 0."""
    digest = hash_stream(io.BytesIO(b""))
    assert (digest.sha256, digest.size_bytes) == (SHA256_EMPTY, 0)


@pytest.mark.parametrize("chunk_size", [1, 2, 3, 7, 64, 1024 * 1024])
def test_chunk_size_does_not_change_result(chunk_size: int) -> None:
    """Bármely blokkméretnél (határesetek is) azonos a lenyomat."""
    data = bytes(range(256)) * 37 + b"x"
    expected = hash_stream(io.BytesIO(data), chunk_size=len(data) + 1)
    assert hash_stream(io.BytesIO(data), chunk_size=chunk_size) == expected


def test_invalid_chunk_size() -> None:
    """Nem pozitív blokkméret programozási hiba (ValueError)."""
    with pytest.raises(ValueError):
        hash_stream(io.BytesIO(b"a"), chunk_size=0)


def test_copy_and_hash_copies_exactly(tmp_path: Path) -> None:
    """A másolat bájtra azonos, és a visszaadott lenyomat a forrásé."""
    src = tmp_path / "forrás.bin"
    src.write_bytes(b"abc")
    dst = tmp_path / "másolat.bin"
    digest = copy_and_hash(src, dst, chunk_size=2)
    assert dst.read_bytes() == b"abc"
    assert digest.sha256 == SHA256_ABC


def test_copy_never_overwrites(tmp_path: Path) -> None:
    """Meglévő célfájlt a másolás nem írhat felül (FileExistsError)."""
    src = tmp_path / "a.bin"
    src.write_bytes(b"new")
    dst = tmp_path / "b.bin"
    dst.write_bytes(b"old")
    with pytest.raises(FileExistsError):
        copy_and_hash(src, dst)
    assert dst.read_bytes() == b"old"
