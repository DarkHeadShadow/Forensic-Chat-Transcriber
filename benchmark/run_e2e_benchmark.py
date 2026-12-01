"""Végponttól végpontig tartó benchmark szintetikus messenger-videókon (M8, M9).

Cél (plan.md 10. szakasz):
    Független tesztkészleten mérni a teljes láncot (képkocka → layout → OCR →
    rekonstrukció) üzenetszinten: CER/WER (nyers és normalizált), üzenet-
    precision és -recall, téves összevonás és szétválasztás, sorrend-, irány-
    és időpontosság, forráslefedettség, futásidő és csúcsmemória – mindenhol
    számlálóval/nevezővel és 95%-os Wilson-intervallummal.

Adatkészletek (``--messenger``, ``--dataset-version``; alapértelmezés a legújabb):
    - ``signal`` → ``e2e-v1`` (M8; mag: 8000 + sorszám), profil ``signal-android``;
    - ``whatsapp`` → ``e2e-whatsapp-v1`` (M9; mag: 9000 + sorszám) és
      ``e2e-whatsapp-v2`` (M9 második kör; mag: 9100 + sorszám), valamint
      ``e2e-whatsapp-v3`` (M9 harmadik kör; mag: 9200 + sorszám), profil
      ``whatsapp-android``;
    - ``viber`` → ``e2e-viber-v1`` (M9; mag: 9500 + sorszám) és
      ``e2e-viber-v2`` (M9 második kör; mag: 9600 + sorszám), valamint
      ``e2e-viber-v3`` (M9 harmadik kör; mag: 9700 + sorszám), profil
      ``viber-android``.
    A v1 vak részhalmaz hibáit diagnosztizáltuk, ezért a javítások független
    mérése az új, korábban sosem futtatott v2 készleten történt. A harmadik
    kör a v2 hangolási részén hangolt, a független mérés a v3 készleten volt.
    Adapterenként külön készlet (plan.md M9). Mindegyik 30 determinisztikus
    videó, a fejlesztés során használt magoktól elkülönítve. Videónként
    változik: felbontás (720 / 1080 / 1440 px széles), téma, betűméret,
    csoport, magyar/angol szöveg, idézet-reakció-csatolmány, teljes dátum, két azonos „OK” buborék,
    görgetési minta (le, le-fel, megállásokkal, gyors). Felosztás videónként:
    a sorszám szerinti minden harmadik videó VAK (blind), a többi hangolási
    (tuning) – egy videó képkockái soha nem kerülnek két részbe.

Ground truth:
    A generátor képkockánként megadja, melyik üzenet buboréka látszik, hol és
    mennyire (``TruthBubble.message_index``). Üzenetenként: szöveg, sorrend,
    irány, idő, látható képkocka-intervallum, befoglalók, „teljesen látszott-e”.
    A ground truth gépi (nem emberi annotáció) – „single-source synthetic”
    kategória; a plan.md szerinti két független emberi ellenőrző valódi
    mintánál szükséges.

Párosítás (forrás alapján, nem szöveg alapján):
    A rekonstruált üzenet forrás-observationjeit a kiválasztott képkocka
    igazság-buborékaihoz IoU ≥ 0,5 alapján rendeljük. Így a téves összevonás
    (egy üzenetben több igazi), a szétválasztás (egy igazi több üzenetben), a
    kimaradás és a hamis üzenet közvetlenül mérhető.

Használat (a repository gyökeréből)::

    .venv/Scripts/python.exe benchmark/run_e2e_benchmark.py [--messenger signal]
        [--videos 30] [--split all] [--keep]

Kimenet:
    ``benchmark/reports/e2e-<dátum>.json`` és ``.md`` (Signal), illetve
    ``e2e-<messenger>-<dátum>.*``; a készlet leírója
    ``benchmark/manifest/<készlet>.json``; az igazság
    ``benchmark/ground_truth/<készlet>/``. A videók és az ügyek a
    ``benchmark/.work/<készlet>/`` mappába kerülnek (nincs Gitben).

Korlátozások:
    A generátor és a layout-felismerő ugyanarra a felület-modellre épül, ezért
    az eredmény FELSŐ BECSLÉS; valódi (Signal, WhatsApp, Viber) felvételen
    mért pontosság nem állítható ebből.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src" / "engine"), str(ROOT / "tests")]

import numpy as np  # noqa: E402

from fct_engine import __version__  # noqa: E402
from fct_engine.ocr.metrics import TextScore, score_text  # noqa: E402
from synthetic_messengers import (  # noqa: E402
    render_messenger_screen,
    sample_messenger_conversation,
)
from synthetic_signal import Message, render_signal_screen, sample_conversation  # noqa: E402
from synthetic_text import FONT_DIR, fonts_available  # noqa: E402
from tests_support import ramp, render_frames_to_video  # noqa: E402

#: Messengerenként: (készlet-azonosító, magkezdet, profil). A készlet
#: azonosítója változásnál új verziót kap; a magok elkülönülnek a fejlesztés
#: közbeni tesztmagoktól és egymástól.
DATASETS: dict[str, tuple[str, int, str]] = {
    "signal": ("e2e-v1", 8000, "signal-android"),
    "whatsapp": ("e2e-whatsapp-v1", 9000, "whatsapp-android"),
    "viber": ("e2e-viber-v1", 9500, "viber-android"),
}

#: Későbbi készletváltozatok messengerenként: verzió → (azonosító, magkezdet).
VERSIONS: dict[str, dict[str, tuple[str, int]]] = {
    "signal": {"v1": ("e2e-v1", 8000)},
    "whatsapp": {"v1": ("e2e-whatsapp-v1", 9000), "v2": ("e2e-whatsapp-v2", 9100),
                 "v3": ("e2e-whatsapp-v3", 9200)},
    "viber": {"v1": ("e2e-viber-v1", 9500), "v2": ("e2e-viber-v2", 9600),
              "v3": ("e2e-viber-v3", 9700)},
}

#: Az aktuális futás messengere (a ``--messenger`` kapcsoló állítja be).
MESSENGER = "signal"
DATASET, SEED_BASE, PROFILE = DATASETS[MESSENGER]
VERSION = "v1"

#: Munkamappa (videók, ügyek) – .gitignore alatt.
WORK = ROOT / "benchmark" / ".work"

#: A teljes dátumok (ISO) és alkalmazásonkénti szövegük (HU, EN).
FULL_DATES = ("2026-11-28", "2026-11-29")
MONTHS_HU = ("január", "február", "március", "április", "május", "június", "július",
             "augusztus", "szeptember", "október", "november", "december")
MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August",
             "September", "October", "November", "December")


def select_messenger(name: str, version: str | None = None) -> None:
    """A futás messengerének és készletváltozatának beállítása (``None``: a legújabb)."""
    global MESSENGER, DATASET, SEED_BASE, PROFILE, VERSION
    MESSENGER = name
    VERSION = version or max(VERSIONS[name])
    DATASET, SEED_BASE = VERSIONS[name][VERSION]
    PROFILE = DATASETS[name][2]


def date_text(iso: str, hungarian: bool, messenger: str | None = None) -> str:
    """A teljes dátum a messenger dátumelválasztójára jellemző alakban.

    Signal: számos (``2026. 11. 28.``); WhatsApp: ``2026. november 28.`` /
    ``November 28, 2026``; Viber: ``2026. november 28.`` / ``28 November 2026``.
    """
    app = messenger or MESSENGER
    year, month, day = (int(x) for x in iso.split("-"))
    if app == "signal":
        return f"{year}. {month:02d}. {day:02d}."
    if hungarian:
        return f"{year}. {MONTHS_HU[month - 1]} {day}."
    if app == "whatsapp":
        return f"{MONTHS_EN[month - 1]} {day}, {year}"
    return f"{day} {MONTHS_EN[month - 1]} {year}"

#: IoU-küszöb az observation ↔ igazság-buborék párosításhoz.
IOU_MIN = 0.5

#: Jelölő: a nézetablak szélén álló, nem annotált (10 dp alatti) buborékszelet.
SLIVER = -2


# =============================================================================
# Adatkészlet
# =============================================================================


@dataclass
class VideoSpec:
    """Egy benchmarkvideó paraméterei (determinisztikus a magból)."""

    index: int
    seed: int
    split: str
    width: int
    height: int
    theme: str
    font_scale: float
    group: bool
    hungarian: bool
    features: bool
    count: int
    duplicate_ok: bool
    full_dates: bool
    pattern: str

    @staticmethod
    def make(index: int) -> VideoSpec:
        """A paraméterek kisorsolása a magból."""
        seed = SEED_BASE + index
        rng = np.random.default_rng(seed)
        width = int(rng.choice([720, 1080, 1440]))
        return VideoSpec(
            index=index, seed=seed, split="blind" if index % 3 == 2 else "tuning",
            width=width, height=width * 20 // 9, theme=str(rng.choice(["light", "dark"])),
            font_scale=float(rng.choice([0.85, 1.0, 1.3])), group=bool(rng.random() < 0.25),
            hungarian=bool(rng.random() < 0.7), features=bool(rng.random() < 0.5),
            count=int(rng.integers(10, 17)), duplicate_ok=bool(rng.random() < 0.4),
            full_dates=bool(rng.random() < 0.5),
            pattern=str(rng.choice(["down", "down_up", "pauses", "fast"],
                                   p=[0.4, 0.25, 0.25, 0.1])))

    def messages(self) -> list[Message]:
        """A beszélgetés (a változatosság beállításaival)."""
        if MESSENGER == "signal":
            msgs = sample_conversation(self.seed, count=self.count, group=self.group,
                                       features=self.features, hungarian=self.hungarian)
        else:
            msgs = sample_messenger_conversation(MESSENGER, self.seed, count=self.count,
                                                 group=self.group, features=self.features,
                                                 hungarian=self.hungarian)
        if self.duplicate_ok:
            at = int(np.random.default_rng(self.seed + 1).integers(2, max(3, self.count - 2)))
            time_text = msgs[at - 1].time
            msgs[at:at] = [Message(outgoing=True, lines=["OK"], time=time_text),
                           Message(outgoing=True, lines=["OK"], time=time_text)]
        if self.full_dates:
            msgs[0].date_before = date_text(FULL_DATES[0], self.hungarian)
            msgs[len(msgs) // 2].date_before = date_text(FULL_DATES[1], self.hungarian)
        return msgs


def _font() -> str | None:
    """A TrueType betű (magyar ékezetekhez)."""
    return str(FONT_DIR / "segoeui.ttf")


def _render(spec: VideoSpec, msgs: list[Message], scroll: int) -> tuple[Any, Any]:
    """Egy képkocka és igazsága."""
    if MESSENGER == "signal":
        return render_signal_screen(msgs, width=spec.width, height=spec.height,
                                    theme=spec.theme, font_scale=spec.font_scale, scroll=scroll,
                                    group=spec.group, seed=spec.seed, font_file=_font())
    return render_messenger_screen(MESSENGER, msgs, width=spec.width, height=spec.height,
                                   theme=spec.theme, font_scale=spec.font_scale, scroll=scroll,
                                   group=spec.group, seed=spec.seed, font_file=_font())


def max_scroll(spec: VideoSpec, msgs: list[Message]) -> int:
    """A legnagyobb görgetés, amelynél az utolsó üzenet még teljesen látszik."""
    last = len(msgs) - 1

    def ok(scroll: int) -> bool:
        _, truth = _render(spec, msgs, scroll)
        return any(b.message_index == last and not b.partial_bottom and not b.partial_top
                   for b in truth.bubbles)

    lo, hi = 0, spec.height * 6
    while hi - lo > 8:
        mid = (lo + hi) // 2
        _, truth = _render(spec, msgs, mid)
        visible = [b.message_index for b in truth.bubbles]
        if ok(mid) or (visible and max(visible) < last):
            lo = mid
        else:
            hi = mid
    return lo


def scroll_offsets(spec: VideoSpec, top: int) -> list[int]:
    """A görgetési minta képkockánkénti eltolásai (30 fps)."""
    step = max(top // 30, 1)
    if spec.pattern == "down":
        return [0] * 8 + ramp(0, top, 45) + [top] * 8
    if spec.pattern == "down_up":
        return [0] * 6 + ramp(0, top, 40) + [top] * 6 + ramp(top, top // 2, 25) + [top // 2] * 6
    if spec.pattern == "pauses":
        out = [0] * 6
        position = 0
        while position < top:
            target = min(top, position + step * 8)
            out += ramp(position, target, 10) + [target] * 6
            position = target
        return out
    return [0] * 6 + ramp(0, top, 14) + [top] * 6  # gyors görgetés


# =============================================================================
# Egy videó: előállítás, feldolgozás, kiértékelés (külön folyamatban)
# =============================================================================


def peak_working_set_mb() -> float | None:
    """A saját folyamat csúcs-munkakészlete (Windows), MiB."""
    if os.name != "nt":
        return None
    from ctypes import wintypes as w

    class Pmc(ctypes.Structure):
        """PROCESS_MEMORY_COUNTERS."""

        _fields_ = [("cb", w.DWORD), ("PageFaultCount", w.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = w.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.POINTER(Pmc), w.DWORD]
    psapi.GetProcessMemoryInfo.restype = w.BOOL
    pmc = Pmc()
    pmc.cb = ctypes.sizeof(Pmc)
    if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
        return None
    return round(pmc.PeakWorkingSetSize / 2**20, 1)


def iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    """Két befoglaló metszet / unió aránya."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union else 0.0


