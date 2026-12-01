"""MiniCPM-OCR adapter helyi Ollama-futtatóval (M10, opcionális AI OCR).

Cél:
    A plan.md M10 szakasza: külön adapter a MiniCPM-OCR(-HUN) modellhez. Az
    adapter a semleges ``OcrEngine`` szerződést is teljesíti (benchmarkhoz),
    de az ügyben a kimenete KIZÁRÓLAG elkülönített javaslat lehet
    (``ai/suggestions.py``), amely sosem írja felül a hagyományos OCR-t.

Futtatás:
    A modellt a vizsgálói gépen futó Ollama szolgálja ki (a MINICPM_OCR_HUN
    projekt is ezt a futtatót használja CPU-n). Az FCT csak a loopback címre
    csatlakozik (``ai/local_endpoint.py``). Modellt NEM tölt le: ha a kért
    modell nincs a helyi futtatón, ``ai_model_not_found`` hibát ad (a plan.md
    szerint modelldownload nincs).

Reprodukálhatóság és audit:
    - A modell azonosítója a futtató által közölt lenyomat (digest, SHA-256);
      a futtató verziója is rögzül.
    - Determinisztikus mintavétel: ``temperature = 0``, rögzített ``seed``; a
      gondolkodó mód kikapcsolva (``think = false``), hogy a kimenet csak a
      felismert szöveg legyen.
    - A prompt rögzített és verziózott (:data:`PROMPT_VERSION`); a lenyomata
      minden javaslatnál tárolódik.

Korlátozások:
    - A modell kimenetéhez nincs szóbefoglaló és bizonyosság (``words = ()``,
      ``confidence = None``): a javaslat nem helyezhető el szavanként a képen.
    - A CPU-s futás lassabb a Tesseractnál; az elszabadult kimenetet a
      tokenkorlát (:attr:`AiSettings.max_tokens`) és az időkorlát vágja el.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from dataclasses import dataclass, field

from fct_engine.ai import DEFAULT_ENDPOINT, DEFAULT_MODEL
from fct_engine.ai.local_endpoint import LocalJsonClient
from fct_engine.errors import InputError, ProcessingError
from fct_engine.ocr.engine import EngineInfo, OcrConfig, OcrResult
from fct_engine.selection.metrics import BgrImage
from fct_engine.video.frame_store import encode_png

#: Az adapter neve (az ``ai_suggestions.engine`` oszlopba kerül).
ENGINE_NAME = "minicpm-ocr"


#: A prompt verziója; a szöveg változása új verziót kap (a javaslatok így
#: verziónként szétválaszthatók).
PROMPT_VERSION = "fct-ocr-hu/1"

#: A rögzített prompt. Magyarul kérjük, mert a modell a prompt nyelvét
#: követi; a „változtatás nélkül” a helyesírási „javítást” hivatott tiltani
#: (forenzikailag a látott szöveg kell, nem a helyes).
PROMPT = ("Írd ki pontosan a képen látható szöveget, változtatás nélkül. "
          "Csak a szöveget add vissza.")


@dataclass(frozen=True)
class AiSettings:
    """Az AI OCR futtatás beállításai.

    Attributes:
        endpoint: A helyi futtató címe (csak loopback).
        model: A futtatón lévő modell neve.
        timeout_s: Egy kivágás időkorlátja másodpercben.
        max_tokens: A kimenet tokenkorlátja (elszabadult ismétlés ellen; egy
            buborék szövege ennek jellemzően töredéke).
        seed: Rögzített véletlenmag (determinisztikus mintavétel).
    """

    endpoint: str = DEFAULT_ENDPOINT
    model: str = DEFAULT_MODEL
    timeout_s: float = 120.0
    max_tokens: int = 384
    seed: int = 0

    def params(self) -> dict[str, object]:
        """A mintavételi paraméterek (a javaslat ``params_json`` mezőjébe)."""
        return {"temperature": 0, "seed": self.seed, "num_predict": self.max_tokens,
                "think": False, "prompt_version": PROMPT_VERSION}


@dataclass(frozen=True)
class AiOutput:
    """Egy kivágás AI-kimenete.

    Attributes:
        text: A nyers kimenet (vezető/záró szóköz nélkül).
        truncated: A tokenkorlát miatt szakadt-e meg.
        input_sha256: A modellnek átadott PNG lenyomata.
        duration_ms: Futásidő.
    """

    text: str
    truncated: bool
    input_sha256: str
    duration_ms: int


def prompt_sha256() -> str:
    """A rögzített prompt SHA-256 lenyomata."""
    return hashlib.sha256(PROMPT.encode("utf-8")).hexdigest()


@dataclass
class MiniCpmOcrEngine:
    """MiniCPM-OCR a helyi Ollamán (``OcrEngine`` szerződéssel is).

    Attributes:
        settings: A futtatási beállítások.
    """

    settings: AiSettings = field(default_factory=AiSettings)
    _client: LocalJsonClient | None = None
    _info: EngineInfo | None = None

    def client(self) -> LocalJsonClient:
        """A loopback-ellenőrzött kliens (első híváskor jön létre)."""
        if self._client is None:
            self._client = LocalJsonClient.create(self.settings.endpoint, self.settings.timeout_s)
        return self._client

    def info(self, languages: str = "hun+eng") -> EngineInfo:
        """A futtató verziója és a modell lenyomata.

        A nyelvi paraméter csak a szerződés miatt van: a modell nyelvfüggetlen.

        Raises:
            ProcessingError: A futtató nem érhető el.
            InputError: A modell nincs a helyi futtatón (``ai_model_not_found``);
                letöltést nem kezdeményezünk.
        """
        if self._info is not None:
            return self._info
        client = self.client()
        version = client.request("GET", "/api/version").get("version")
        tags = client.request("GET", "/api/tags").get("models")
        digest = None
        if isinstance(tags, list):
            for entry in tags:
                if isinstance(entry, dict) and entry.get("name") == self.settings.model:
                    digest = entry.get("digest")
                    break
        if not isinstance(digest, str) or not digest:
            raise InputError("ai_model_not_found",
                             "A kért modell nincs a helyi AI-futtatón (letöltés nem történik).",
                             {"model": self.settings.model})
        self._info = EngineInfo(ENGINE_NAME, f"ollama {version}",
                                {self.settings.model: digest})
        return self._info

    def suggest(self, image: BgrImage) -> AiOutput:
        """Egy kivágás felolvastatása a modellel.

        Args:
            image: A kivágás (BGR; nem módosul).

        Returns:
            A nyers kimenet és metaadatai.

        Raises:
            ProcessingError: Futtatóhiba, időtúllépés, hibás válasz.
        """
        png = encode_png(image)
        payload: dict[str, object] = {
            "model": self.settings.model,
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "seed": self.settings.seed,
                        "num_predict": self.settings.max_tokens},
            "messages": [{"role": "user", "content": PROMPT,
                          "images": [base64.b64encode(png).decode("ascii")]}],
        }
        start = time.perf_counter()
        response = self.client().request("POST", "/api/chat", payload)
        duration = int((time.perf_counter() - start) * 1000)
        message = response.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise ProcessingError("ai_bad_response", "Az AI-válaszban nincs szöveg.",
                                  {"keys": sorted(response)})
        return AiOutput(content.strip(), response.get("done_reason") == "length",
                        hashlib.sha256(png).hexdigest(), duration)

    def recognize(self, image: BgrImage, languages: str, config: OcrConfig) -> OcrResult:
        """``OcrEngine`` szerződés (benchmarkhoz): a kimenet szövegként, bizonyosság nélkül."""
        output = self.suggest(image)
        return OcrResult(output.text, (), None, self.info(languages), languages, config,
                         output.duration_ms)


def params_json(settings: AiSettings) -> str:
    """A paraméterek kanonikus JSON-ja (rendezett kulcsok)."""
    return json.dumps(settings.params(), sort_keys=True, ensure_ascii=False)
