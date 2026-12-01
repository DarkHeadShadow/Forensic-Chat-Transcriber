"""Opcionális AI modulok (M10, plan.md 14. szakasz – AI kapu után).

A csomag használata nélkül a hagyományos pipeline teljes funkcionalitású. Az
AI kimenete csak elkülönített, vizsgálói döntésre váró javaslat lehet
(``ai_suggestions`` tábla); a nyers OCR-t és a javított szöveget nem írja felül.

Betöltés:
    Ez a csomagszintű modul csak állandókat tartalmaz, hálózati modult nem
    importál. A helyi futtatóhoz csatlakozó ``local_endpoint`` (urllib) csak
    AI-parancsnál töltődik be (lusta import a CLI-ben és az IPC workerben), így
    a hagyományos lánc folyamatában hálózati modul sincs (ADR 0004).
"""

#: Az alapértelmezett helyi Ollama-végpont (csak loopback cím fogadható el).
DEFAULT_ENDPOINT = "http://127.0.0.1:11434"

#: Az alapértelmezett modell: a helyi Ollamán elérhető MiniCPM-OCR GGUF.
DEFAULT_MODEL = "hf.co/openbmb/MiniCPM-OCR-1.0-gguf:latest"