def remove_tree(path: Path) -> None:
    """A benchmark SAJÁT, generált munkamappájának törlése.

    A pipeline a kivágásokat és képkockákat csak olvashatóvá teszi (bizonyíték-
    védelem); itt – kizárólag a generált munkaadatnál – törlés előtt
    visszaadjuk az írási jogot.
    """
    import stat

    def unlock(func: Any, target: str, _exc: BaseException) -> None:
        os.chmod(target, stat.S_IWRITE)
        func(target)

    if path.exists():
        shutil.rmtree(path, onexc=unlock)


def build_video(spec: VideoSpec, work: Path) -> tuple[Path, list[Any], list[Message]]:
    """A videó és képkockánkénti igazsága."""
    msgs = spec.messages()
    top = max_scroll(spec, msgs)
    offsets = scroll_offsets(spec, top)
    frames, truths = [], []
    for offset in offsets:
        image, truth = _render(spec, msgs, offset)
        frames.append(image)
        truths.append(truth)
    ffmpeg = shutil.which("ffmpeg") or os.environ.get("FCT_FFMPEG")
    if ffmpeg is None:
        raise SystemExit("ffmpeg nem érhető el")
    path = render_frames_to_video(ffmpeg, frames, work / f"{DATASET}-{spec.index:02d}.mp4")
    return path, truths, msgs


