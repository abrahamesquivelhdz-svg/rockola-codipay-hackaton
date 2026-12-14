import json
import time
from pathlib import Path
from typing import Any, Dict

BASE_DIR = Path(__file__).resolve().parent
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


def descontar_credito(cantidad: int = 1) -> Dict[str, Any]:
    saldo = _cargar_saldo()
    disponibles = int(saldo.get("creditos_disponibles", 0) or 0)
    gastar = max(1, int(cantidad))

    if disponibles < gastar:
        return {
            "ok": False,
            "motivo": "SIN_CREDITOS",
            "creditos_disponibles": disponibles,
            "saldo": saldo,
        }

    saldo["creditos_disponibles"] = disponibles - gastar
    saldo["actualizado_en"] = int(time.time())
    _guardar_saldo(saldo)

    return {
        "ok": True,
        "creditos_descontados": gastar,
        "creditos_disponibles": saldo["creditos_disponibles"],
        "saldo": saldo,
    }


def main() -> None:
    res = descontar_credito(1)
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()