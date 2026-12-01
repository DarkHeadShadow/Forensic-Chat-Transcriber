"""Csak helyi (loopback) gépen futó modellszerver JSON-hívása (M10).

Cél:
    Az opcionális AI-modell (pl. MiniCPM-OCR Ollamán) a vizsgálói gépen fut;
    az FCT HTTP-n, kizárólag a ``127.0.0.1`` / ``::1`` / ``localhost`` címen
    éri el. A plan.md 13. szakasza szerint futásidőben nincs külső
    adatforgalom; a chat tartalom (a kivágás) így a gépet nem hagyja el.

Biztonsági döntések:
    - **Csak loopback cím.** Más gépnév vagy IP-cím ``ai_endpoint_not_local``
      hibát ad; nevet NEM oldunk fel DNS-sel (a ``localhost`` kivételével,
      amelyet fixen a ``127.0.0.1``-re cserélünk), így névfeloldással sem
      lehet a kérést kifelé terelni.
    - **Proxy tiltva.** Az ``urllib`` alapból követné a ``HTTP(S)_PROXY``
      környezeti változót; üres ``ProxyHandler``-rel ezt kikapcsoljuk, mert a
      proxy kivinné a forgalmat a gépről.
    - **Átirányítás tiltva.** A szerver által kért átirányítást nem követjük
      (egy loopback szolgáltatás sem küldhet tovább másik gépre).
    - **Csak http.** A loopback forgalom titkosítása nem szükséges, a ``https``
      sémát pedig nem támogatjuk (tanúsítvány-kezelés nélkül félrevezető).
    - **Méret- és időkorlát.** A válasz legfeljebb :data:`MAX_RESPONSE_BYTES`
      bájt, a hívás legfeljebb a megadott ideig tart; egy elszabadult modell
      (végtelen ismétlés) sem foglalhatja le a feldolgozást korlátlanul.

Korlátozások:
    - A helyi szerver hitelessége nem ellenőrzött: a loopback porton bármely
      helyi folyamat válaszolhat. A modell azonosítása ezért a szerver által
      közölt lenyomaton (digest) alapul, amelyet minden javaslat rögzít.
"""

from __future__ import annotations

import ipaddress
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import cast

from fct_engine.ai import DEFAULT_ENDPOINT as _DEFAULT_ENDPOINT
from fct_engine.errors import InputError, ProcessingError

#: A válasz legnagyobb elfogadott mérete (bájt). Egy buborék szövege ennek
#: töredéke; a korlát a hibás/elszabadult kimenet ellen véd.
MAX_RESPONSE_BYTES = 4 * 1024 * 1024