def ground_truth(spec: VideoSpec, truths: list[Any], msgs: list[Message]) -> dict[str, Any]:
    """Üzenetenkénti igazság (a jelentés és a Git számára, szöveges)."""
    gold: dict[int, dict[str, Any]] = {}
    date: str | None = None
    for i, msg in enumerate(msgs):
        if msg.date_before:
            date = msg.date_before
        gold[i] = {"index": i, "direction": "outgoing" if msg.outgoing else "incoming",
                   "time": msg.time, "date": date, "date_iso": _iso_date(date),
                   "text": None, "frames": [],
                   "fully_visible": False, "footer_visible": False}
    for frame_index, truth in enumerate(truths):
        for bubble in truth.bubbles:
            entry = gold[bubble.message_index]
            entry["text"] = bubble.body_text
            entry["frames"].append(frame_index)
            if not bubble.partial_top and not bubble.partial_bottom:
                entry["fully_visible"] = True
            if bubble.footer_text:
                entry["footer_visible"] = True
    visible = [g for g in gold.values() if g["frames"]]
    for g in visible:
        g["frame_interval"] = [min(g["frames"]), max(g["frames"])]
        del g["frames"]
    return {"dataset": DATASET, "video": spec.index, "split": spec.split,
            "spec": spec.__dict__, "messages": visible}


