import json
import tkinter as tk
from pathlib import Path
from pey_client import PeyCodiClient

BASE_DIR = Path(__file__).resolve().parent
COBRO_FILE = BASE_DIR / "cobro_actual.json"


class RockoPayKioscoDemo:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("RockoPay MX - Kiosco CoDi con API Pey")
        self.root.geometry("460x680")
        self.root.configure(bg="#12161f")

        self.cliente = PeyCodiClient()
        self.creditos = 0
        self.cobro_actual = None

        self._construir_ui()
        self._nuevo_cobro()

    def _construir_ui(self) -> None:
        tk.Label(
            self.root,
            text="ROCKOPAY MX",
            font=("Segoe UI", 20, "bold"),
            fg="#00e5ff",
            bg="#12161f",
        ).pack(pady=(16, 4))

        self.lbl_creditos = tk.Label(
            self.root,
            text="CREDITOS DISPONIBLES: 0",
            font=("Segoe UI", 13, "bold"),
            fg="#22c55e",
            bg="#12161f",
        )
        self.lbl_creditos.pack(pady=4)

        self.lbl_info = tk.Label(
            self.root,
            text="Cobro via API Pey usando CoDi ($0.01 MXN = 3 creditos)",
            font=("Segoe UI", 10),
            fg="#e2e8f0",
            bg="#12161f",
        )
        self.lbl_info.pack(pady=2)

        self.canvas_qr = tk.Canvas(
            self.root,
            width=260,
            height=260,
            bg="#ffffff",
            highlightthickness=2,
            highlightbackground="#38bdf8",
        )
        self.canvas_qr.pack(pady=12)

        self.lbl_estado = tk.Label(
            self.root,
            text="Estado: PENDIENTE_PAGO",
            font=("Segoe UI", 12, "bold"),
            fg="#facc15",
            bg="#12161f",
        )
        self.lbl_estado.pack(pady=4)

        self.lbl_ref = tk.Label(
            self.root,
            text="",
            font=("Consolas", 9),
            fg="#94a3b8",
            bg="#12161f",
        )
        self.lbl_ref.pack(pady=2)

        btn_pagar = tk.Button(
            self.root,
            text="SIMULAR PAGO VIA API PEY (+3 CREDITOS)",
            font=("Segoe UI", 11, "bold"),
            bg="#16a34a",
            fg="#ffffff",
            activebackground="#15803d",
            activeforeground="#ffffff",
            relief="flat",
            padx=14,
            pady=10,
            command=self._simular_pago,
        )
        btn_pagar.pack(pady=(12, 6))

        btn_usar = tk.Button(
            self.root,
            text="USAR 1 CREDITO (-1 CANCION)",
            font=("Segoe UI", 10, "bold"),
            bg="#d97706",
            fg="#ffffff",
            activebackground="#b45309",
            activeforeground="#ffffff",
            relief="flat",
            padx=14,
            pady=8,
            command=self._usar_credito,
        )
        btn_usar.pack(pady=4)

        btn_nuevo = tk.Button(
            self.root,
            text="GENERAR NUEVO QR ($0.01 MXN)",
            font=("Segoe UI", 10, "bold"),
            bg="#2563eb",
            fg="#ffffff",
            activebackground="#1d4ed8",
            activeforeground="#ffffff",
            relief="flat",
            padx=14,
            pady=8,
            command=self._nuevo_cobro,
        )
        btn_nuevo.pack(pady=4)

    def _dibujar_qr(self, texto: str) -> None:
        self.canvas_qr.delete("all")
        try:
            import qrcode

            qr = qrcode.QRCode(box_size=7, border=2)
            qr.add_data(texto)
            qr.make(fit=True)
            matriz = qr.get_matrix()
            n = len(matriz)
            margen = 14
            tam_celda = (260 - margen * 2) / max(n, 1)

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
                130,
                130,
                text=f"QR DE PRUEBA (CODI / PEY)\n\n{texto}",
                fill="#0f172a",
                font=("Consolas", 9, "bold"),
                width=230,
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
        self.cobro_actual = cobro

        qr_str = cobro.get("qrString", "CODI_SIM")
        self._dibujar_qr(qr_str)

        self.lbl_estado.config(text=f"Estado: {cobro.get('status', 'PENDIENTE_PAGO')}", fg="#facc15")
        self.lbl_ref.config(text=f"ID: {cobro.get('id', '')} | Ref: {cobro.get('numRef', '')}")

    def _simular_pago(self) -> None:
        if not COBRO_FILE.exists():
            return
        actual = json.loads(COBRO_FILE.read_text(encoding="utf-8"))
        if actual.get("status") == "PAGADO":
            self.lbl_estado.config(text="Estado: YA ACREDITADO (genera nuevo QR)", fg="#38bdf8")
            return

        res = self.cliente.confirmar_pago_simulado()
        if res.get("ok") and not res.get("ya_pagado"):
            cobro = res.get("cobro", {})
            sumar = int(cobro.get("creditos", 3))
            self.creditos += sumar
            self.lbl_creditos.config(text=f"CREDITOS DISPONIBLES: {self.creditos}")
            self.lbl_estado.config(text="Estado: PAGADO (+3 CREDITOS)", fg="#22c55e")

    def _usar_credito(self) -> None:
        if self.creditos <= 0:
            self.lbl_estado.config(text="Estado: SIN CREDITOS (paga QR)", fg="#f87171")
            return
        self.creditos -= 1
        self.lbl_creditos.config(text=f"CREDITOS DISPONIBLES: {self.creditos}")
        self.lbl_estado.config(text="Estado: CANCION ACEPTADA (-1 CREDITO)", fg="#fbbf24")


def main() -> None:
    root = tk.Tk()
    RockoPayKioscoDemo(root)
    root.mainloop()


if __name__ == "__main__":
    main()