#: Az alapértelmezett helyi Ollama-végpont (a csomagszintű állandó).
DEFAULT_ENDPOINT = _DEFAULT_ENDPOINT


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Átirányítás-tiltó kezelő: minden átirányítás hibát ad."""

    def redirect_request(self, req: urllib.request.Request, fp: object, code: int, msg: str,
                         headers: object, newurl: str) -> urllib.request.Request | None:
        """Nem követjük az átirányítást (lásd a modul leírását)."""
        raise urllib.error.URLError(f"redirect refused ({code})")


def normalize_endpoint(url: str) -> str:
    """Ellenőrzi és egységesíti a helyi végpont címét.

    Args:
        url: A végpont (pl. ``http://127.0.0.1:11434``).

    Returns:
        Az egységesített cím (séma + loopback IP + port), záró ``/`` nélkül.

    Raises:
        InputError: Nem ``http`` séma, hiányzó port, útvonal/lekérdezés/hitelesítő
            adat a címben, vagy nem loopback cím.
    """
    parsed = urllib.parse.urlsplit(url.strip())
    if parsed.scheme != "http":
        raise InputError("ai_endpoint_invalid", "Az AI-végpont csak http:// lehet (helyi gép).",
                         {"endpoint": url})
    if parsed.username or parsed.password or parsed.query or parsed.fragment \
            or parsed.path not in ("", "/"):
        raise InputError("ai_endpoint_invalid",
                         "Az AI-végpont csak séma, cím és port lehet.", {"endpoint": url})
    host = (parsed.hostname or "").lower()
    try:
        port = parsed.port
    except ValueError as exc:
        raise InputError("ai_endpoint_invalid", "Érvénytelen port.", {"endpoint": url}) from exc
    if port is None:
        raise InputError("ai_endpoint_invalid", "Az AI-végpont portja kötelező.",
                         {"endpoint": url})
    # A „localhost” nevet nem oldjuk fel (a hosts fájl átirányíthatná), hanem
    # a szabványos loopback címre cseréljük.
    if host == "localhost":
        host = "127.0.0.1"
    try:
        address = ipaddress.ip_address(host)
    except ValueError as exc:
        raise InputError("ai_endpoint_not_local",
                         "Az AI-végpont csak a helyi gép (loopback) lehet.",
                         {"endpoint": url}) from exc
    if not address.is_loopback:
        raise InputError("ai_endpoint_not_local",
                         "Az AI-végpont csak a helyi gép (loopback) lehet.", {"endpoint": url})
    netloc = f"[{address}]:{port}" if address.version == 6 else f"{address}:{port}"
    return f"http://{netloc}"


@dataclass(frozen=True)
class LocalJsonClient:
    """JSON-kérések egy ellenőrzött, helyi végpontra.

    Attributes:
        endpoint: A :func:`normalize_endpoint`-tal egységesített cím.
        timeout_s: Egy kérés időkorlátja másodpercben.
    """

    endpoint: str
    timeout_s: float

    @classmethod
    def create(cls, endpoint: str, timeout_s: float) -> LocalJsonClient:
        """Ellenőrzött kliens létrehozása (a cím loopback-ellenőrzésével)."""
        if not 0 < timeout_s <= 3600:
            raise InputError("ai_timeout_invalid", "Az időkorlát 0 és 3600 s közötti lehet.",
                             {"timeout_s": timeout_s})
        return cls(normalize_endpoint(endpoint), timeout_s)

    def request(self, method: str, path: str,
                payload: dict[str, object] | None = None) -> dict[str, object]:
        """Egy JSON-kérés végrehajtása.

        Args:
            method: ``GET`` vagy ``POST``.
            path: Az útvonal (``/`` kezdetű, pl. ``/api/chat``).
            payload: A POST törzse (JSON-ná alakítva).

        Returns:
            A válasz JSON-objektuma.

        Raises:
            ProcessingError: ``ai_unavailable`` (a szerver nem érhető el),
                ``ai_timeout``, ``ai_http_error``, ``ai_response_too_large``,
                ``ai_bad_response``.
        """
        if not path.startswith("/"):
            raise InputError("ai_path_invalid", "Az útvonal / jellel kezdődik.", {"path": path})
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") \
            if payload is not None else None
        # A cím a normalize_endpoint szerint csak http://<loopback>:<port>
        # lehet, így a file: és egyéb sémák kizártak (S310).
        req = urllib.request.Request(self.endpoint + path, data=data, method=method,  # noqa: S310
                                     headers={"Content-Type": "application/json"})
        # Üres ProxyHandler: a környezeti proxybeállítás nem érvényesül.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        try:
            with opener.open(req, timeout=self.timeout_s) as response:  # noqa: S310
                body = response.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            raise ProcessingError("ai_http_error", "Az AI-szerver hibát adott.",
                                  {"status": exc.code, "path": path}) from exc
        except TimeoutError as exc:
            raise ProcessingError("ai_timeout", "Az AI-szerver nem válaszolt időben.",
                                  {"timeout_s": self.timeout_s, "path": path}) from exc
        except urllib.error.URLError as exc:
            # Az időtúllépés egyes Python-verziókban URLError-ba csomagolva jön.
            if isinstance(exc.reason, TimeoutError):
                raise ProcessingError("ai_timeout", "Az AI-szerver nem válaszolt időben.",
                                      {"timeout_s": self.timeout_s, "path": path}) from exc
            raise ProcessingError("ai_unavailable", "A helyi AI-szerver nem érhető el.",
                                  {"endpoint": self.endpoint}) from exc
        if len(body) > MAX_RESPONSE_BYTES:
            raise ProcessingError("ai_response_too_large", "Az AI-szerver válasza túl nagy.",
                                  {"limit": MAX_RESPONSE_BYTES})
        try:
            parsed = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProcessingError("ai_bad_response", "Az AI-szerver válasza nem JSON.",
                                  {"path": path}) from exc
        if not isinstance(parsed, dict):
            raise ProcessingError("ai_bad_response", "Az AI-szerver válasza nem JSON-objektum.",
                                  {"path": path})
        return cast(dict[str, object], parsed)
