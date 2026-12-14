import json
import time
from pathlib import Path
from typing import Any, Dict

BASE_DIR = Path(__file__).resolve().parent
EVENTO_FILE = BASE_DIR / "credito_evento.json"
SALDO_FILE = BASE_DIR / "saldo_codi.json"


def _cargar_saldo() -> Dict[str, Any]:
    if not SALDO_FILE.exists():
        return {
            "creditos_disponibles": 0,
            "ultimo_id_evento": "",
            "actualizado_en": int(time.time()),
        }
    try:
        data = json.loads(SALDO_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("creditos_disponibles", 0)
            data.setdefault("ultimo_id_evento", "")
            data.setdefault("actualizado_en", int(time.time()))
            return data
    except Exception:
        pass
    return {
        "creditos_disponibles": 0,
        "ultimo_id_evento": "",
        "actualizado_en": int(time.time()),
    }


def _guardar_saldo(data: Dict[str, Any]) -> None:
    SALDO_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def procesar_evento_pendiente() -> Dict[str, Any]:
    saldo = _cargar_saldo()

    if not EVENTO_FILE.exists():
        return {"ok": True, "nuevo_evento": False, "saldo": saldo}

    try:
        evento = json.loads(EVENTO_FILE.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "error": f"Error leyendo credito_evento.json: {exc}", "saldo": saldo}

    id_evento = str(evento.get("id_evento", "")).strip()
    if not id_evento or id_evento == saldo.get("ultimo_id_evento", ""):
        return {"ok": True, "nuevo_evento": False, "saldo": saldo}

    creditos_sumar = int(evento.get("creditos", 0) or 0)
    saldo["creditos_disponibles"] = int(saldo.get("creditos_disponibles", 0)) + creditos_sumar
    saldo["ultimo_id_evento"] = id_evento
    saldo["ultimo_monto"] = evento.get("amount", 0)
    saldo["ultimo_numRef"] = evento.get("numRef", "")
    saldo["actualizado_en"] = int(time.time())
    _guardar_saldo(saldo)

    return {
        "ok": True,
        "nuevo_evento": True,
        "creditos_acreditados": creditos_sumar,
        "saldo": saldo,
    }


def main() -> None:
    resultado = procesar_evento_pendiente()
    print(json.dumps(resultado, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()