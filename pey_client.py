import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

import requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

COBRO_FILE = BASE_DIR / "cobro_actual.json"
QR_IMG_FILE = BASE_DIR / "qr_prueba.png"


class PeyCodiClient:
    def __init__(self) -> None:
        self.api_key = os.getenv("PEY_API_KEY", "").strip()
        self.qr_url = os.getenv("PEY_QR_URL", "https://api.pey.mx/codi/qr").strip()
        self.bank_account_id = os.getenv("PEY_BANK_ACCOUNT_ID", "").strip()
        self.simular = os.getenv("SIMULAR_PAGO", "1").strip() in ("1", "true", "True", "si", "SI")

    def _guardar_estado(self, data: Dict[str, Any]) -> None:
        COBRO_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def _generar_imagen_qr(self, texto_qr: str) -> Optional[str]:
        try:
            import qrcode

            img = qrcode.make(texto_qr)
            img.save(QR_IMG_FILE)
            return str(QR_IMG_FILE)
        except Exception:
            return None

    def crear_qr_codi(
        self,
        amount: float,
        concept: str,
        creditos: int = 3,
        expiration: int = 360,
        num_ref: Optional[str] = None,
        bank_account_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        ref = (num_ref or str(int(time.time()))[-6:])[:7]
        concepto_limpio = str(concept)[:40]
        cuenta_id = (bank_account_id or self.bank_account_id or "").strip()

        if self.simular:
            cobro_id = f"SIM-{uuid.uuid4().hex[:10].upper()}"
            qr_texto = f"CODI_SIM|REF:{ref}|MONTO:{amount}|CREDITOS:{creditos}|ID:{cobro_id}"
            ruta_qr = self._generar_imagen_qr(qr_texto)

            estado = {
                "modo": "simulado",
                "id": cobro_id,
                "numRef": ref,
                "amount": amount,
                "concept": concepto_limpio,
                "creditos": int(creditos),
                "expiration": int(expiration),
                "bankAccountId": cuenta_id or None,
                "status": "PENDIENTE_PAGO",
                "qrString": qr_texto,
                "qrImagePath": ruta_qr,
                "creado_en": int(time.time()),
                "pagado_en": None,
            }
            self._guardar_estado(estado)
            return {"ok": True, "simulado": True, "cobro": estado}

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload: Dict[str, Any] = {
            "amount": amount,
            "concept": concepto_limpio,
            "expiration": int(expiration),
            "numRef": ref,
            "generateImage": True,
        }
        if cuenta_id:
            payload["bankAccountId"] = cuenta_id

        resp = requests.post(self.qr_url, headers=headers, json=payload, timeout=20)
        try:
            body: Any = resp.json()
        except ValueError:
            body = resp.text

        return {
            "ok": 200 <= resp.status_code < 300,
            "simulado": False,
            "status_code": resp.status_code,
            "response": body,
        }

    def confirmar_pago_simulado(self) -> Dict[str, Any]:
        if not COBRO_FILE.exists():
            return {"ok": False, "error": "No hay cobro creado en cobro_actual.json"}

        estado = json.loads(COBRO_FILE.read_text(encoding="utf-8"))
        if estado.get("status") == "PAGADO":
            return {"ok": True, "ya_pagado": True, "cobro": estado}

        estado["status"] = "PAGADO"
        estado["pagado_en"] = int(time.time())
        self._guardar_estado(estado)
        return {"ok": True, "ya_pagado": False, "cobro": estado}


def main() -> None:
    cliente = PeyCodiClient()
    print("=== PRUEBA PEY CODI CLIENT (SIMULADOR / LIVE) ===")
    res = cliente.crear_qr_codi(
        amount=0.01,
        concept="Rocola 3 creditos",
        creditos=3,
        expiration=360,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))

    if res.get("ok") and res.get("simulado"):
        confirmar = input("\n¿Simular que el cliente ya pago este QR? (s/n): ").strip().lower()
        if confirmar == "s":
            pago = cliente.confirmar_pago_simulado()
            print("\nEstado actualizado:")
            print(json.dumps(pago, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()