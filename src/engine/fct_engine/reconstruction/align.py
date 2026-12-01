"""Beszélgetés-rekonstrukció: képkockák elemsorainak illesztése (tiszta algoritmus).

Cél:
    A plan.md 6.5 szakasza: egymás utáni nézetablakok illesztése görgetés,
    relatív pozíció, szomszédos buborékok, szöveg, idő és irány alapján, úgy,
    hogy
    - szövegazonosság önmagában SOHA ne vonjon össze (két külön „OK” buborék
      két üzenet marad);
    - a bizonytalan összevonás kézi review-ra kerüljön, ne csendes döntés legyen;
    - részleges üzenet csak egyértelmű átfedésnél egyesüljön, minden darab
      forrása megmaradjon;
    - vágás / chatváltás / folytonossági szakadás új szegmenst nyisson.

Modell:
    Minden képkocka egy fentről lefelé rendezett elemsor (:class:`Item`):
    üzenetbuborék vagy dátumelválasztó. A szegmens globális sora
    (:class:`Entity` lista) egy összefüggő sorozat; minden képkocka elemsora
    ennek egy *összefüggő* szelete. Az új képkocka (B) illesztése az előző
    képkockához (A) tartozó szeletet érintő **eltolások** közül választ.

Egy eltolás akkor érvényes, ha:
    1. minden átfedő pár tartalmilag összeférhető (:func:`compatibility`);
    2. az A-ban is látott párok függőleges eltolása (Δy) egységes – egyetlen
       görgetés magyarázza őket;
    3. nincs láthatósági ellentmondás: B egy „új” (nem párosított) eleme A
       koordinátáiba vetítve nem eshet TELJESEN A nézetablakába (akkor A-n
       látnunk kellett volna), és fordítva.
    A 3. pont dönti el a csak szöveg alapján kétes eseteket (ismétlődő
    azonos üzenetek): nem a szöveg, hanem a geometria.

    4. van legalább egy TARTALMI bizonyíték (M9): szövegegyezés legalább a
       csonkolt darabok küszöbén, vagy azonos látható idő. Egy szöveg és idő
       nélküli csonkolt darab egyedül nem igazolhatja a folytonosságot (M9 vak
       benchmark: egy ilyen „illesztés” a már meglévő üzeneteket rossz helyre,
       másodszor is felvette → téves összevonás).

OCR-hibatűrés (M9):
    - Az idő akkor kemény ellentmondás, ha az elveszett vezető számjegy sem
      magyarázza (az OCR a „11:31”-ből „1:31”-et olvashat): :func:`times_conflict`.
    - A szövegösszevetés ékezet nélkül történik (az OCR az ékezetes betűt
      gyakran ékezet nélkül vagy hasonló jellel olvassa: „Üzenet” ↔ „Uzenet”,
      „ő” ↔ „6”); a kimenő szöveg ettől nem változik.

Eredmény:
    A legjobb pontszámú érvényes eltolás; ha a második legjobb közel azonos
    pontszámú és más hozzárendelést adna → ``ambiguous`` (review). Ha nincs
    érvényes eltolás → ``valid = False`` → a hívó új szegmenst nyit.

Korlátozások:
    - Az illesztés mindig az előző (feldolgozott) képkockához viszonyít; ha két
      képkocka között nincs közös elem, a folytonosság nem igazolható → új
      szegmens (a későbbi összekapcsolás vizsgálói döntés).
    - A pontszámok heurisztikusak; a küszöbök a :class:`ReconConfig`-ban.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Literal

#: Az elem fajtája.
ItemKind = Literal["message", "date"]


@dataclass(frozen=True)
class Item:
    """Egy képkockán látott elem (buborék vagy dátumelválasztó).

    Attributes:
        key: Forrásazonosító (observation_id vagy layout_region_id).
        kind: ``message`` vagy ``date``.
        top: Felső él (képkocka-pixel).
        bottom: Alsó él (kizárólagos).
        direction: ``incoming`` / ``outgoing`` / ``unknown`` (dátumnál ``unknown``).
        partial_top: A teteje le van vágva.
        partial_bottom: Az alja le van vágva.
        lines: Az OCR-szöveg sorai (törzs; dátumnál a dátumszöveg).
        sender: Feladócímke szövege, ha van.
        time: Lábléc-idő szövege, ha van.
        has_quote: Van-e idézet.
        has_attachment: Van-e csatolmány.
    """

    key: str
    kind: ItemKind
    top: int
    bottom: int
    direction: str = "unknown"
    partial_top: bool = False
    partial_bottom: bool = False
    lines: tuple[str, ...] = ()
    sender: str | None = None
    time: str | None = None
    has_quote: bool = False
    has_attachment: bool = False

    @property
    def partial(self) -> bool:
        """Csonkolt-e (bármelyik végén)."""
        return self.partial_top or self.partial_bottom

    @property
    def height(self) -> int:
        """Látható magasság pixelben."""
        return self.bottom - self.top

    def reliable_lines(self) -> tuple[str, ...]:
        """A teljesen látható sorok: a levágott élhez eső (félbevágott) sor nélkül."""
        lines = list(self.lines)
        if self.partial_top and lines:
            lines = lines[1:]
        if self.partial_bottom and lines:
            lines = lines[:-1]
        # A 3-nál kevesebb betűt/számjegyet tartalmazó sor (pl. „..”) nem
        # tartalmi bizonyíték, csak OCR-zaj a levágott perem közelében (M9
        # benchmark: egy ilyen sor miatt bukott el egy egyébként helyes illesztés).
        return tuple(x for x in lines if sum(c.isalnum() for c in x) >= 3)


@dataclass(frozen=True)
class FrameView:
    """Egy képkocka elemsora.

    Attributes:
        frame_id: A képkocka azonosítója.
        position_us: Videóidő (vagy ``None``).
        viewport_top: A nézetablak teteje (px).
        viewport_bottom: A nézetablak alja (px, kizárólagos).
        px_per_dp: Pixel / dp (a tűrések felbontásfüggetlenségéhez).
        items: Az elemek fentről lefelé.
    """

    frame_id: str
    position_us: int | None
    viewport_top: int
    viewport_bottom: int
    px_per_dp: float
    items: tuple[Item, ...]


@dataclass(frozen=True)
class ReconConfig:
    """Az illesztés küszöbei.

    Attributes:
        text_match: Teljes (nem csonkolt) buborékok szöveg-hasonlóságának alsó
            határa (0–1, normalizált szerkesztési távolság alapján).
        partial_containment: Csonkolt elem megbízható sorainak hányada, amely a
            másik elem szövegében (sorrendben) megtalálható kell legyen.
        height_tolerance_dp: Két teljes buborék magasságának megengedett eltérése.
        shift_tolerance_dp: A párok Δy-jának megengedett eltérése a mediántól.
        ambiguity_margin: Ha a második legjobb érvényes eltolás pontszáma ennyin
            belül van, a döntés kétértelmű (review).
    """

    text_match: float = 0.85
    partial_containment: float = 0.75
    height_tolerance_dp: float = 4.0
    shift_tolerance_dp: float = 6.0
    ambiguity_margin: float = 0.5


@dataclass
class Entity:
    """A rekonstruált sor egy eleme (üzenet vagy dátumelválasztó).

    Attributes:
        kind: Fajta.
        sources: (képkocka-azonosító, elem) párok – minden megfigyelés megmarad.
        flags: Review-jelzések (pl. ``ambiguous_alignment``).
    """

    kind: ItemKind
    sources: list[tuple[str, Item]] = field(default_factory=list)
    flags: set[str] = field(default_factory=set)

    @property
    def best(self) -> Item:
        """A legteljesebb megfigyelés: nem csonkolt előnyben, majd a leghosszabb szöveg."""
        return max((item for _, item in self.sources),
                   key=lambda it: (not it.partial, len("".join(it.lines)), it.height))

    def merged_lines(self) -> tuple[tuple[str, ...], bool]:
        """Az üzenet sorai; csak csonkolt megfigyeléseknél a darabok egyesítése.

        Returns:
            (sorok, egyértelmű volt-e). Ha van teljes megfigyelés, annak sorai
            (egyértelmű). Különben a darabok átfedés szerinti egyesítése; ha
            két darab között nincs közös sor, a darabok közé ``[…]`` kerül, és
            az egyesítés nem egyértelmű (review).
        """
        full = [item for _, item in self.sources if not item.partial]
        if full:
            return self.best.lines, True
        parts = sorted((item for _, item in self.sources),
                       key=lambda it: (not it.partial_bottom, it.partial_top))
        merged: list[str] = list(parts[0].reliable_lines()) if parts else []
        certain = True
        for item in parts[1:]:
            lines = list(item.reliable_lines())
            merged, ok = _stitch(merged, lines)
            certain = certain and ok
        return tuple(merged), certain


def _stitch(head: list[str], tail: list[str]) -> tuple[list[str], bool]:
    """Két sorlista egyesítése a leghosszabb átfedés (head vége = tail eleje) mentén."""
    if not head:
        return tail, True
    if not tail:
        return head, True
    nh, nt = [normalize_text(x) for x in head], [normalize_text(x) for x in tail]
    for size in range(min(len(head), len(tail)), 0, -1):
        if nh[-size:] == nt[:size]:
            return head + tail[size:], True
    # Tartalmazás (a darab teljesen benne van a másikban).
    joined_h, joined_t = "\n".join(nh), "\n".join(nt)
    if joined_t in joined_h:
        return head, True
    if joined_h in joined_t:
        return tail, True
    return head + ["[…]"] + tail, False


def normalize_text(text: str) -> str:
    """Összevetéshez normalizált szöveg: kisbetű, ékezet nélkül, egységes szóköz.

    Az ékezetek elhagyása (M9) az OCR leggyakoribb tévesztéseit semlegesíti
    („Üzenet” ↔ „Uzenet”); csak az összevetéshez használjuk, a tárolt és
    exportált szöveg érintetlen.
    """
    folded = "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                     if not unicodedata.combining(c))
    return " ".join(folded.split())


def times_conflict(a: str | None, b: str | None) -> bool:
    """Két látható idő kemény ellentmondása (óra:perc alakban).

    Nem ellentmondás, ha bármelyik hiányzik, ha azonosak, vagy ha az egyik az
    elveszett vezető számjeggyel magyarázható („1:31” ↔ „11:31”, azonos perc,
    az óra a másik óra végződése) – M9 vak benchmark: az OCR elhagyta az első
    számjegyet, és ez hamis szegmenshatárt okozott.
    """
    if not a or not b:
        return False
    if normalize_text(a) == normalize_text(b):
        return False
    ha, _, ma = a.partition(":")
    hb, _, mb = b.partition(":")
    if ma and ma == mb and ha and hb and ha != hb:
        short, long_ = sorted((ha, hb), key=len)
        if len(long_) == len(short) + 1 and long_.endswith(short):
            return False
    return True


def text_similarity(a: str, b: str) -> float:
    """Normalizált szerkesztési hasonlóság (1 = azonos, 0 = teljesen eltérő)."""
    na, nb = normalize_text(a), normalize_text(b)
    if not na and not nb:
        return 1.0
    longest = max(len(na), len(nb))
    prev = list(range(len(nb) + 1))
    for i, ca in enumerate(na, start=1):
        cur = [i] + [0] * len(nb)
        for j, cb in enumerate(nb, start=1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        prev = cur
    return 1.0 - prev[-1] / longest


def _containment(part: tuple[str, ...], whole: tuple[str, ...]) -> float:
    """A ``part`` sorainak hányada, amely (sorrendben) a ``whole`` soraiban szerepel."""
    if not part:
        return 0.0
    targets = [normalize_text(x) for x in whole]
    found, start = 0, 0
    for line in part:
        norm = normalize_text(line)
        for idx in range(start, len(targets)):
            if text_similarity(norm, targets[idx]) >= 0.85:
                found += 1
                start = idx + 1
                break
    return found / len(part)


def compatibility(a: Item, b: Item, cfg: ReconConfig, px_per_dp: float) -> float | None:
    """Két elem összeférhetősége; ``None`` = biztosan NEM ugyanaz az elem.

    A kemény ellentmondások (eltérő irány, idő, feladó, idézet/csatolmány
    jelenlét, magasság) kizárnak. A szöveg-hasonlóság a pontszámot adja; a
    csonkolt elemeknél a megbízható sorok tartalmazása számít. Szöveg nélküli
    csonkolt darab gyenge pozitív (0,1): a geometria dönti el.

    Returns:
        Hasonlósági pontszám (0–1), vagy ``None``.
    """
    if a.kind != b.kind:
        return None
    if a.kind == "date":
        if not a.lines or not b.lines:
            return 0.1
        sim = text_similarity(" ".join(a.lines), " ".join(b.lines))
        # Eltérő dátumszöveg nem kemény ellentmondás, csak gyenge pár: a
        # dátum-OCR a leggyengébb láncszem (kis, rövid szöveg), és egy hibás
        # olvasat miatt szétbontani a beszélgetést aránytalan kár (M9 harmadik
        # kör, Viber sötét téma: „Nov 21” → „Ger)”). A sorrendet a geometria dönti el.
        return sim if sim >= 0.6 else 0.1
    if "unknown" not in (a.direction, b.direction) and a.direction != b.direction:
        return None
    if times_conflict(a.time, b.time):
        return None
    if a.sender and b.sender and text_similarity(a.sender, b.sender) < 0.8:
        return None
    if not a.partial and not b.partial:
        if a.has_quote != b.has_quote or a.has_attachment != b.has_attachment:
            return None
        if abs(a.height - b.height) > cfg.height_tolerance_dp * px_per_dp:
            return None
        sim = text_similarity("\n".join(a.lines), "\n".join(b.lines))
        return sim if sim >= cfg.text_match else None
    # Legalább az egyik csonkolt: a megbízható sorok tartalmazása.
    part, whole = (a, b) if a.partial and (not b.partial or len(a.lines) <= len(b.lines)) \
        else (b, a)
    reliable = part.reliable_lines()
    if not reliable:
        return 0.1
    score = _containment(reliable, whole.lines)
    if score < cfg.partial_containment and not whole.partial and whole.lines:
        # Fordított irány: a TELJES nézet minden sora megvan a darabban. A darab
        # többletsorai a layout elmaradt alrégiói lehetnek (pl. egy csonkolt
        # buborékon fel nem ismert idézet vagy feladócímke törzsszövegként) – M8
        # benchmark, hangolási rész: emiatt esett szét egy beszélgetés.
        score = max(score, _containment(whole.lines, part.lines))
    if score < cfg.partial_containment and part.time and whole.time:
        # Azonos látható idő (a kemény feltétel fent már ellenőrizte) ÉS a teljes
        # OCR-szöveg erős egyezése: a levágás nem érintette a szöveget, csak egy
        # OCR-hiba rontotta el az egyetlen „megbízható” sort (M9 benchmark,
        # Viber: „hűtő” ↔ „hutd” miatt hamis szegmenshatár keletkezett).
        whole_sim = text_similarity("\n".join(part.lines), "\n".join(whole.lines))
        if whole_sim >= cfg.text_match:
            score = whole_sim
    return score if score >= cfg.partial_containment else None


def entity_compatibility(entity: Entity, item: Item, cfg: ReconConfig,
                         px_per_dp: float) -> float | None:
    """Egy új elem és egy entitás (minden eddigi nézete) összeférhetősége.

    - **Kemény ellentmondás** (eltérő irány, idő, feladó, fajta) bármely
      nézettel → ``None``: egy nézet sem írhatja felül a másik bizonyítékát.
    - **Tartalmi pontszám:** a legjobban egyező nézeté. Egy csonkolt nézet
      hibás szövege (pl. egy levágott idézet törzsszövegnek olvasva) így nem
      teheti érvénytelenné a helyes illesztést (M8 benchmark, hangolási rész:
      emiatt egy szomszédos üzenet darabja tévesen összevonódott).

    Returns:
        A legjobb pontszám, vagy ``None``.
    """
    scores = []
    for _, source in entity.sources:
        if source.kind != item.kind:
            return None
        if source.kind == "message":
            directions = {source.direction, item.direction}
            if "unknown" not in directions and len(directions) > 1:
                return None
            if times_conflict(source.time, item.time):
                return None
            if source.sender and item.sender and \
                    text_similarity(source.sender, item.sender) < 0.8:
                return None
        score = compatibility(source, item, cfg, px_per_dp)
        if score is not None:
            scores.append(score)
    return max(scores) if scores else None


@dataclass(frozen=True)
class Alignment:
    """Egy képkocka illesztésének eredménye.

    Attributes:
        valid: Van-e érvényes eltolás (különben új szegmens kell).
        offset: A választott eltolás: B[j] ↔ G[offset + j].
        ambiguous: A második legjobb érvényes eltolás közel azonos pontszámú.
        score: A választott eltolás pontszáma.
        candidates: Az érvényes eltolások száma (diagnosztika).
    """

    valid: bool
    offset: int = 0
    ambiguous: bool = False
    score: float = 0.0
    candidates: int = 0


def _ref_edge(item: Item) -> tuple[str, int]:
    """A Δy-méréshez használt él: csonkolt tetejűnél az alsó, egyébként a felső."""
    return ("bottom", item.bottom) if item.partial_top else ("top", item.top)


def align(sequence: list[Entity], prev: FrameView, prev_entities: list[Entity],
          frame: FrameView, cfg: ReconConfig) -> Alignment:
    """Egy új képkocka illesztése a szegmens sorához.

    Args:
        sequence: A szegmens globális sora (fentről lefelé).
        prev: Az előző (már illesztett) képkocka.
        prev_entities: Az előző képkocka elemeihez tartozó entitások (sorrendben).
        frame: Az új képkocka.
        cfg: Küszöbök.

    Returns:
        Az illesztés eredménye.
    """
    if not frame.items:
        return Alignment(False)
    index_of = {id(entity): i for i, entity in enumerate(sequence)}
    prev_idx = [index_of[id(e)] for e in prev_entities]
    prev_item_of = {index_of[id(e)]: item for e, item in zip(prev_entities, prev.items,
                                                                strict=True)}
    tol = cfg.shift_tolerance_dp * frame.px_per_dp
    n = len(frame.items)
    lo, hi = (min(prev_idx) - n + 1, max(prev_idx)) if prev_idx else (0, len(sequence))
    results: list[tuple[float, int, tuple[int | None, ...], bool]] = []
    for offset in range(lo, hi + 1):
        score = 0.0
        shifts: list[float] = []
        mapping: list[int | None] = []
        ok = True
        touches_prev = False
        strong = False
        evidence = False
        for j, item in enumerate(frame.items):
            g = offset + j
            if g < 0 or g >= len(sequence):
                mapping.append(None)
                continue
            sim = entity_compatibility(sequence[g], item, cfg, frame.px_per_dp)
            if sim is None:
                ok = False
                break
            mapping.append(g)
            score += sim
            strong = strong or sim >= cfg.text_match
            # Tartalmi bizonyíték (4. feltétel): szövegegyezés, vagy azonos
            # (nem hiányzó) idő egy üzenetpárban.
            evidence = evidence or (item.kind == "message" and (
                sim >= cfg.partial_containment
                or (item.time is not None and any(
                    src.time and not times_conflict(src.time, item.time)
                    for _, src in sequence[g].sources))))
            if g in prev_item_of:
                touches_prev = True
                a = prev_item_of[g]
                edge_a, edge_b = _ref_edge(a), _ref_edge(item)
                if edge_a[0] == edge_b[0]:
                    shifts.append(edge_b[1] - edge_a[1])
        if not ok or not touches_prev or not evidence:
            continue
        if shifts:
            shifts.sort()
            median = shifts[len(shifts) // 2]
            if any(abs(s - median) > tol for s in shifts):
                continue
            if not _visibility_ok(frame, prev, prev_item_of, mapping, median, tol):
                continue
            # Geometriailag alátámasztott párok kis többletpontja.
            score += 0.25 * len(shifts)
        # „Erős” alternatíva: legalább egy biztos tartalmi egyezés ÉS geometriai
        # alátámasztás – ez minden kemény feltételt teljesítő, önálló magyarázat.
        results.append((score, offset, tuple(mapping), strong and bool(shifts)))
    if not results:
        return Alignment(False)
    results.sort(key=lambda r: r[0], reverse=True)
    best = results[0]
    # Kétértelmű, ha (a) egy másik eltolás közel azonos pontszámú, vagy (b) egy
    # másik, erős (tartalmilag és geometriailag is igazolt) eltolás is minden
    # kemény feltételt teljesít – pl. periodikus, egyforma üzenetek, ahol a
    # görgetés mértéke nem dönthető el. A pontszám ilyenkor csak a nagyobb
    # átfedést preferálja; ezt csendben nem fogadjuk el (review).
    ambiguous = any(r[2] != best[2] and (r[0] >= best[0] - cfg.ambiguity_margin or r[3])
                    for r in results[1:])
    return Alignment(True, best[1], ambiguous, best[0], len(results))


def _visibility_ok(frame: FrameView, prev: FrameView, prev_item_of: dict[int, Item],
                   mapping: list[int | None], shift: float, tol: float) -> bool:
    """Láthatósági ellentmondás-ellenőrzés (lásd a modul leírását, 3. pont).

    A dátumelválasztók kimaradnak a próbából: a dátumfelismerés a leggyengébb
    láncszem (kis, rövid szöveg; egy elmaradt vagy hamis találat gyakoribb),
    és egy dátum miatt szétbontani a beszélgetést aránytalan kár lenne – a
    láthatósági próba célja az ismétlődő ÜZENETEK eldöntése (M8 benchmark,
    hangolási rész: egy 2×9 px-es hamis „dátum” szegmenstörést okozott).
    """
    # B új (nem a szegmensben lévő) elemei A koordinátáiban.
    for item, g in zip(frame.items, mapping, strict=True):
        if g is None and item.kind != "date":
            top, bottom = item.top - shift, item.bottom - shift
            if top >= prev.viewport_top - tol and bottom <= prev.viewport_bottom + tol \
                    and not item.partial:
                return False
    # A elemei, amelyeknek B-ben meg kellene jelenniük, de nem párosultak.
    matched = {g for g in mapping if g is not None}
    for g, item in prev_item_of.items():
        if g in matched or item.kind == "date":
            continue
        top, bottom = item.top + shift, item.bottom + shift
        if top >= frame.viewport_top - tol and bottom <= frame.viewport_bottom + tol \
                and not item.partial:
            return False
    return True


@dataclass
class Segment:
    """Egy rekonstruált beszélgetés-szegmens.

    Attributes:
        entities: A sor (fentről lefelé = időrendben, ahogy a felületen látszik).
        frames: A szegmenshez tartozó képkockák.
    """

    entities: list[Entity] = field(default_factory=list)
    frames: list[str] = field(default_factory=list)


def reconstruct(frames: list[FrameView], cfg: ReconConfig | None = None,
                breaks_before: set[str] | None = None) -> list[Segment]:
    """A képkockák sorozatából szegmensek és rendezett entitások.

    Args:
        frames: A képkockák időrendben (csak támogatott layoutú képkockák).
        cfg: Küszöbök.
        breaks_before: Azon képkockák azonosítói, amelyek előtt kötelező az új
            szegmens (pl. vágás). Ilyenkor illesztés sem történik.

    Returns:
        A szegmensek.
    """
    cfg = cfg or ReconConfig()
    breaks = breaks_before or set()
    segments: list[Segment] = []
    current: Segment | None = None
    prev: FrameView | None = None
    prev_entities: list[Entity] = []
    for frame in frames:
        if not frame.items:
            continue
        result = Alignment(False)
        if current is not None and prev is not None and frame.frame_id not in breaks:
            result = align(current.entities, prev, prev_entities, frame, cfg)
        if not result.valid:
            current = Segment()
            segments.append(current)
            entities = []
            for item in frame.items:
                entity = Entity(item.kind, [(frame.frame_id, item)])
                current.entities.append(entity)
                entities.append(entity)
        else:
            assert current is not None  # noqa: S101 - az illesztés csak élő szegmensen fut
            entities = _apply(current, frame, result)
        current.frames.append(frame.frame_id)
        prev, prev_entities = frame, entities
    return segments


def _apply(segment: Segment, frame: FrameView, result: Alignment) -> list[Entity]:
    """Az illesztés alkalmazása: párosított elemek hozzárendelése, újak beszúrása."""
    seq = segment.entities
    start = result.offset
    # Előre (felül) beszúrandó elemek: g < 0.
    prepend = [Entity(item.kind, [(frame.frame_id, item)])
               for j, item in enumerate(frame.items) if start + j < 0]
    existing_len = len(seq)
    seq[0:0] = prepend
    shift = len(prepend)
    entities: list[Entity] = list(prepend)
    for j, item in enumerate(frame.items):
        g = start + j
        if g < 0:
            continue
        if g < existing_len:
            entity = seq[g + shift]
            entity.sources.append((frame.frame_id, item))
            if result.ambiguous:
                entity.flags.add("ambiguous_alignment")
            entities.append(entity)
        else:
            entity = Entity(item.kind, [(frame.frame_id, item)])
            if result.ambiguous:
                entity.flags.add("ambiguous_alignment")
            seq.append(entity)
            entities.append(entity)
    return entities