def evaluate_case(spec: VideoSpec, case_dir: Path, evidence_id: str, truths: list[Any],
                  gold: dict[str, Any]) -> dict[str, Any]:
    """A rekonstrukció kiértékelése forrás alapú párosítással."""
    from fct_engine.review.working_set import active_job, message_source_ids
    from fct_engine.storage.case import open_case

    by_index = {g["index"]: g for g in gold["messages"]}
    with open_case(case_dir, examiner="benchmark") as case:
        conn = case.conn
        job = active_job(conn, evidence_id)
        obs_gold: dict[str, int | None] = {}
        selected_frames: set[int] = set()
        for row in conn.execute(
                "SELECT o.observation_id, o.bbox_x, o.bbox_y, o.bbox_width, o.bbox_height, "
                "o.crop_relpath, o.crop_sha256, o.is_partial_top, o.is_partial_bottom, "
                "f.decode_index, f.width FROM observations o JOIN frames f "
                "ON f.frame_id = o.frame_id WHERE o.layout_profile = ?", (PROFILE,)):
            frame = int(row["decode_index"])
            selected_frames.add(frame)
            box = (row["bbox_x"], row["bbox_y"], row["bbox_width"], row["bbox_height"])
            best = max(((iou(box, b.bbox), b.message_index) for b in truths[frame].bubbles),
                       default=(0.0, -1))
            # Igazsághoz nem rendelhető, a nézetablak szélén álló, 12 dp alatti szelet:
            # valódi buborék maradéka, amelyet a generátor 10 dp alatt nem annotál
            # (dokumentált szabály) – nem hamis üzenet, külön számoljuk.
            partial = bool(row["is_partial_top"] or row["is_partial_bottom"])
            sliver = partial and row["bbox_height"] < 12 * row["width"] / 360
            obs_gold[row["observation_id"]] = best[1] if best[0] >= IOU_MIN else (
                SLIVER if sliver else None)
        for row in conn.execute("SELECT decode_index FROM frames f JOIN frame_layouts l "
                                "ON l.frame_id = f.frame_id"):
            selected_frames.add(int(row[0]))
        messages = conn.execute(
            "SELECT m.*, c.segment_index FROM messages m JOIN conversations c "
            "ON c.conversation_id = m.conversation_id WHERE c.job_id = ? "
            "ORDER BY c.segment_index, m.order_index", (job,)).fetchall()
        segments = int(conn.execute("SELECT COUNT(*) FROM conversations WHERE job_id = ?",
                                    (job,)).fetchone()[0])
        provenance_ok = 0
        recon: list[dict[str, Any]] = []
        for m in messages:
            sources = message_source_ids(conn, m["message_id"])
            golds = {obs_gold.get(o) for o, _, _ in sources} - {None, SLIVER}
            only_slivers = bool(sources) and all(obs_gold.get(o) == SLIVER for o, _, _ in sources)
            complete = bool(sources)
            for obs, _, _ in sources:
                src = conn.execute("SELECT crop_relpath, crop_sha256 FROM observations "
                                   "WHERE observation_id = ?", (obs,)).fetchone()
                path = case.root / (src["crop_relpath"] or "")
                complete &= bool(src["crop_sha256"]) and path.is_file() and \
                    hashlib.sha256(path.read_bytes()).hexdigest() == src["crop_sha256"]
            provenance_ok += int(complete)
            recon.append({"golds": sorted(int(g) for g in golds if g is not None),
                          "sliver": only_slivers,
                          "text": m["text_candidate"] or "", "direction": m["direction"],
                          "time": m["timestamp_raw"], "normalized": m["timestamp_normalized"],
                          "flags": json.loads(m["reconstruction_flags_json"] or "[]")})
    # Igaziak, amelyek a kiválasztott képkockák valamelyikén látszottak.
    seen_selected = {b.message_index for f in selected_frames for b in truths[f].bubbles}
    seen_video = set(by_index)
    owners: dict[int, list[int]] = {}
    for k, r in enumerate(recon):
        for g in r["golds"]:
            owners.setdefault(g, []).append(k)
    merges = sum(1 for r in recon if len(r["golds"]) > 1)
    splits = sum(1 for g, ks in owners.items() if len(ks) > 1)
    slivers = sum(1 for r in recon if r["sliver"])
    spurious = sum(1 for r in recon if not r["golds"] and not r["sliver"])
    clean = [(k, r["golds"][0]) for k, r in enumerate(recon)
             if len(r["golds"]) == 1 and owners[r["golds"][0]] == [k]]
    missed_selected = len(seen_selected - set(owners))
    order_pairs = sum(1 for (_, a), (_, b) in zip(clean, clean[1:], strict=False))
    order_ok = sum(1 for (_, a), (_, b) in zip(clean, clean[1:], strict=False) if a < b)
    direction_ok = sum(1 for k, g in clean if recon[k]["direction"] == by_index[g]["direction"])
    time_total = time_ok = date_total = date_ok = 0
    text_full, text_full_norm, text_partial = TextScore(), TextScore(), TextScore()
    for k, g in clean:
        truth = by_index[g]
        if truth["footer_visible"]:
            time_total += 1
            time_ok += int(_time_of(recon[k]["time"]) == _time_of(truth["time"]))
            expected = truth.get("date_iso") or _iso_date(truth["date"])
            if expected:
                date_total += 1
                date_ok += int((recon[k]["normalized"] or "")[:10] == expected)
        if truth["fully_visible"]:
            text_full.add(score_text(truth["text"], recon[k]["text"]))
            text_full_norm.add(score_text(truth["text"], recon[k]["text"], normalized=True))
        else:
            text_partial.add(score_text(truth["text"], recon[k]["text"]))
    duplicate_total = duplicate_ok = 0
    if spec.duplicate_ok:
        oks = [g["index"] for g in gold["messages"] if g["text"] == "OK"]
        if len(oks) == 2 and set(oks) <= seen_selected:
            duplicate_total = 1
            duplicate_ok = int(all(g in [c[1] for c in clean] for g in oks))
    return {
        "segments": segments, "recon_messages": len(recon) - slivers, "edge_slivers": slivers, "gold_seen_video": len(seen_video),  # noqa: E501
        "gold_seen_selected": len(seen_selected), "clean": len(clean), "merges": merges,
        "splits": splits, "spurious": spurious, "missed_selected": missed_selected,
        "missed_video": len(seen_video - set(owners)),
        "order_pairs": order_pairs, "order_ok": order_ok, "direction_ok": direction_ok,
        "time_total": time_total, "time_ok": time_ok, "date_total": date_total,
        "date_ok": date_ok, "provenance_ok": provenance_ok,
        "duplicate_total": duplicate_total, "duplicate_ok": duplicate_ok,
        "text_full": text_full.to_dict(), "text_full_normalized": text_full_norm.to_dict(),
        "text_partial": text_partial.to_dict(),
        "review_flagged": sum(1 for r in recon if r["flags"]),
    }


