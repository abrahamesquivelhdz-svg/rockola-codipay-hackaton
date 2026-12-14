import json
import os
import time
from pathlib import Path
from typing import Any, Dict

from dotenv import load_dotenv
from fastapi import FastAPI, Request
import uvicorn

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

PAGOS_FILE = BASE_DIR / "pagos_recibidos.json"
EVENTO_CREDITO_FILE = BASE_DIR / "credito_evento.json"

MONTO_PAQUETE_PRUEBA = 0.01
CREDITOS_POR_PAQUETE = 3

app = FastAPI(title="Rockola CoDiPay Webhook Server")


def _cargar_pagos() -> list:
    if not PAGOS_FILE.exists():
        return []
    try:
        data = json.loads(PAGOS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _guardar_pagos(items: list) -> None:
    PAGOS_FILE.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")


@app.get("/")
async def estado() -> Dict[str, Any]:
    pagos = _cargar_pagos()
    return {
        "servicio": "Rockola CoDiPay Webhook",
        "estado": "activo",
        "pagos_registrados": len(pagos),
    }


@app.post("/webhooks")
async def recibir_webhook(request: Request) -> Dict[str, Any]:
    firma = request.headers.get("webhook-signature", "")
    raw_body = await request.body()

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        payload = {"raw": raw_body.decode("utf-8", errors="replace")}

    evento_tipo = payload.get("type", "") if isinstance(payload, dict) else ""
    ahora = int(time.time())

    registro = {
        "recibido_en": ahora,
        "webhook_signature": firma,
        "type": evento_tipo,
        "payload": payload,
    }

    pagos = _cargar_pagos()
    pagos.append(registro)
    _guardar_pagos(pagos)

    if evento_tipo == "codi.qr.payment_received" and isinstance(payload, dict):
        monto = payload.get("amount", 0)
        try:
            monto_num = float(monto or 0)
        except Exception:
            monto_num = 0.0

        if monto_num > 0:
            paquetes = max(1, int(round(monto_num / MONTO_PAQUETE_PRUEBA)))
            creditos_a_sumar = paquetes * CREDITOS_POR_PAQUETE
        else:
            try:
                creditos_a_sumar = max(1, int(payload.get("creditos", CREDITOS_POR_PAQUETE)))
            except Exception:
                creditos_a_sumar = CREDITOS_POR_PAQUETE

        evento_credito = {
            "id_evento": f"WH-{ahora}-{len(pagos)}",
            "recibido_en": ahora,
            "type": evento_tipo,
            "amount": monto,
            "creditos": creditos_a_sumar,
            "numRef": payload.get("numRef", ""),
            "codiQrId": payload.get("codiQrId", ""),
            "transactionId": payload.get("transactionId", ""),
        }
        EVENTO_CREDITO_FILE.write_text(
            json.dumps(evento_credito, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    print("\n==========================================")
    print(f"WEBHOOK RECIBIDO | Tipo: {evento_tipo}")
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    print("==========================================\n")

    return {"recibido": True, "type": evento_tipo}


if __name__ == "__main__":
    host = os.getenv("LOCAL_HOST", "0.0.0.0").strip() or "0.0.0.0"
    port = int(os.getenv("LOCAL_PORT", "8000").strip() or "8000")
    print(f"Servidor CoDiPay escuchando en http://{host}:{port}/webhooks ...")
    uvicorn.run(app, host=host, port=port, log_level="info")