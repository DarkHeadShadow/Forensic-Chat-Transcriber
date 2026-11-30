"""A teljes feldolgozási lánc vezérlése: képkocka → layout → OCR → rekonstrukció.

Cél:
    Egyetlen belépési pont a ``process`` CLI parancs és az M7 IPC worker
    számára (ADR 0001: a CLI és az IPC ugyanazt a szolgáltatási réteget hívja),
    egységes haladásjelzéssel és megszakítással.

Bemenet:
    Megnyitott ügy, bizonyíték, profil és az opcionális felülírások
    (OCR-nyelv, OCR-motor, stream).

Kimenet:
    :class:`ProcessOutcome` – a négy feladat eredménye; ``ok`` igaz, ha mind
    ``SUCCEEDED``.

Megszakítás:
    A ``cancel_check`` minden lépésnek átadódik; megszakításkor a futó feladat
    ``CANCELLED`` állapotú lesz, és ``CancelledByUser`` kivétel jön (a
    véglegesített korábbi lépések megmaradnak, ``--resume``-mal folytatható).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from fct_engine.layout.pipeline import LayoutJobResult, run_layout_job
from fct_engine.ocr.engine import OcrEngine
from fct_engine.ocr.paddle_engine import create_paddle_engine
from fct_engine.ocr.pipeline import OcrJobResult, run_ocr_job
from fct_engine.ocr.tesseract import create_tesseract_engine
from fct_engine.profile import load_profile
from fct_engine.reconstruction.pipeline import ReconJobResult, run_reconstruct_job
from fct_engine.storage.case import CaseHandle
from fct_engine.video.pipeline import FrameJobResult, run_frame_job

#: Haladásjelző: (lépés neve, feldolgozott, másodlagos számláló).
StageProgress = Callable[[str, int, int], None]


@dataclass(frozen=True)
class ProcessOutcome:
    """A négy feladat eredménye."""

    frames: FrameJobResult
    layout: LayoutJobResult
    ocr: OcrJobResult
    reconstruct: ReconJobResult

    @property
    def ok(self) -> bool:
        """Igaz, ha mind a négy lépés hibátlanul (``SUCCEEDED``) zárult."""
        return all(s == "SUCCEEDED" for s in (self.frames.status, self.layout.status,
                                              self.ocr.status, self.reconstruct.status))

    def to_dict(self) -> dict[str, object]:
        """JSON-szerializálható alak (a ``process --json`` kimenete)."""
        return {**self.frames.to_dict(), "layout": self.layout.to_dict(),
                "ocr": self.ocr.to_dict(), "reconstruct": self.reconstruct.to_dict()}


def run_process(case: CaseHandle, evidence_id: str, *, profile_name: str, examiner: str,
                lang: str | None = None, ocr_engine: str | None = None,
                stream_index: int | None = None, resume: bool = False,
                progress: StageProgress | None = None,
                cancel_check: Callable[[], bool] | None = None) -> ProcessOutcome:
    """A teljes lánc futtatása (minden lépés idempotens, újrahasznosít).

    Args:
        case: A megnyitott ügy.
        evidence_id: A bizonyíték.
        profile_name: A feldolgozási profil (pl. ``signal-android``).
        examiner: Vizsgálóazonosító.
        lang: OCR-nyelvek (``hun,eng``); ``None`` esetén a profilé.
        ocr_engine: OCR-motor felülírása (``tesseract`` / ``paddleocr``).
        stream_index: Kifejezetten választott videóstream.
        resume: Befejezetlen korábbi feladat utáni újraindítás.
        progress: Haladásjelző (lépés, számláló, számláló).
        cancel_check: Megszakítás-ellenőrző.

    Returns:
        A négy feladat eredménye.
    """
    profile = load_profile(profile_name)

    def stage(name: str) -> Callable[[int, int], None] | None:
        """A lépésnévvel kiegészített haladásjelző."""
        if progress is None:
            return None
        return lambda a, b: progress(name, a, b)

    frames = run_frame_job(case, evidence_id, examiner=examiner, config=profile.selection,
                           profile=profile_name, resume=resume, stream_index=stream_index,
                           progress=stage("frames"), cancel_check=cancel_check)
    layout = run_layout_job(case, evidence_id, frames.job_id, examiner=examiner,
                            profile=profile, resume=resume, progress=stage("layout"),
                            cancel_check=cancel_check)
    # OCR a layout buborék-alrégióin (a nyelv felülírja a profilt).
    settings = profile.ocr
    if lang:
        settings = settings.with_languages(lang.replace(",", "+"))
    # A motorválasztás felülírásakor a másik motor modellrögzítései nem vihetők át.
    if ocr_engine and ocr_engine != settings.engine:
        settings = replace(settings, engine=ocr_engine, model_sha256={})
    engine: OcrEngine
    if settings.engine == "tesseract":
        engine = create_tesseract_engine(settings.model_sha256)
    else:
        engine = create_paddle_engine(settings.model_sha256)
    ocr = run_ocr_job(case, evidence_id, layout.job_id, examiner=examiner, engine=engine,
                      settings=settings, resume=resume, progress=stage("ocr"),
                      cancel_check=cancel_check)
    if progress is not None:
        progress("reconstruct", 0, 0)
    recon = run_reconstruct_job(case, evidence_id, frames_job_id=frames.job_id,
                                layout_job_id=layout.job_id, ocr_job_id=ocr.job_id,
                                examiner=examiner, resume=resume)
    return ProcessOutcome(frames, layout, ocr, recon)