def _time_of(text: str | None) -> str | None:
    """Óra:perc kanonikus alakban (vezető nulla nélkül), vagy None."""
    import re

    match = re.search(r"(\d{1,2})[:.](\d{2})", text or "")
    return f"{int(match.group(1))}:{match.group(2)}" if match else None


def _iso_date(text: str | None) -> str | None:
    """A generált teljes dátum szövege → ISO (``2026-11-28``); más szöveg → ``None``.

    Független a motor dátumértelmezőjétől: a generátor által használt
    alakokat (lásd :func:`date_text`) közvetlenül visszafejti.
    """
    if not text:
        return None
    for iso in FULL_DATES:
        for hungarian in (True, False):
            for messenger in DATASETS:
                if date_text(iso, hungarian, messenger) == text:
                    return iso
    return None


def make_one(index: int, work: Path) -> None:
    """1. folyamat: a videó és az igazság előállítása (a memóriamérésen kívül)."""
    spec = VideoSpec.make(index)
    video, truths, msgs = build_video(spec, work)
    gold = ground_truth(spec, truths, msgs)
    frames = [[{"message_index": b.message_index, "bbox": list(b.bbox),
                "partial_top": b.partial_top, "partial_bottom": b.partial_bottom}
               for b in truth.bubbles] for truth in truths]
    (work / f"truth-{index:02d}.json").write_text(
        json.dumps({"video": str(video), "frames": frames, "gold": gold}, ensure_ascii=False),
        encoding="utf-8")


