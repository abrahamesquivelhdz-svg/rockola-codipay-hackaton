import json
import tkinter as tk
from pathlib import Path
from consumidor_eventos import procesar_evento_pendiente, _cargar_saldo
from consumir_credito import descontar_credito
from pey_client import PeyCodiClient

BASE_DIR = Path(__file__).resolve().parent
COBRO_FILE = BASE_DIR / "cobro_actual.json"


class PanelCoDi:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("RockoPay MX - Panel CoDi (API Pey)")
        self.root.geometry("470x700")
        self.root.configure(bg="#12161f")

        self.cliente = PeyCodiClient()
        self._construir_ui()
        self._nuevo_cobro()
        self._refrescar_saldo()

    def _construir_ui(self) -> None:
        tk.Label(
            self.root,
            text="ROCKOPAY MX",
            font=("Segoe UI", 20, "bold"),
            fg="#00e5ff",
            bg="#12161f",
        ).pack(pady=(14, 2))

        self.lbl_creditos = tk.Label(
            self.root,
            text="SALDO DISPONIBLE: 0 CREDITOS",
            font=("Segoe UI", 13, "bold"),
            fg="#22c55e",
            bg="#12161f",
        )
        self.lbl_creditos.pack(pady=4)

        self.canvas_qr = tk.Canvas(
            self.root,
            width=240,
            height=240,
            bg="#ffffff",
            highlightthickness=2,
            highlightbackground="#38bdf8",
        )
        self.canvas_qr.pack(pady=8)

        self.lbl_estado = tk.Label(
            self.root,
            text="Estado: LISTO",
            font=("Segoe UI", 11, "bold"),
            fg="#facc15",
            bg="#12161f",
        )
        self.lbl_estado.pack(pady=3)

        self.lbl_ref = tk.Label(
            self.root,
            text="",
            font=("Consolas", 9),
            fg="#94a3b8",
            bg="#12161f",
        )
        self.lbl_ref.pack(pady=2)

        tk.Button(
            self.root,
            text="PROCESAR WEBHOOK / SUMAR CREDITOS",
            font=("Segoe UI", 10, "bold"),
            bg="#0284c7",
            fg="#ffffff",
            activebackground="#0369a1",
            activeforeground="#ffffff",
            relief="flat",
            padx=12,
            pady=8,
            command=self._procesar_webhook,
        ).pack(pady=(10, 4))

        tk.Button(
            self.root,
            text="SIMULAR PAGO QR (+3 CREDITOS)",
            font=("Segoe UI", 10, "bold"),
            bg="#16a34a",
            fg="#ffffff",
            activebackground="#15803d",
            activeforeground="#ffffff",
            relief="flat",
            padx=12,
            pady=8,
            command=self._simular_pago_qr,
        ).pack(pady=4)

        tk.Button(
            self.root,
            text="USAR 1 CREDITO (-1 CANCION)",
            font=("Segoe UI", 10, "bold"),
            bg="#d97706",
            fg="#ffffff",
            activebackground="#b45309",
            activeforeground="#ffffff",
            relief="flat",
            padx=12,
            pady=8,
            command=self._gastar_credito,
        ).pack(pady=4)

        tk.Button(
            self.root,
            text="GENERAR NUEVO QR ($0.01 MXN)",
            font=("Segoe UI", 10, "bold"),
            bg="#4f46e5",
            fg="#ffffff",
            activebackground="#4338ca",
            activeforeground="#ffffff",
            relief="flat",
            padx=12,
            pady=8,
            command=self._nuevo_cobro,
        ).pack(pady=4)

    def _refrescar_saldo(self) -> None:
        saldo = _cargar_saldo()
        creditos = int(saldo.get("creditos_disponibles", 0) or 0)
        self.lbl_creditos.config(text=f"SALDO DISPONIBLE: {creditos} CREDITOS")

    def _dibujar_qr(self, texto: str) -> None:
        self.canvas_qr.delete("all")
        try:
            import qrcode

            qr = qrcode.QRCode(box_size=6, border=2)
            qr.add_data(texto)
            qr.make(fit=True)
            matriz = qr.get_matrix()
            n = len(matriz)
            margen = 12
            tam_celda = (240 - margen * 2) / max(n, 1)

            for r in range(n):
                for c in range(n):
                    if matriz[r][c]:
                        x0 = margen + c * tam_celda
                        y0 = margen + r * tam_celda
                        x1 = x0 + tam_celda + 0.5
                        y1 = y0 + tam_celda + 0.5
                        self.canvas_qr.create_rectangle(x0, y0, x1, y1, fill="#000000", outline="")
        except Exception:
            self.canvas_qr.create_text(
                120,
                120,
                text=f"QR DE PRUEBA (CODI / PEY)\n\n{texto}",
                fill="#0f172a",
                font=("Consolas", 9, "bold"),
                width=210,
                justify="center",
            )

    def _nuevo_cobro(self) -> None:
        res = self.cliente.crear_qr_codi(
            amount=0.01,
            concept="Rocola 3 creditos",
            creditos=3,
            expiration=360,
        )
        cobro = res.get("cobro", {})
        self._dibujar_qr(cobro.get("qrString", "CODI_SIM"))
        self.lbl_estado.config(text=f"Estado: {cobro.get('status', 'PENDIENTE_PAGO')}", fg="#facc15")
        self.lbl_ref.config(text=f"ID: {cobro.get('id', '')} | Ref: {cobro.get('numRef', '')}")

    def _procesar_webhook(self) -> None:
        res = procesar_evento_pendiente()
        self._refrescar_saldo()
        if res.get("nuevo_evento"):
            sumar = res.get("creditos_acreditados", 0)
            self.lbl_estado.config(text=f"Webhook aplicado: +{sumar} creditos", fg="#22c55e")
        else:
            self.lbl_estado.config(text="Sin webhooks nuevos pendientes", fg="#38bdf8")

    def _simular_pago_qr(self) -> None:
        if not COBRO_FILE.exists():
            return
        actual = json.loads(COBRO_FILE.read_text(encoding="utf-8"))
        if actual.get("status") == "PAGADO":
            self.lbl_estado.config(text="QR ya pagado; genera uno nuevo", fg="#38bdf8")
            return

        res = self.cliente.confirmar_pago_simulado()
        if res.get("ok") and not res.get("ya_pagado"):
            cobro = res.get("cobro", {})
            sumar = int(cobro.get("creditos", 3) or 3)
            saldo = _cargar_saldo()
            saldo["creditos_disponibles"] = int(saldo.get("creditos_disponibles", 0) or 0) + sumar
            from consumidor_eventos import _guardar_saldo
            _guardar_saldo(saldo)
            self._refrescar_saldo()
            self.lbl_estado.config(text=f"Pago QR simulado: +{sumar} creditos", fg="#22c55e")

    def _gastar_credito(self) -> None:
        res = descontar_credito(1)
        self._refrescar_saldo()
        if res.get("ok"):
            self.lbl_estado.config(text="Cancion aceptada: -1 credito", fg="#fbbf24")
        else:
            self.lbl_estado.config(text="Sin creditos disponibles", fg="#f87171")


def main() -> None:
    root = tk.Tk()
    PanelCoDi(root)
    root.mainloop()


if __name__ == "__main__":
    main()


