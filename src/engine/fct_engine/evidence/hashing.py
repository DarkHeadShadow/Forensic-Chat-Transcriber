"""Streaming hash-számítás és hash-elő másolás.

Cél:
    Bizonyítékfájlok SHA-256 (és opcionálisan SHA-512) lenyomatának
    számítása úgy, hogy a fájl soha ne kerüljön egészben memóriába
    (plan.md 5. és 6.1 szakasz: streaming feldolgozás).

Felelősség:
    - :func:`hash_file`: csak olvas, blokkonként.
    - :func:`copy_and_hash`: egyetlen olvasási menetben másol és hash-el;
      a célfájlt kizárólagosan hozza létre (meglévőt soha nem ír felül).

Korlátozások:
    A forrást kizárólag ``rb`` módban nyitjuk meg. A memóriahasználat a
    blokkmérettel arányos, nem a fájlmérettel.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

#: Alapértelmezett olvasási blokkméret (1 MiB): nagy videóknál is kevés
#: rendszerhívás, közben elhanyagolható memória.
DEFAULT_CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True)
class FileDigest:
    """Egy fájl lenyomata.

    Attributes:
        size_bytes: A ténylegesen beolvasott bájtok száma.
        sha256: SHA-256, kisbetűs hex.
        sha512: SHA-512, kisbetűs hex, vagy ``None``, ha nem kértük.
    """

    size_bytes: int
    sha256: str
    sha512: str | None


def hash_stream(
    stream: BinaryIO,
    *,
    with_sha512: bool = False,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    sink: Callable[[bytes], object] | None = None,
) -> FileDigest:
    """Blokkonként beolvas egy bináris folyamot és kiszámítja a lenyomatát.

    Args:
        stream: Olvasásra nyitott bináris folyam.
        with_sha512: Számoljon-e SHA-512-t is.
        chunk_size: Blokkméret bájtban (> 0).
        sink: Opcionális fogadó, amely minden blokkot megkap (pl. másoláshoz).

    Returns:
        A folyam lenyomata.

    Raises:
        ValueError: Nem pozitív blokkméret esetén.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    sha256 = hashlib.sha256()
    sha512 = hashlib.sha512() if with_sha512 else None
    size = 0
    while chunk := stream.read(chunk_size):
        sha256.update(chunk)
        if sha512 is not None:
            sha512.update(chunk)
        if sink is not None:
            sink(chunk)
        size += len(chunk)
    return FileDigest(
        size_bytes=size,
        sha256=sha256.hexdigest(),
        sha512=sha512.hexdigest() if sha512 is not None else None,
    )


def hash_file(
    path: Path, *, with_sha512: bool = False, chunk_size: int = DEFAULT_CHUNK_SIZE
) -> FileDigest:
    """Kiszámítja egy fájl lenyomatát, csak olvasva.

    Args:
        path: A fájl útvonala.
        with_sha512: Számoljon-e SHA-512-t is.
        chunk_size: Blokkméret bájtban.

    Returns:
        A fájl lenyomata.
    """
    with path.open("rb") as handle:
        return hash_stream(handle, with_sha512=with_sha512, chunk_size=chunk_size)


def copy_and_hash(
    source: Path,
    destination: Path,
    *,
    with_sha512: bool = False,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> FileDigest:
    """Átmásolja a forrást a célba, és közben kiszámítja a forrás lenyomatát.

    A cél ``"xb"`` móddal (kizárólagos létrehozás) nyílik: ha már létezik,
    ``FileExistsError`` keletkezik, így véletlen felülírás nem lehetséges.
    A másolás végén ``fsync`` biztosítja, hogy az adat ténylegesen lemezre
    kerüljön, mielőtt a hívó a másolatot véglegesíti.

    Args:
        source: A forrásfájl (csak olvasva).
        destination: A még nem létező célfájl.
        with_sha512: Számoljon-e SHA-512-t is.
        chunk_size: Blokkméret bájtban.

    Returns:
        A *forrásból beolvasott* adatfolyam lenyomata. A másolat helyességét
        a hívónak külön, független olvasással kell igazolnia.
    """
    with source.open("rb") as src, destination.open("xb") as dst:
        digest = hash_stream(src, with_sha512=with_sha512, chunk_size=chunk_size, sink=dst.write)
        dst.flush()
        os.fsync(dst.fileno())
    return digest