def run_one(index: int, work: Path) -> dict[str, Any]:
    """2. folyamat: feldolgozás és kiértékelés (csak ez számít a memóriacsúcsba)."""
    from types import SimpleNamespace

    from fct_engine.evidence.ingest import ingest_file
    from fct_engine.evidence.probe import default_prober
    from fct_engine.process import run_process
    from fct_engine.storage.case import init_case

    spec = VideoSpec.make(index)
    stored = json.loads((work / f"truth-{index:02d}.json").read_text(encoding="utf-8"))
    video = Path(stored["video"])
    gold = stored["gold"]
    truths = [SimpleNamespace(bubbles=[SimpleNamespace(**{**b, "bbox": tuple(b["bbox"])})
                                       for b in frame]) for frame in stored["frames"]]
    case_dir = work / f"case-{index:02d}"
    remove_tree(case_dir)
    started = time.perf_counter()
    with init_case(case_dir, examiner="benchmark") as case:
        evidence = ingest_file(case, video, examiner="benchmark", prober=default_prober())
        outcome = run_process(case, evidence.evidence_id, profile_name=PROFILE,
                              examiner="benchmark")
    elapsed = time.perf_counter() - started
    metrics = evaluate_case(spec, case_dir, evidence.evidence_id, truths, gold)
    return {"index": index, "split": spec.split, "spec": spec.__dict__,
            "video_sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
            "frames": len(truths), "frames_selected": outcome.frames.frames_selected,
            "process_ok": outcome.ok, "seconds": round(elapsed, 2),
            "peak_working_set_mb": peak_working_set_mb(), "metrics": metrics, "gold": gold}


# =============================================================================
# Összesítés és jelentés
# =============================================================================


def wilson(k: int, n: int) -> list[float] | None:
    """95%-os Wilson-intervallum (k sikeres n-ből)."""
    if n == 0:
        return None
    z = 1.959963984540054
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def ratio(k: int, n: int) -> dict[str, Any]:
    """Arány számlálóval, nevezővel és intervallummal."""
    return {"k": k, "n": n, "value": round(k / n, 4) if n else None, "ci95": wilson(k, n)}


