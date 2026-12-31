"""A rekonstrukciós feladat (M5): a megfigyelésekből rendezett üzenetsor.

Cél:
    A plan.md 6.5 szakasza szerint a képkockánkénti megfigyelésekből
    (layout + OCR) beszélgetés-szegmenseket és rendezett üzeneteket készít,
    minden forráskapcsolat megőrzésével, a bizonytalanságok review-jelzésével.

Bemenet:
    Kész képkocka- (M2), layout- (M3) és OCR-feladat (M4).

Folyamat:
    1. Képkockánként elemsor (:class:`~fct_engine.reconstruction.align.FrameView`):
       buborékok (kiválasztott OCR-szöveg, irány, csonkoltság, feladó, idő,
       idézet/csatolmány) és dátumelválasztók, fentről lefelé.
    2. Kötelező szegmenshatár: nem támogatott layoutú képkocka, illetve az
       M2 lefedettségi hiánya (gap) két képkocka között – a folytonosság ott
       nem igazolt, ezért nem illesztünk át rajta (konzervatív).
    3. Illesztés (:func:`~fct_engine.reconstruction.align.reconstruct`).
    4. Üzenetenként: szöveg (teljes megfigyelésből, vagy a darabok átfedés
       szerinti egyesítése), idő, dátumkontextus, jelzések, források.

Jelzések (``reconstruction_flags_json``; bármelyik → ``needs_review``):
    ``ambiguous_alignment``, ``partial_only`` (sosem látszott teljesen),
    ``partial_merge_unverified`` (a darabok nem fedték át egymást),
    ``direction_unknown``, ``time_order_conflict`` (azonos napon csökkenő idő –
    NEM rendezzük át, csak jelöljük), valamint a kiválasztott OCR-kísérlet
    jelzései (``low_confidence``, ``uncertain_words``, ``pictographs``,
    ``empty``, ``engine_error``).

Időbélyeg:
    ``timestamp_raw`` = (dátumelválasztó szövege +) lábléc-idő; a normalizált
    érték csak akkor kerül kitöltésre, ha a dátum teljes (év-hó-nap) alakban
    látszott; időzóna nélkül, mert az nem látható (plan.md 5. szakasz). Teljes
    dátum a számos (``2026. 11. 29.``) és – M9 óta – a hónapnévvel írt alak is
    (``2026. november 29.``, ``November 29, 2026``, ``29 November 2026``; magyar
    és angol hónapnév, rövidítve is, ékezettől függetlenül).

Munkaváltozat (M6):
    A sikeres új rekonstrukció ugyanabban a tranzakcióban átveszi a korábbi
    munkaváltozat kézi review-döntéseit (ütközésnél review-jelzéssel), és ő
    lesz a bizonyíték aktív rekonstrukciója
    (:func:`~fct_engine.review.carryover.carry_over_and_activate`). Egy
    korábbi beállítással ismételt futás a régi feladatot újrahasznosítja, de
    az aktív munkaváltozatot nem állítja vissza (``active`` mező).

Korlátozások:
    - A szegmensek közti összekapcsolás (ugyanaz a chat a vágás után) vizsgálói
      döntés; a rekonstrukció nem kapcsol össze szegmenseket.
    - A feladók személyazonosítása nem történik (csak a nyers címke).
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import uuid
from collections import Counter
from dataclasses import asdict, dataclass, field

import cv2

from fct_engine.jobs import begin_job, fail_job
from fct_engine.reconstruction.align import (
    Entity,
    FrameView,
    Item,
    ReconConfig,
    Segment,
    reconstruct,
)
from fct_engine.reconstruction.scroll import Gray, measure_scroll
from fct_engine.review.carryover import carry_over_and_activate
from fct_engine.storage import audit, db
from fct_engine.storage.audit import canonical_json
from fct_engine.storage.case import CaseHandle
from fct_engine.timestamps import utc_now_iso
from fct_engine.video.frame_store import read_verified_png

#: A feladat fajtája.
JOB_KIND = "reconstruct"

#: A rekonstrukció belső verziója (az idempotencia-kulcs része).
#: 2 (M8): az illesztés az entitás minden nézetével vet össze; a csonkolt darab
#: fordított tartalmazással is egyezhet; az időminta nem követel szóhatárt; a felül
#: csonkolt buborék nézetablak-szélen álló láblécének ideje nem megbízható.
#: 3 (M9): a hónapnévvel írt teljes dátum (WhatsApp, Viber) is normalizálódik; a
#: legjobb nézet hiányzó idejét egy másik nézet pótolja; a csonkolt darab azonos
#: idővel és erős teljes-szöveg egyezéssel is illeszthető; a 3 betűnél rövidebb
#: OCR-sor nem „megbízható” sor; a kettőspont nélkül olvasott idő („935”) is idő.
#: 4 (M9, második kör): illesztéshez tartalmi bizonyíték kell; az elveszett vezető
#: számjegyű idő nem kemény ellentmondás; ékezet nélküli szövegösszevetés; az üzenet
#: ideje a nézetek többségi ideje.
RECON_VERSION = 6

#: Óra:perc a lábléc-szövegben (pl. ``9:07``, ``23.59``). Az óra előtt nem állhat
#: számjegy; a perc után viszont betű vagy számjegy is: az OCR a kézbesítési
#: pipát gyakran szóköz nélkül olvassa az időhöz („9:21W”, „9:144”) – M8
#: benchmark: emiatt maradt el az idő 1,3-as betűméretnél.
TIME_RE = re.compile(r"(?<!\d)([0-2]?\d)[:.]([0-5]\d)")

#: Teljes dátum (év-hó-nap) a dátumelválasztóban, pl. ``2026. 11. 29.`` vagy ``2026-11-29``.
FULL_DATE_RE = re.compile(r"\b(20\d\d)[.\-/ ]+\s*(\d{1,2})[.\-/ ]+\s*(\d{1,2})\b")

#: Hónapnevek (ékezet nélküli, kisbetűs alakban) → hónap sorszáma. A
#: rövidítések a teljes név elejéből adódnak (lásd :func:`_month_number`).
MONTHS: dict[str, int] = {
    "januar": 1, "februar": 2, "marcius": 3, "aprilis": 4, "majus": 5, "junius": 6,
    "julius": 7, "augusztus": 8, "szeptember": 9, "oktober": 10, "november": 11,
    "december": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10,
}

#: Év + hónapnév + nap (magyar sorrend), pl. ``2026. november 29.``.
NAMED_YMD_RE = re.compile(r"\b(20\d\d)\.?\s*([a-z]{3,})\.?\s*(\d{1,2})\b")
#: Hónapnév + nap + év (angol, amerikai), pl. ``November 29, 2026``.
NAMED_MDY_RE = re.compile(r"\b([a-z]{3,})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d\d)\b")
#: Nap + hónapnév + év (angol, brit), pl. ``29 November 2026``.
NAMED_DMY_RE = re.compile(r"\b(\d{1,2})\.?\s+([a-z]{3,})\.?,?\s+(20\d\d)\b")

#: A kiválasztott OCR-kísérletből átvett jelzések.
OCR_FLAGS = frozenset({"low_confidence", "uncertain_words", "pictographs", "empty",
                       "engine_error"})


@dataclass(frozen=True)
class ReconJobResult:
    """A rekonstrukciós feladat eredménye."""

    job_id: str
    status: str
    reused: bool
    segments: int
    messages: int
    needs_review: int
    flags: dict[str, int] = field(default_factory=dict)
    #: Új futásnál a korábbi munkaváltozat review-döntéseinek átvitele (M6).
    carry_over: dict[str, object] | None = None
    #: Igaz, ha ez a feladat a bizonyíték munkaváltozata (aktív rekonstrukció).
    active: bool = True

    def to_dict(self) -> dict[str, object]:
        """JSON-szerializálható alak."""
        return {"schema": "fct.process_reconstruct/2", "job_id": self.job_id,
                "status": self.status, "reused": self.reused, "segments": self.segments,
                "messages": self.messages, "needs_review": self.needs_review,
                "flags": self.flags, "carry_over": self.carry_over, "active": self.active}


@dataclass
class _ObsInfo:
    """Egy observation rekonstrukcióhoz szükséges adatai."""

    observation_id: str
    flags: list[str]
    confidence: float | None
    has_attachment: bool


def recon_config_sha256(cfg: ReconConfig, ocr_job_id: str) -> str:
    """Idempotencia-lenyomat: beállítás + verzió + a felhasznált OCR-feladat."""
    payload = {"config": asdict(cfg), "version": RECON_VERSION, "ocr_job_id": ocr_job_id}
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def run_reconstruct_job(
    case: CaseHandle,
    evidence_id: str,
    *,
    frames_job_id: str,
    layout_job_id: str,
    ocr_job_id: str,
    examiner: str,
    config: ReconConfig | None = None,
    resume: bool = False,
) -> ReconJobResult:
    """Lefuttatja (vagy újrahasznosítja) a rekonstrukciót.

    Args:
        case: A megnyitott ügy.
        evidence_id: A bizonyíték.
        frames_job_id: A képkocka-feladat.
        layout_job_id: A layout-feladat.
        ocr_job_id: Az OCR-feladat.
        examiner: A vizsgáló azonosítója.
        config: Az illesztés küszöbei.
        resume: Befejezetlen korábbi feladat utáni újraindítás.

    Returns:
        Az eredmény.
    """
    cfg = config or ReconConfig()
    start = begin_job(
        case, evidence_id, kind=JOB_KIND, config_sha256=recon_config_sha256(cfg, ocr_job_id),
        examiner=examiner, resume=resume, staging_root=case.root / "tmp",
        audit_details={"config": asdict(cfg), "version": RECON_VERSION,
                       "frames_job_id": frames_job_id, "layout_job_id": layout_job_id,
                       "ocr_job_id": ocr_job_id},
    )
    if start.reused:
        return _reuse(case, start.job_id, start.status)
    job_id = start.job_id
    try:
        frames, breaks, obs_info, break_reasons = _load(
            case, frames_job_id, layout_job_id, ocr_job_id, use_scroll=cfg.use_scroll)
        segments = reconstruct(frames, cfg, breaks)
        row = case.conn.execute("SELECT profile FROM frame_layouts WHERE job_id = ? LIMIT 1",
                                (layout_job_id,)).fetchone()
        profile = str(row[0]) if row is not None else None
        result = _store(case, evidence_id, job_id, segments, frames, obs_info, break_reasons,
                        examiner, profile)
    except BaseException as error:
        fail_job(case, job_id, examiner, error)
        raise
    return result


def _reuse(case: CaseHandle, job_id: str, status: str) -> ReconJobResult:
    """Kész rekonstrukció összesítése."""
    rows = case.conn.execute(
        "SELECT review_status, reconstruction_flags_json FROM messages WHERE job_id = ?",
        (job_id,)).fetchall()
    flags: Counter[str] = Counter()
    for row in rows:
        flags.update(json.loads(row[1] or "[]"))
    segments = int(case.conn.execute("SELECT COUNT(*) FROM conversations WHERE job_id = ?",
                                     (job_id,)).fetchone()[0])
    review = sum(1 for r in rows if r[0] == "needs_review")
    active = case.conn.execute("SELECT 1 FROM active_reconstruction WHERE job_id = ?",
                               (job_id,)).fetchone() is not None
    return ReconJobResult(job_id, status, True, segments, len(rows), review, dict(flags),
                          active=active)


def _selected_text(case: CaseHandle, ocr_job_id: str, observation_id: str,
                   kind: str) -> tuple[str | None, list[str], float | None]:
    """A kiválasztott OCR-kísérlet szövege, jelzései és bizonyossága egy régióra."""
    row = case.conn.execute(
        "SELECT text, flags_json, confidence FROM ocr_attempts WHERE job_id = ? AND "
        "observation_id = ? AND region_kind = ? AND selected = 1",
        (ocr_job_id, observation_id, kind)).fetchone()
    if row is None:
        return None, [], None
    return row["text"], json.loads(row["flags_json"] or "[]"), row["confidence"]


def _viewport_scroll(prev: tuple[Gray, int, int] | None, image: Gray, top: int,
                     bottom: int) -> int | None:
    """A két képkocka közös nézetablakán mért görgetés, vagy ``None``."""
    if prev is None:
        return None
    before, prev_top, prev_bottom = prev
    top, bottom = max(top, prev_top), min(bottom, prev_bottom)
    if before.shape != image.shape or bottom <= top:
        return None
    return measure_scroll(before[top:bottom], image[top:bottom])


def _load(case: CaseHandle, frames_job_id: str, layout_job_id: str, ocr_job_id: str, *,
          use_scroll: bool = True
          ) -> tuple[list[FrameView], set[str], dict[str, _ObsInfo], dict[str, str]]:
    """Képkockánkénti elemsorok, kötelező szegmenshatárok és observation-adatok."""
    frames: list[FrameView] = []
    breaks: set[str] = set()
    reasons: dict[str, str] = {}
    obs_info: dict[str, _ObsInfo] = {}
    gaps = case.conn.execute("SELECT reason, start_us, end_us FROM gaps WHERE job_id = ?",
                             (frames_job_id,)).fetchall()
    pending_break: str | None = None
    prev_pos: int | None = None
    # Az előző felhasznált képkocka (szürke kép, nézetablak teteje és alja).
    previous: tuple[Gray, int, int] | None = None
    for frame in case.conn.execute(
            "SELECT f.frame_id, f.video_position_us, f.width, fl.status, fl.viewport_y, "
            "fl.viewport_height, fl.frame_layout_id, f.png_relpath, f.sha256 "
            "FROM frames f JOIN frame_layouts fl ON "
            "fl.frame_id = f.frame_id AND fl.job_id = ? WHERE f.job_id = ? "
            "ORDER BY f.decode_index", (layout_job_id, frames_job_id)).fetchall():
        position = frame["video_position_us"]
        if frame["status"] not in ("supported", "uncertain"):
            # A felület itt nem értelmezhető: a következő képkockánál új szegmens.
            pending_break = f"layout_{frame['status']}"
            continue
        # M2-hiány a két képkocka között → a folytonosság nem igazolt.
        if prev_pos is not None and position is not None:
            for gap in gaps:
                start = gap["start_us"] if gap["start_us"] is not None else -1
                end = gap["end_us"] if gap["end_us"] is not None else 2**62
                if start < position and end > prev_pos:
                    pending_break = f"gap_{gap['reason']}"
                    break
        if pending_break is not None and frames:
            breaks.add(frame["frame_id"])
            reasons[frame["frame_id"]] = pending_break
        pending_break = None
        prev_pos = position
        items = _frame_items(case, frame, ocr_job_id, obs_info)
        top = frame["viewport_y"]
        bottom = top + frame["viewport_height"]
        scroll = None
        if use_scroll:
            color = read_verified_png(case.root / str(frame["png_relpath"]),
                                      str(frame["sha256"]), str(frame["frame_id"]))
            image: Gray = cv2.cvtColor(color, cv2.COLOR_BGR2GRAY).astype("uint8")
            if frame["frame_id"] not in breaks:
                scroll = _viewport_scroll(previous, image, top, bottom)
            previous = (image, top, bottom)
        frames.append(FrameView(frame["frame_id"], position, top, bottom,
                                frame["width"] / 360.0, tuple(items), scroll))
    return frames, breaks, obs_info, reasons


def _frame_items(case: CaseHandle, frame: object, ocr_job_id: str,
                 obs_info: dict[str, _ObsInfo]) -> list[Item]:
    """Egy képkocka elemei (buborékok és dátumelválasztók), fentről lefelé."""
    items: list[Item] = []
    layout_id = frame["frame_layout_id"]  # type: ignore[index]
    for obs in case.conn.execute(
            "SELECT * FROM observations WHERE frame_id = ? AND job_id = "
            "(SELECT job_id FROM frame_layouts WHERE frame_layout_id = ?) ORDER BY bbox_y",
            (frame["frame_id"], layout_id)).fetchall():  # type: ignore[index]
        oid = obs["observation_id"]
        kinds = {r[0] for r in case.conn.execute(
            "SELECT kind FROM layout_regions WHERE observation_id = ?", (oid,))}
        body, body_flags, confidence = _selected_text(case, ocr_job_id, oid, "body")
        sender, _, _ = _selected_text(case, ocr_job_id, oid, "sender")
        footer, _, _ = _selected_text(case, ocr_job_id, oid, "footer")
        match = TIME_RE.search(footer or "") or _separatorless_time(footer)
        if match and obs["is_partial_top"]:
            # Felül csonkolt buboréknál a lábléc maga is levágott lehet: ha a
            # nézetablak felső széléhez ér, a (csonka számjegyekből) olvasott idő
            # nem megbízható, és hamis kemény ellentmondást okozna (M8 benchmark:
            # egy 47 px-es szeleten „1:59” → téves illesztés és összevonás).
            box = case.conn.execute(
                "SELECT bbox_y FROM layout_regions WHERE observation_id = ? AND kind = 'footer'",
                (oid,)).fetchone()
            edge = frame["viewport_y"] + round(4 * frame["width"] / 360)  # type: ignore[index]
            if box is None or box[0] <= edge:
                match = None
        obs_info[oid] = _ObsInfo(oid, [f for f in body_flags if f in OCR_FLAGS], confidence,
                                 "attachment" in kinds)
        items.append(Item(
            key=oid, kind="message", top=obs["bbox_y"], bottom=obs["bbox_y"] + obs["bbox_height"],
            direction=obs["direction"], partial_top=bool(obs["is_partial_top"]),
            partial_bottom=bool(obs["is_partial_bottom"]),
            lines=tuple(x for x in (body or "").split("\n") if x.strip()),
            sender=(sender or "").strip() or None,
            time=f"{int(match.group(1))}:{match.group(2)}" if match else None,
            has_quote="quote" in kinds, has_attachment="attachment" in kinds,
        ))
    for region in case.conn.execute(
            "SELECT r.region_id, r.bbox_y, r.bbox_height, o.text FROM layout_regions r "
            "LEFT JOIN region_ocr o ON o.region_id = r.region_id "
            "WHERE r.frame_layout_id = ? AND r.kind = 'date_separator'", (layout_id,)).fetchall():
        items.append(Item(key=region["region_id"], kind="date", top=region["bbox_y"],
                          bottom=region["bbox_y"] + region["bbox_height"],
                          lines=(region["text"],) if region["text"] else ()))
    return sorted(items, key=lambda it: it.top)


#: Elválasztó nélküli idő a lábléc elején: pontosan 3–4 számjegy (pl. „935”).
BARE_TIME_RE = re.compile(r"^\s*(\d{3,4})(?!\d)")


def _separatorless_time(footer: str | None) -> re.Match[str] | None:
    """Kettőspont nélkül olvasott idő („935” → 9:35, „1049” → 10:49).

    Kis felbontásnál az OCR az apró kettőspontot elhagyhatja (M9 benchmark:
    720 px-en a látható idők ~3%-a így veszett el). Csak a lábléc ELEJÉN
    álló, pontosan 3–4 számjegyes csoportot fogadjuk el, érvényes óra (0–23) és
    perc (0–59) esetén; a kétértelmű alakot (pl. „9210”) nem találgatjuk.

    Returns:
        A ``TIME_RE``-vel azonos csoportszerkezetű egyezés (óra, perc), vagy ``None``.
    """
    bare = BARE_TIME_RE.match(footer or "")
    if bare is None:
        return None
    digits = bare.group(1)
    candidate = f"{digits[:-2]}:{digits[-2:]}"
    match = TIME_RE.fullmatch(candidate)
    if match is None or int(match.group(1)) > 23:
        return None
    return match


def _entity_time(entity: Entity) -> str | None:
    """Az üzenet ideje a nézetek alapján.

    A leggyakrabban olvasott idő; egyenlőségnél a hosszabb (az OCR a vezető
    számjegyet elhagyhatja, hozzá nem tesz – M9 vak benchmark: „1:31” ↔
    „11:31”), majd a legjobb nézeté. Idő nélküli legjobb nézetnél egy másik
    nézet ideje pótolja (az illesztés ellentmondó időket nem von össze).
    """
    times = [item.time for _, item in entity.sources if item.time]
    if not times:
        return None
    counts = Counter(times)
    best = entity.best.time
    return max(counts, key=lambda t: (counts[t], len(t), t == best))


def _entity_flags(entity: Entity, obs_info: dict[str, _ObsInfo]) -> tuple[list[str], str]:
    """Egy üzenet jelzései és szövege."""
    flags = set(entity.flags)
    lines, certain = entity.merged_lines()
    if all(item.partial for _, item in entity.sources):
        flags.add("partial_only")
        if not certain:
            flags.add("partial_merge_unverified")
    if entity.best.direction == "unknown":
        flags.add("direction_unknown")
    info = obs_info.get(entity.best.key)
    if info is not None:
        flags.update(info.flags)
    return sorted(flags), "\n".join(lines)


def _month_number(word: str) -> int | None:
    """Hónapnév (vagy legalább 3 betűs rövidítése) → sorszám; ismeretlennél ``None``.

    A rövidítés egyértelmű kell legyen (pl. ``nov`` → 11; a ``ma`` túl rövid).
    """
    if word in MONTHS:
        return MONTHS[word]
    hits = {n for name, n in MONTHS.items() if len(word) >= 3 and name.startswith(word)}
    return hits.pop() if len(hits) == 1 else None


def parse_full_date(text: str | None) -> tuple[int, int, int] | None:
    """Teljes (év-hó-nap) dátum a dátumelválasztó szövegéből.

    Elfogadott alakok: számos (``2026. 11. 29.``, ``2026-11-29``) és hónapnevű
    magyar/angol (``2026. november 29.``, ``November 29, 2026``,
    ``29 November 2026``). A hónapnevet ékezet nélkül, kisbetűsítve vetjük
    össze, így az OCR ékezethibája (``marcius``) nem akadály. Relatív alak
    (``Ma``, ``Tegnap``, ``Today``) és év nélküli dátum nem teljes.

    Returns:
        (év, hónap, nap), vagy ``None``.
    """
    if not text:
        return None
    match = FULL_DATE_RE.search(text)
    if match is not None:
        return int(match.group(1)), int(match.group(2)), int(match.group(3))
    folded = "".join(c for c in unicodedata.normalize("NFKD", text.lower())
                     if not unicodedata.combining(c))
    for regex, order in ((NAMED_YMD_RE, "ymd"), (NAMED_MDY_RE, "mdy"), (NAMED_DMY_RE, "dmy")):
        for found in regex.finditer(folded):
            parts = dict(zip(order, found.groups(), strict=True))
            month = _month_number(parts["m"])
            if month is not None:
                return int(parts["y"]), month, int(parts["d"])
    return None


def _timestamp(date_text: str | None, time_text: str | None) -> tuple[str | None, str | None,
                                                                      str]:
    """(nyers, normalizált, állapot) időbélyeg; időzóna soha nem kerül bele."""
    raw = " ".join(x for x in (date_text, time_text) if x) or None
    if time_text is None:
        return raw, None, "unknown"
    parsed = parse_full_date(date_text)
    if parsed is None:
        return raw, None, "observed"
    year, month, day = parsed
    hour, minute = (int(x) for x in time_text.split(":"))
    if not (1 <= month <= 12 and 1 <= day <= 31 and hour < 24):
        return raw, None, "observed"
    return raw, f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}", "observed"


def _store(case: CaseHandle, evidence_id: str, job_id: str, segments: list[Segment],
           frames: list[FrameView], obs_info: dict[str, _ObsInfo],
           break_reasons: dict[str, str], examiner: str,
           profile: str | None) -> ReconJobResult:
    """Szegmensek, üzenetek, források, FTS és gapek rögzítése egy tranzakcióban."""
    now = utc_now_iso()
    position = {f.frame_id: f.position_us for f in frames}
    flag_counts: Counter[str] = Counter()
    messages = 0
    review = 0
    with db.transaction(case.conn):
        previous_end: int | None = None
        for index, segment in enumerate(segments):
            conversation_id = str(uuid.uuid4())
            case.conn.execute(
                "INSERT INTO conversations (conversation_id, case_id, evidence_id, "
                "segment_index, layout_profile, job_id) VALUES (?, ?, ?, ?, ?, ?)",
                (conversation_id, case.case_id, evidence_id, index, profile, job_id))
            first = segment.frames[0]
            if index > 0:
                case.conn.execute(
                    "INSERT INTO gaps (gap_id, evidence_id, conversation_id, job_id, reason, "
                    "start_us, end_us, uncertainty, created_utc) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (str(uuid.uuid4()), evidence_id, conversation_id, job_id, "segment_break",
                     previous_end, position.get(first),
                     break_reasons.get(first, "alignment_failed"), now))
            previous_end = position.get(segment.frames[-1])
            order = 0
            date_text: str | None = None
            last_minutes: int | None = None
            for entity in segment.entities:
                if entity.kind == "date":
                    date_text = " ".join(entity.best.lines) or date_text
                    last_minutes = None
                    continue
                flags, text = _entity_flags(entity, obs_info)
                # A legjobb nézet ideje; ha ott a lábléc nem volt olvasható, egy
                # másik nézeté. Ütközés nem lehet: az illesztés eltérő idejű
                # nézeteket nem von össze (kemény feltétel) – M9 benchmark: a
                # látható idő ~5%-a így veszett el.
                time_text = _entity_time(entity)
                if time_text is not None:
                    hh, mm = (int(x) for x in time_text.split(":"))
                    minutes = hh * 60 + mm
                    if last_minutes is not None and minutes < last_minutes:
                        # Ellentmondás: a felület sorrendje marad, csak jelöljük.
                        flags = sorted({*flags, "time_order_conflict"})
                    last_minutes = minutes
                raw, normalized, ts_status = _timestamp(date_text, time_text)
                message_id = str(uuid.uuid4())
                status = "needs_review" if flags else "unreviewed"
                attachment = any(obs_info.get(it.key) and obs_info[it.key].has_attachment
                                 for _, it in entity.sources)
                case.conn.execute(
                    "INSERT INTO messages (message_id, conversation_id, order_index, direction, "
                    "sender_label, text_candidate, review_status, is_partial, timestamp_raw, "
                    "timestamp_normalized, timestamp_status, attachment_note, origin, revision, "
                    "created_utc, updated_utc, job_id, reconstruction_flags_json, "
                    "original_order_index) VALUES "
                    "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'reconstructed', 1, ?, ?, ?, ?, ?)",
                    (message_id, conversation_id, order, entity.best.direction,
                     entity.best.sender, text or None, status,
                     int(all(it.partial for _, it in entity.sources)), raw, normalized,
                     ts_status, "képcsatolmány" if attachment else None, now, now, job_id,
                     json.dumps(flags), order))
                best_key = entity.best.key
                for _, item in entity.sources:
                    role = "primary" if item.key == best_key else (
                        "partial" if item.partial else "repeat_view")
                    case.conn.execute(
                        "INSERT INTO message_sources (message_id, observation_id, role, "
                        "created_utc) VALUES (?, ?, ?, ?)", (message_id, item.key, role, now))
                if text:
                    for table in ("messages_fts", "messages_fts_folded"):
                        case.conn.execute(
                            f"INSERT INTO {table} (message_id, source, body) "  # noqa: S608
                            "VALUES (?, 'ocr', ?)", (message_id, text))
                order += 1
                messages += 1
                review += int(bool(flags))
                flag_counts.update(flags)
        # M6: a korábbi munkaváltozat review-döntéseinek átvitele, és az új
        # rekonstrukció aktiválása – ugyanebben a tranzakcióban.
        carry = carry_over_and_activate(case.conn, evidence_id, job_id, examiner, now)
        review = int(case.conn.execute(
            "SELECT COUNT(*) FROM messages WHERE job_id = ? AND review_status = 'needs_review'",
            (job_id,)).fetchone()[0])
        case.conn.execute("UPDATE jobs SET status = 'SUCCEEDED', finished_utc = ? "
                          "WHERE job_id = ?", (now, job_id))
        audit.append_event(
            case.conn, actor=examiner, action="process_complete", object_id=job_id,
            details={"kind": JOB_KIND, "segments": len(segments), "messages": messages,
                     "needs_review": review, "flags": dict(flag_counts)})
    return ReconJobResult(job_id, "SUCCEEDED", False, len(segments), messages, review,
                          dict(flag_counts), carry.to_dict())