def aggregate(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Részhalmaz összesítése."""
    def total(key: str) -> int:
        return sum(int(r["metrics"][key]) for r in results)

    def text(key: str) -> dict[str, Any]:
        chars = sum(r["metrics"][key]["chars"] for r in results)
        char_errors = sum(r["metrics"][key]["char_errors"] for r in results)
        words = sum(r["metrics"][key]["words"] for r in results)
        word_errors = sum(r["metrics"][key]["word_errors"] for r in results)
        return {"samples": sum(r["metrics"][key]["samples"] for r in results),
                "chars": chars, "char_errors": char_errors,
                "cer": round(char_errors / chars, 4) if chars else None,
                "words": words, "word_errors": word_errors,
                "wer": round(word_errors / words, 4) if words else None}

    seconds = [r["seconds"] for r in results]
    memory = [r["peak_working_set_mb"] for r in results if r["peak_working_set_mb"]]
    return {
        "videos": len(results), "process_ok": sum(1 for r in results if r["process_ok"]),
        "gold_messages_seen_in_video": total("gold_seen_video"),
        "gold_messages_seen_in_selected_frames": total("gold_seen_selected"),
        "recon_messages": total("recon_messages"),
        "precision": ratio(total("clean"), total("recon_messages")),
        "recall_selected": ratio(total("clean"), total("gold_seen_selected")),
        "recall_video": ratio(total("clean"), total("gold_seen_video")),
        "false_merge_rate": ratio(total("merges"), total("recon_messages")),
        "false_split_rate": ratio(total("splits"), total("gold_seen_selected")),
        "spurious": total("spurious"), "edge_slivers": total("edge_slivers"),
        "missed_selected": total("missed_selected"),
        "missed_video": total("missed_video"),
        "order_accuracy": ratio(total("order_ok"), total("order_pairs")),
        "direction_accuracy": ratio(total("direction_ok"), total("clean")),
        "time_accuracy": ratio(total("time_ok"), total("time_total")),
        "date_accuracy": ratio(total("date_ok"), total("date_total")),
        "provenance_coverage": ratio(total("provenance_ok"),
                                     total("recon_messages") + total("edge_slivers")),
        "duplicate_ok_pairs": ratio(total("duplicate_ok"), total("duplicate_total")),
        "segments_per_video": [r["metrics"]["segments"] for r in results],
        "review_flagged": total("review_flagged"),
        "text_fully_visible": text("text_full"),
        "text_fully_visible_normalized": text("text_full_normalized"),
        "text_partial_only": text("text_partial"),
        "seconds": {"total": round(sum(seconds), 1), "max": max(seconds) if seconds else None,
                    "mean": round(sum(seconds) / len(seconds), 2) if seconds else None},
        "peak_working_set_mb": {"max": max(memory) if memory else None},
    }


#: Célértékek (plan.md 10. szakasz; nem mért eredmények).
TARGETS = {"cer": 0.02, "recall": 0.98, "direction": 0.99, "false_merge": 0.001,
           "order": 0.99, "provenance": 1.0}


def render_report(report: dict[str, Any]) -> str:
    """Markdown jelentés."""
    def pct(r: dict[str, Any] | None) -> str:
        if not r or r.get("value") is None:
            return "–"
        ci = r["ci95"]
        return f"{r['value'] * 100:.2f}% ({r['k']}/{r['n']}; 95% CI {ci[0] * 100:.1f}–{ci[1] * 100:.1f}%)"  # noqa: E501 - jelentéstáblázat-sor

    lines = [f"# E2E benchmark – {report['dataset']} ({report['date']})", "",
             f"fct_engine {report['engine_version']} · {report['videos']} videó · "
             f"profil: {report['profile']} · OCR: Tesseract (profil szerint)", "",
             "> **Szintetikus felület**: a generátor és a felismerő ugyanarra a modellre épül, "
             f"ezért az eredmény felső becslés; valódi {report['messenger'].capitalize()}-"
             "felvételre nem általánosítható. A ground truth gépi (single-source synthetic).",
             ""]
    for name, agg in report["aggregate"].items():
        lines += [f"## {name.upper()} ({agg['videos']} videó)", "",
                  "| Mérőszám | Eredmény | Cél |", "| --- | --- | --- |",
                  f"| Üzenet-recall (kiválasztott képkockákon látott) | {pct(agg['recall_selected'])} | >98% |",  # noqa: E501 - jelentéstáblázat-sor
                  f"| Üzenet-recall (a videóban látott) | {pct(agg['recall_video'])} | – |",
                  f"| Precision | {pct(agg['precision'])} | – |",
                  f"| Téves összevonás | {pct(agg['false_merge_rate'])} | <0,1% |",
                  f"| Téves szétválasztás | {pct(agg['false_split_rate'])} | – |",
                  f"| Sorrend | {pct(agg['order_accuracy'])} | >99% |",
                  f"| Irány | {pct(agg['direction_accuracy'])} | >99% |",
                  f"| Idő (látható lábléc) | {pct(agg['time_accuracy'])} | – |",
                  f"| Teljes dátum normalizálása | {pct(agg['date_accuracy'])} | – |",
                  f"| Forráslefedettség (hash-ellenőrzött kivágás) | {pct(agg['provenance_coverage'])} | 100% |",  # noqa: E501 - jelentéstáblázat-sor
                  f"| Két azonos „OK” külön marad | {pct(agg['duplicate_ok_pairs'])} | – |",
                  f"| CER (teljesen látott, nyers / normalizált) | "
                  f"{_cer(agg['text_fully_visible'])} / {_cer(agg['text_fully_visible_normalized'])} | <2% |",  # noqa: E501 - jelentéstáblázat-sor
                  f"| WER (teljesen látott, nyers) | {_wer(agg['text_fully_visible'])} | – |",
                  f"| CER (csak részben látott) | {_cer(agg['text_partial_only'])} | – |",
                  f"| Szélső szelet (nem annotált, részlegesként jelölve; a precisionből kimarad) | {agg['edge_slivers']} | – |",  # noqa: E501
                  f"| Hamis / kimaradt (kiv. képk.) / kimaradt (videó) | {agg['spurious']} / "
                  f"{agg['missed_selected']} / {agg['missed_video']} | – |",
                  f"| Review-jelzést kapott üzenet | {agg['review_flagged']} / {agg['recon_messages']} | – |",  # noqa: E501 - jelentéstáblázat-sor
                  f"| Szegmensek videónként | {agg['segments_per_video']} | 1 |",
                  f"| Idő (összes / max / átlag, s) | {agg['seconds']['total']} / "
                  f"{agg['seconds']['max']} / {agg['seconds']['mean']} | – |",
                  f"| Csúcsmemória (max, MiB) | {agg['peak_working_set_mb']['max']} | – |", ""]
    lines += ["## Videónként", "",
              "| # | rész | felbontás | téma | minta | üzenet | tiszta | összevonás | szétválasztás | kimaradt | szegmens | s |",  # noqa: E501 - jelentéstáblázat-sor
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in report["videos_detail"]:
        m, s = r["metrics"], r["spec"]
        lines.append(f"| {r['index']} | {r['split']} | {s['width']}×{s['height']} | {s['theme']} | "
                     f"{s['pattern']} | {m['gold_seen_selected']} | {m['clean']} | {m['merges']} | "
                     f"{m['splits']} | {m['missed_selected']} | {m['segments']} | {r['seconds']} |")
    lines += ["", "Módszer: lásd `benchmark/run_e2e_benchmark.py` fejléce és docs/BENCHMARK.md.", ""]  # noqa: E501 - jelentéstáblázat-sor
    return "\n".join(lines)


def _cer(t: dict[str, Any]) -> str:
    """CER szövegként."""
    return "–" if t["cer"] is None else f"{t['cer'] * 100:.2f}% ({t['char_errors']}/{t['chars']})"


def _wer(t: dict[str, Any]) -> str:
    """WER szövegként."""
    return "–" if t["wer"] is None else f"{t['wer'] * 100:.2f}% ({t['word_errors']}/{t['words']})"


def main() -> int:
    """Belépési pont."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--messenger", choices=sorted(DATASETS), default="signal",
                        help="A készlet és a profil (alapértelmezés: signal = e2e-v1).")
    parser.add_argument("--dataset-version", choices=["v1", "v2", "v3"], default=None,
                        help="A készlet változata (alapértelmezés: a messenger legújabb készlete).")
    parser.add_argument("--videos", type=int, default=30)
    parser.add_argument("--one", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--make", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--keep", action="store_true", help="A munkamappa megtartása.")
    parser.add_argument("--split", choices=["tuning", "blind", "all"], default="all",
                        help="Csak ez a részhalmaz (a hangolás kizárólag a tuning részen "
                             "történhet; a vak rész a végén, egyszer fut).")
    args = parser.parse_args()
    if args.dataset_version and args.dataset_version not in VERSIONS[args.messenger]:
        parser.error("ehhez a messengerhez nincs ilyen készletváltozat")
    select_messenger(args.messenger, args.dataset_version)
    work = WORK / DATASET
    work.mkdir(parents=True, exist_ok=True)
    if args.make is not None:
        make_one(args.make, work)
        return 0
    if args.one is not None:
        result = run_one(args.one, work)
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
        return 0
    if not fonts_available():
        print("A rendszerbetűk nem érhetők el.", file=sys.stderr)
        return 3
    results = []
    indices = [i for i in range(args.videos)
               if args.split == "all" or VideoSpec.make(i).split == args.split]
    for index in indices:
        print(f"[{len(results) + 1}/{len(indices)}] videó {index} …", file=sys.stderr, flush=True)
        made = subprocess.run(  # noqa: S603 - saját szkript, argumentumlista
            [sys.executable, __file__, "--messenger", MESSENGER, "--dataset-version", VERSION,
             "--make", str(index)],
            capture_output=True, text=True,
            encoding="utf-8", check=False, cwd=ROOT)
        if made.returncode != 0:
            print(made.stderr[-2000:], file=sys.stderr)
            return 4
        completed = subprocess.run(  # noqa: S603 - saját szkript, argumentumlista
            [sys.executable, __file__, "--messenger", MESSENGER, "--dataset-version", VERSION,
             "--one", str(index)],
            capture_output=True, text=True,
            encoding="utf-8", check=False, cwd=ROOT)
        if completed.returncode != 0:
            print(completed.stderr[-2000:], file=sys.stderr)
            return 4
        results.append(json.loads(completed.stdout.strip().splitlines()[-1]))
    gt_dir = ROOT / "benchmark" / "ground_truth" / DATASET
    gt_dir.mkdir(parents=True, exist_ok=True)
    for r in results:
        (gt_dir / f"{r['index']:02d}.json").write_text(
            json.dumps(r.pop("gold"), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    manifest = {"dataset": DATASET, "seed_base": SEED_BASE, "profile": PROFILE,
                "split_rule": "index % 3 == 2 → blind, egyébként tuning",
                "videos": [{"index": r["index"], "split": r["split"], "spec": r["spec"],
                            "frames": r["frames"], "video_sha256": r["video_sha256"]}
                           for r in results]}
    (ROOT / "benchmark" / "manifest" / f"{DATASET}.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    report = {
        "dataset": DATASET, "messenger": MESSENGER, "profile": PROFILE,
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "engine_version": __version__, "videos": len(results), "targets": TARGETS,
        "aggregate": {name: aggregate([r for r in results if name == "all" or r["split"] == name])
                      for name in ("blind", "tuning", "all")
                      if any(name == "all" or r["split"] == name for r in results)},
        "videos_detail": results,
    }
    suffix = "" if args.split == "all" else f"-{args.split}"
    # A v1 jelentések neve (M9 első kör) változatlan; a későbbi változatoké a
    # készlet azonosítója, hogy ne írják felül egymást.
    prefix = "e2e" if MESSENGER == "signal" else (
        f"e2e-{MESSENGER}" if VERSION == "v1" else DATASET)
    stem = ROOT / "benchmark" / "reports" / f"{prefix}-{report['date']}{suffix}"
    report["split_run"] = args.split
    stem.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n",
                                         encoding="utf-8")
    stem.with_suffix(".md").write_text(render_report(report), encoding="utf-8")
    if not args.keep:
        remove_tree(work)
    print(f"Jelentés: {stem}.md", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
