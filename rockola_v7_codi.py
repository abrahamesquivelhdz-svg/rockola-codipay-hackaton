# -*- coding: utf-8 -*-
"""
rockola_v7_codi.py
SOFTWARE OFICIAL - ROCKOLAS TECNOPLAY (v7 Final + Integracion RockoPay MX)
Incluye:
1. Indice persistente de biblioteca en disco (SQLite) + escaneo en segundo plano para arranque rapido.
2. Guardado atomico con respaldo .bak para config_rokola.json y estado_rokola.json (incluye cola y rola activa).
3. Control de volumen de 1% en 1% con limite maximo configurable para proteccion de bocinas.
4. Carrusel de Abecedario (A-Z, #) con boton BUSCAR (pin 9) y confirmacion con BOTON VERDE.
5. Auto-repeticion continua al mantener pulsados botones direccionales o de volumen.
6. Diagnostico en vivo del Arduino Uno, ultimo comando serial y reescaneo de puertos COM.
7. Configuracion de creditos por moneda/cancion, PIN opcional e historial de cortes de caja.
8. Sincronizacion automatica de creditos RockoPay MX + recuadro QR con ajuste por VOL+ / VOL-.
"""

import array
import json
import math
import os
import random
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
from datetime import datetime

import pygame
from PIL import Image

try:
    import qrcode
    QRCODE_DISPONIBLE = True
except ImportError:
    QRCODE_DISPONIBLE = False

try:
    import tkinter as tk
    from tkinter import filedialog
    TK_DISPONIBLE = True
except Exception:
    TK_DISPONIBLE = False

try:
    import serial
    import serial.tools.list_ports
    SERIAL_DISPONIBLE = True
except ImportError:
    SERIAL_DISPONIBLE = False

try:
    from pey_client import PeyCodiClient
    PEY_CLIENTE_DISPONIBLE = True
except Exception:
    PEY_CLIENTE_DISPONIBLE = False

# ---------------------------------------------------------------------------
# Rutas y constantes (compatible .py y .exe)
# ---------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

RUTA_MUSICA_DEFAULT = r"C:\musica"
ARCHIVO_CONFIG = os.path.join(BASE_DIR, "config_rokola.json")
ARCHIVO_ESTADO = os.path.join(BASE_DIR, "estado_rokola.json")
ARCHIVO_CACHE_DUR = os.path.join(BASE_DIR, "cache_duraciones.json")
ARCHIVO_HISTORIAL_CORTES = os.path.join(BASE_DIR, "historial_cortes.json")
ARCHIVO_INDICE_DB = os.path.join(BASE_DIR, "indice_biblioteca_v7.db")
ARCHIVO_LOG = os.path.join(BASE_DIR, "error.log")

ARCHIVO_COBRO_ACTUAL = os.path.join(BASE_DIR, "cobro_actual.json")
ARCHIVO_SALDO_CODI = os.path.join(BASE_DIR, "saldo_codi.json")
ARCHIVO_EVENTO_CREDITO = os.path.join(BASE_DIR, "credito_evento.json")

MONTO_PAQUETE_CODI = 0.01
CREDITOS_PAQUETE_CODI = 3
MAX_PAQUETES_CODI = 20

FPS = 30
BAUDIOS = 115200
VERSION_APP = "v7.2 RockoPay MX"

LETRAS_ABC = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ") + ["#"]
EXTENSIONES_AUDIO = (".mp3", ".wav", ".ogg")

CONFIG_DEFAULT = {
    "nombre_rockola": "TECNOPLAY ROKOLA",
    "ruta_musica": RUTA_MUSICA_DEFAULT,
    "rclone_remoto": "gdrive",
    "carpeta_montaje_drive": os.path.join(BASE_DIR, "Drive_Musica"),
    "puerto_com": "COM17",
    "pulsos_monedero_por_credito": 1,
    "creditos_por_moneda": 1,
    "creditos_por_cancion": 1,
    "costo_adelantar": 2,
    "random_gratis_activo": True,
    "random_gratis_minutos": 15,
    "solo_random_si_esta_libre": True,
    "escala_letrero_sup": 1.0,
    "velocidad_letrero_sup": 95.0,
    "escala_firma_inf": 1.0,
    "margen_firma_x": 28,
    "margen_firma_y": 16,
    "volumen_porcentaje": 85,
    "volumen_maximo": 100,
    "pin_activo": False,
    "pin_codigo": "1234",
}

ESTADO_DEFAULT = {
    "creditos_disponibles": 0,
    "pulsos_monedero_pendientes": 0,
    "creditos_corte_actual": 0,
    "creditos_desde_monedero_corte": 0,
    "creditos_desde_codi_corte": 0,
    "ultimo_evento_codi_aplicado": "",
    "ultimo_corte_timestamp": None,
    "cola_pendiente": [],
    "cancion_activa": None,
}

FONDO = (10, 12, 20)
PANEL = (22, 26, 40)
PANEL_ALT = (34, 42, 66)
PANEL_HL = (48, 60, 92)
ACENTO = (0, 229, 255)
ACENTO_SUAVE = (0, 160, 190)
AZUL_CELESTE = (56, 168, 248)
DORADO = (255, 200, 40)
DORADO_OSCURO = (180, 130, 20)
VERDE = (46, 213, 115)
ROJO = (255, 80, 96)
TEXTO = (240, 244, 252)
TEXTO_SEC = (150, 162, 188)
TEXTO_TENUE = (95, 105, 130)

PALETA_LETRERO = [
    (0, 229, 255),
    (255, 200, 40),
    (46, 213, 115),
    (255, 120, 160),
    (170, 160, 255),
]

def formatear_monto_mxn(valor):
    try:
        num = float(valor)
    except Exception:
        return str(valor)
    if abs(num - round(num)) < 1e-6:
        return f"{int(round(num))}"
    return f"{num:.2f}"

# ---------------------------------------------------------------------------
# Log y texto
# ---------------------------------------------------------------------------
def log_error(msg):
    try:
        if os.path.exists(ARCHIVO_LOG) and os.path.getsize(ARCHIVO_LOG) > 1024 * 1024:
            with open(ARCHIVO_LOG, "w", encoding="utf-8") as f:
                f.write("")
        with open(ARCHIVO_LOG, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass

def letra_inicial_album(nombre):
    if not nombre:
        return "#"
    limpio = unicodedata.normalize("NFD", str(nombre).strip())
    limpio = "".join(ch for ch in limpio if unicodedata.category(ch) != "Mn")
    for ch in limpio:
        if ch.isalpha():
            up = ch.upper()
            return up if "A" <= up <= "Z" else "#"
        if ch.isdigit():
            return "#"
    return "#"

# ---------------------------------------------------------------------------
# JSON atomico con respaldo .bak (proteccion contra apagones)
# ---------------------------------------------------------------------------
def cargar_json_seguro(ruta, default):
    for candidato in (ruta, ruta + ".bak"):
        if os.path.exists(candidato):
            try:
                with open(candidato, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    merged = default.copy()
                    merged.update(data)
                    return merged
                return data
            except Exception as e:
                log_error(f"leyendo {candidato}: {e}")
    return default.copy() if isinstance(default, dict) else list(default)

def guardar_json_seguro(ruta, data):
    tmp = ruta + ".tmp"
    bak = ruta + ".bak"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            try:
                os.fsync(f.fileno())
            except Exception:
                pass
        if os.path.exists(ruta):
            try:
                shutil.copy2(ruta, bak)
            except Exception:
                pass
        os.replace(tmp, ruta)
    except Exception as e:
        log_error(f"guardando {ruta}: {e}")
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass

# ---------------------------------------------------------------------------
# Superficie QR RockoPay MX en Pygame (sin ventanas externas)
# ---------------------------------------------------------------------------
def crear_superficie_qr(texto_qr, tamano=210):
    sup = pygame.Surface((tamano, tamano), pygame.SRCALPHA)
    sup.fill((255, 255, 255, 255))
    if QRCODE_DISPONIBLE:
        try:
            qr = qrcode.QRCode(
                version=None,
                error_correction=qrcode.constants.ERROR_CORRECT_M,
                box_size=6,
                border=2,
            )
            qr.add_data(str(texto_qr))
            qr.make(fit=True)
            matriz = qr.get_matrix()
            n = len(matriz)
            margen = 10
            tam_celda = (tamano - margen * 2) / max(n, 1)
            for r in range(n):
                for c in range(n):
                    if matriz[r][c]:
                        x0 = int(round(margen + c * tam_celda))
                        y0 = int(round(margen + r * tam_celda))
                        x1 = int(round(margen + (c + 1) * tam_celda))
                        y1 = int(round(margen + (r + 1) * tam_celda))
                        pygame.draw.rect(sup, (0, 0, 0, 255), (x0, y0, max(1, x1 - x0), max(1, y1 - y0)))
            return sup
        except Exception as e:
            log_error(f"crear_superficie_qr: {e}")

    fuente_f = pygame.font.SysFont("Consolas", 13, bold=True)
    pygame.draw.rect(sup, (0, 0, 0, 255), (14, 14, 42, 42), 5)
    pygame.draw.rect(sup, (0, 0, 0, 255), (24, 24, 22, 22))
    pygame.draw.rect(sup, (0, 0, 0, 255), (tamano - 56, 14, 42, 42), 5)
    pygame.draw.rect(sup, (0, 0, 0, 255), (tamano - 46, 24, 22, 22))
    pygame.draw.rect(sup, (0, 0, 0, 255), (14, tamano - 56, 42, 42), 5)
    pygame.draw.rect(sup, (0, 0, 0, 255), (24, tamano - 46, 22, 22))

    rt1 = fuente_f.render("QR CODI (API PEY)", True, (15, 23, 42))
    sup.blit(rt1, (tamano // 2 - rt1.get_width() // 2, tamano // 2 - 22))
    rt2 = fuente_f.render("instala: pip install qrcode", True, (71, 85, 105))
    sup.blit(rt2, (tamano // 2 - rt2.get_width() // 2, tamano // 2 + 4))
    return sup

# ---------------------------------------------------------------------------
# Selector de carpeta y resolucion de ruta (local, disco externo o Drive)
# ---------------------------------------------------------------------------
def seleccionar_carpeta_dialogo(ruta_inicial):
    if not TK_DISPONIBLE:
        return None
    root = None
    try:
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        inicial = ruta_inicial if (ruta_inicial and os.path.isdir(ruta_inicial)) else RUTA_MUSICA_DEFAULT
        elegida = filedialog.askdirectory(
            title="Selecciona la carpeta de musica (Disco externo, USB o Drive)",
            initialdir=inicial,
        )
        return elegida if elegida else None
    except Exception as e:
        log_error(f"dialogo carpeta: {e}")
        return None
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass

def resolver_ruta_musica(config, crear_si_falta=False):
    raw = str(config.get("ruta_musica") or "").strip().strip('"')
    if not raw:
        raw = RUTA_MUSICA_DEFAULT

    remoto = str(config.get("rclone_remoto") or "gdrive").strip()
    punto_montaje = str(
        config.get("carpeta_montaje_drive") or os.path.join(BASE_DIR, "Drive_Musica")
    ).strip()

    subcarpeta_drive = None
    if raw.lower().startswith(f"{remoto.lower()}:"):
        subcarpeta_drive = raw.split(":", 1)[1].strip().lstrip("/\\")
    elif raw.lower().startswith("gdrive:"):
        subcarpeta_drive = raw.split(":", 1)[1].strip().lstrip("/\\")
    elif "drive.google.com" in raw:
        m = re.search(r"/folders/([a-zA-Z0-9_-]+)", raw)
        if m:
            subcarpeta_drive = m.group(1)

    if subcarpeta_drive is not None:
        destino = os.path.join(punto_montaje, subcarpeta_drive) if subcarpeta_drive else punto_montaje
        os.makedirs(destino, exist_ok=True)
        if not os.listdir(destino):
            try:
                origen = f"{remoto}:{subcarpeta_drive}" if subcarpeta_drive else f"{remoto}:"
                subprocess.Popen(
                    ["rclone", "mount", origen, destino, "--vfs-cache-mode", "writes"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except Exception as e:
                log_error(f"rclone mount ({origen}): {e}")
        return destino

    if crear_si_falta and not os.path.exists(raw):
        try:
            os.makedirs(raw, exist_ok=True)
        except Exception as e:
            log_error(f"creando carpeta {raw}: {e}")
    return raw

# ---------------------------------------------------------------------------
# Utilidades de color y easing
# ---------------------------------------------------------------------------
def color_marquesina(t):
    vel = 0.45
    pos = (t * vel) % len(PALETA_LETRERO)
    ia = int(pos) % len(PALETA_LETRERO)
    ib = (ia + 1) % len(PALETA_LETRERO)
    f = pos - int(pos)
    c1, c2 = PALETA_LETRERO[ia], PALETA_LETRERO[ib]
    return (
        int(c1[0] + (c2[0] - c1[0]) * f),
        int(c1[1] + (c2[1] - c1[1]) * f),
        int(c1[2] + (c2[2] - c1[2]) * f),
    )

def ease_out_cubic(t):
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3

def ease_out_back(t):
    t = max(0.0, min(1.0, t))
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2

def mezclar(c1, c2, f):
    return (
        int(c1[0] + (c2[0] - c1[0]) * f),
        int(c1[1] + (c2[1] - c1[1]) * f),
        int(c1[2] + (c2[2] - c1[2]) * f),
    )

def aclarar(c, f):
    return (
        min(255, int(c[0] + (255 - c[0]) * f)),
        min(255, int(c[1] + (255 - c[1]) * f)),
        min(255, int(c[2] + (255 - c[2]) * f)),
    )

def oscurecer(c, f):
    return (
        max(0, int(c[0] * (1.0 - f))),
        max(0, int(c[1] * (1.0 - f))),
        max(0, int(c[2] * (1.0 - f))),
    )

# ---------------------------------------------------------------------------
# Paneles con sombra
# ---------------------------------------------------------------------------
def crear_panel_sombra(ancho, alto, radio=14, color_panel=PANEL,
                       color_sombra=(0, 0, 0, 90), desplazamiento=6):
    sup = pygame.Surface((ancho, alto + desplazamiento), pygame.SRCALPHA)
    for i in range(desplazamiento, 0, -1):
        alpha = int(color_sombra[3] * (i / desplazamiento) * 0.6)
        rect = pygame.Rect(i, i + desplazamiento // 2, ancho - i * 2, alto - i * 2 + desplazamiento // 2)
        try:
            pygame.draw.rect(sup, (0, 0, 0, alpha), rect, border_radius=max(4, radio - i // 2))
        except Exception:
            pass
    panel = pygame.Surface((ancho, alto), pygame.SRCALPHA)
    for y in range(alto):
        f = y / max(1, alto - 1)
        c = mezclar(aclarar(color_panel, 0.05), oscurecer(color_panel, 0.10), f)
        pygame.draw.line(panel, (*c, 255), (0, y), (ancho, y))
    mascara = pygame.Surface((ancho, alto), pygame.SRCALPHA)
    pygame.draw.rect(mascara, (255, 255, 255, 255), (0, 0, ancho, alto), border_radius=radio)
    panel.blit(mascara, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    sup.blit(panel, (0, 0))
    return sup

# ---------------------------------------------------------------------------
# Beep por codigo
# ---------------------------------------------------------------------------
def generar_beep(freq=880, dur_ms=90, vol=0.35, sample_rate=44100):
    try:
        if not pygame.mixer.get_init():
            return None
        n = int(sample_rate * dur_ms / 1000)
        buf = array.array("h")
        for i in range(n):
            t = i / sample_rate
            envolvente = min(1.0, i / (sample_rate * 0.005)) * min(1.0, (n - i) / (sample_rate * 0.02))
            v = int(math.sin(2 * math.pi * freq * t) * 32767 * vol * envolvente)
            buf.append(v)
        canales = pygame.mixer.get_init()[2] if pygame.mixer.get_init() else 2
        if canales == 1:
            data = buf.tobytes()
        else:
            est = array.array("h")
            for v in buf:
                est.append(v)
                est.append(v)
            data = est.tobytes()
        return pygame.mixer.Sound(buffer=data)
    except Exception as e:
        log_error(f"generar_beep: {e}")
        return None

# ---------------------------------------------------------------------------
# Parser de duracion + cache en disco
# ---------------------------------------------------------------------------
cache_duraciones = cargar_json_seguro(ARCHIVO_CACHE_DUR, {})

def duracion_mp3(ruta):
    try:
        bitrates_v1_l3 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0]
        bitrates_v2_l3 = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0]
        sample_rates = {
            (1, 3): [44100, 48000, 32000, 0],
            (2, 3): [22050, 24000, 16000, 0],
            (2, 2): [11025, 12000, 8000, 0],
        }
        with open(ruta, "rb") as f:
            head_block = f.read(65536)
        size = os.path.getsize(ruta)
        pos = 0
        if head_block[:3] == b"ID3" and len(head_block) >= 10:
            tag_size = (
                ((head_block[6] & 0x7F) << 21)
                | ((head_block[7] & 0x7F) << 14)
                | ((head_block[8] & 0x7F) << 7)
                | (head_block[9] & 0x7F)
            )
            pos = 10 + tag_size
        if pos >= len(head_block) - 4:
            with open(ruta, "rb") as f:
                f.seek(pos)
                data = f.read(16384)
            local_pos = 0
        else:
            data = head_block
            local_pos = pos

        while local_pos < len(data) - 4:
            if data[local_pos] == 0xFF and (data[local_pos + 1] & 0xE0) == 0xE0:
                break
            local_pos += 1
        if local_pos >= len(data) - 4:
            return None
        h = data[local_pos:local_pos + 4]
        ver_bits = (h[1] >> 3) & 0x03
        layer_bits = (h[1] >> 1) & 0x03
        bitrate_idx = (h[2] >> 4) & 0x0F
        srate_idx = (h[2] >> 2) & 0x03
        if ver_bits == 1 or layer_bits != 1:
            return None
        version = 1 if ver_bits == 3 else 2
        br_table = bitrates_v1_l3 if version == 1 else bitrates_v2_l3
        br = br_table[bitrate_idx] * 1000
        sr = sample_rates.get((version, 3), [44100, 48000, 32000, 0])[srate_idx]
        if br <= 0 or sr <= 0:
            return None
        return max(1.0, (size - pos) * 8 / br)
    except Exception as e:
        log_error(f"duracion_mp3: {e}")
        return None

def duracion_ogg(ruta):
    try:
        with open(ruta, "rb") as f:
            data = f.read()
        if not data.startswith(b"OggS"):
            return None
        last = data.rfind(b"OggS")
        if last < 0 or last + 27 > len(data):
            return None
        granule = struct.unpack("<Q", data[last + 6:last + 14])[0]
        first = data.find(b"\x01vorbis")
        if first < 0:
            return None
        sr = struct.unpack("<I", data[first + 12:first + 16])[0]
        if sr <= 0 or granule == 0xFFFFFFFFFFFFFFFF:
            return None
        return granule / sr
    except Exception as e:
        log_error(f"duracion_ogg: {e}")
        return None

def duracion_wav(ruta):
    try:
        with open(ruta, "rb") as f:
            data = f.read(4096)
        if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            return None
        pos = 12
        byte_rate = None
        data_size = None
        while pos + 8 <= len(data):
            cid = data[pos:pos + 4]
            csize = struct.unpack("<I", data[pos + 4:pos + 8])[0]
            if cid == b"fmt ":
                if csize >= 16:
                    byte_rate = struct.unpack("<I", data[pos + 16:pos + 20])[0]
            elif cid == b"data":
                data_size = csize
                break
            pos += 8 + csize + (csize & 1)
        if byte_rate and data_size:
            return data_size / byte_rate
    except Exception as e:
        log_error(f"duracion_wav: {e}")
    return None

def obtener_duracion(ruta):
    try:
        st = os.stat(ruta)
        clave = f"{ruta}|{st.st_size}|{int(st.st_mtime)}"
        if clave in cache_duraciones:
            return float(cache_duraciones[clave])
    except Exception:
        clave = None

    ext = os.path.splitext(ruta)[1].lower()
    dur = None
    if ext == ".mp3":
        dur = duracion_mp3(ruta)
    elif ext == ".ogg":
        dur = duracion_ogg(ruta)
    elif ext == ".wav":
        dur = duracion_wav(ruta)

    if dur and clave:
        cache_duraciones[clave] = round(float(dur), 2)
        guardar_json_seguro(ARCHIVO_CACHE_DUR, cache_duraciones)
    return dur

# ---------------------------------------------------------------------------
# Portadas e indice SQLite persistente + escaneo incremental
# ---------------------------------------------------------------------------
def crear_portada_placeholder(tamano, fuente_placeholder):
    sup = pygame.Surface(tamano, pygame.SRCALPHA)
    sup.fill((36, 44, 64, 255))
    pygame.draw.rect(sup, ACENTO_SUAVE, (0, 0, tamano[0], tamano[1]), 2)
    txt = fuente_placeholder.render("SIN PORTADA", True, TEXTO_TENUE)
    sup.blit(txt, (tamano[0] // 2 - txt.get_width() // 2, tamano[1] // 2 - txt.get_height() // 2))
    return sup

def buscar_archivo_portada(ruta_carpeta, archivos_lista=None):
    ext_img = (".jpg", ".jpeg", ".png", ".bmp", ".webp")
    try:
        archivos = archivos_lista if archivos_lista is not None else os.listdir(ruta_carpeta)
    except OSError:
        return None
    for nombre in ["cover.jpg", "folder.jpg", "front.jpg", "cover.png", "folder.png"]:
        for f in archivos:
            if f.lower() == nombre:
                return os.path.join(ruta_carpeta, f)
    for f in archivos:
        if f.lower().endswith(ext_img):
            return os.path.join(ruta_carpeta, f)
    return None

def cargar_surface_portada(ruta_img, tamano, placeholder):
    if not ruta_img:
        return placeholder
    try:
        img = Image.open(ruta_img).convert("RGB")
        img = img.resize(tamano, Image.Resampling.LANCZOS)
        return pygame.image.fromstring(img.tobytes(), tamano, img.mode)
    except Exception as e:
        log_error(f"cargando portada {ruta_img}: {e}")
        return placeholder

def _init_db_indice():
    conn = sqlite3.connect(ARCHIVO_INDICE_DB, timeout=30.0)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS carpetas_idx (
            ruta_base TEXT NOT NULL,
            ruta_carpeta TEXT NOT NULL,
            nombre TEXT NOT NULL,
            letra TEXT NOT NULL,
            mtime_ns INTEGER NOT NULL,
            ruta_img TEXT,
            canciones_json TEXT NOT NULL,
            PRIMARY KEY (ruta_base, ruta_carpeta)
        )
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_base ON carpetas_idx(ruta_base)")
    conn.commit()
    return conn

def cargar_indice_rapido_db(ruta_base):
    if not ruta_base or not os.path.exists(ARCHIVO_INDICE_DB):
        return []
    try:
        conn = _init_db_indice()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT ruta_carpeta, nombre, letra, ruta_img, canciones_json
            FROM carpetas_idx
            WHERE ruta_base = ?
            ORDER BY LOWER(nombre) ASC
            """,
            (ruta_base,),
        )
        rows = cur.fetchall()
        conn.close()
        registros = []
        for ruta_c, nombre_alb, letra, ruta_img, canc_json in rows:
            try:
                canciones = json.loads(canc_json)
            except Exception:
                canciones = []
            if canciones and os.path.isdir(ruta_c):
                registros.append({
                    "nombre": nombre_alb,
                    "letra": letra,
                    "ruta": ruta_c,
                    "ruta_img": ruta_img,
                    "canciones": canciones,
                })
        return registros
    except Exception as e:
        log_error(f"cargar_indice_rapido_db: {e}")
        return []

def sincronizar_biblioteca_db(ruta_base, forzar_todo=False):
    if not ruta_base or not os.path.exists(ruta_base):
        return []

    conn = None
    try:
        conn = _init_db_indice()
        cur = conn.cursor()
        prev_map = {}
        if not forzar_todo:
            cur.execute(
                "SELECT ruta_carpeta, mtime_ns FROM carpetas_idx WHERE ruta_base = ?",
                (ruta_base,),
            )
            prev_map = {r[0]: r[1] for r in cur.fetchall()}

        visitadas = set()
        for root, _, files in os.walk(ruta_base):
            canciones = [
                os.path.join(root, f)
                for f in sorted(files)
                if f.lower().endswith(EXTENSIONES_AUDIO)
            ]
            if not canciones:
                continue
            visitadas.add(root)
            try:
                st_root = os.stat(root)
                mtime_ns = int(getattr(st_root, "st_mtime_ns", int(st_root.st_mtime * 1e9)))
            except Exception:
                mtime_ns = 0

            if (not forzar_todo) and (root in prev_map) and (prev_map[root] == mtime_ns):
                continue

            nombre_alb = os.path.basename(root) or root
            letra = letra_inicial_album(nombre_alb)
            ruta_img = buscar_archivo_portada(root, files)
            cur.execute(
                """
                INSERT OR REPLACE INTO carpetas_idx
                (ruta_base, ruta_carpeta, nombre, letra, mtime_ns, ruta_img, canciones_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ruta_base,
                    root,
                    nombre_alb,
                    letra,
                    mtime_ns,
                    ruta_img,
                    json.dumps(canciones, ensure_ascii=False),
                ),
            )

        for ruta_ant in list(prev_map.keys()):
            if ruta_ant not in visitadas:
                cur.execute(
                    "DELETE FROM carpetas_idx WHERE ruta_base = ? AND ruta_carpeta = ?",
                    (ruta_base, ruta_ant),
                )

        conn.commit()
        cur.execute(
            """
            SELECT ruta_carpeta, nombre, letra, ruta_img, canciones_json
            FROM carpetas_idx
            WHERE ruta_base = ?
            ORDER BY LOWER(nombre) ASC
            """,
            (ruta_base,),
        )
        rows = cur.fetchall()
        conn.close()

        registros = []
        for ruta_c, nombre_alb, letra, ruta_img, canc_json in rows:
            try:
                canciones = json.loads(canc_json)
            except Exception:
                canciones = []
            if canciones:
                registros.append({
                    "nombre": nombre_alb,
                    "letra": letra,
                    "ruta": ruta_c,
                    "ruta_img": ruta_img,
                    "canciones": canciones,
                })
        return registros
    except Exception as e:
        log_error(f"sincronizar_biblioteca_db: {e}")
        try:
            if conn:
                conn.close()
        except Exception:
            pass
        return []

# ---------------------------------------------------------------------------
# Serial (soporta pulsacion unica y estado mantenido BTN_HOLD / BTN_RELEASE)
# ---------------------------------------------------------------------------
def listar_puertos_com():
    if not SERIAL_DISPONIBLE:
        return ["NO_PYSERIAL"]
    puertos = [p.device for p in serial.tools.list_ports.comports()]
    return puertos if puertos else ["COM17"]

class ConexionArduino:
    def __init__(self, puerto):
        self.puerto = puerto
        self.ser = None
        self.conectado = False
        self.ultimo_intento = 0.0
        self.ultimo_evento_txt = "Ninguno"
        self.conectar(puerto)

    def conectar(self, puerto):
        self.puerto = puerto
        self.cerrar()
        if not SERIAL_DISPONIBLE:
            return
        try:
            self.ser = serial.Serial(self.puerto, BAUDIOS, timeout=0.02)
            self.conectado = True
        except Exception as e:
            self.ser = None
            self.conectado = False
            log_error(f"conectar serial {self.puerto}: {e}")

    def cerrar(self):
        if self.ser and self.ser.is_open:
            try:
                self.ser.close()
            except Exception:
                pass
        self.ser = None
        self.conectado = False

    def leer_eventos(self):
        eventos = []
        ahora = time.time()
        if not self.ser or not self.ser.is_open:
            self.conectado = False
            if ahora - self.ultimo_intento > 3.0:
                self.ultimo_intento = ahora
                self.conectar(self.puerto)
            return eventos
        try:
            self.conectado = True
            while self.ser.in_waiting > 0:
                linea = self.ser.readline().decode("utf-8", errors="ignore").strip()
                if linea:
                    self.ultimo_evento_txt = linea
                    eventos.append(linea)
        except Exception as e:
            self.conectado = False
            self.cerrar()
            log_error(f"leer serial: {e}")
        return eventos

# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------
def main():
    pygame.init()
    try:
        pygame.mixer.pre_init(44100, -16, 2, 512)
        pygame.mixer.init()
    except Exception as e:
        log_error(f"mixer init: {e}")

    info = pygame.display.Info()
    ANCHO = info.current_w if info.current_w > 0 else 1280
    ALTO = info.current_h if info.current_h > 0 else 720

    pantalla = pygame.display.set_mode((ANCHO, ALTO), pygame.FULLSCREEN)
    pygame.display.set_caption(f"TECNOPLAY ROKOLA {VERSION_APP}")
    reloj = pygame.time.Clock()

    tam_titulo = max(22, int(ALTO * 0.034))
    tam_sub = max(17, int(ALTO * 0.026))
    tam_sonando = max(20, int(ALTO * 0.030))
    tam_lista = max(17, int(ALTO * 0.027))
    tam_info = max(16, int(ALTO * 0.025))
    tam_aviso = max(20, int(ALTO * 0.031))
    tam_pequena = max(12, int(ALTO * 0.018))

    fuente_titulo = pygame.font.SysFont("Segoe UI", tam_titulo, bold=True)
    fuente_sub = pygame.font.SysFont("Segoe UI", tam_sub, bold=True)
    fuente_sonando = pygame.font.SysFont("Segoe UI", tam_sonando, bold=True)
    fuente_lista = pygame.font.SysFont("Segoe UI", tam_lista)
    fuente_info = pygame.font.SysFont("Consolas", tam_info)
    fuente_aviso = pygame.font.SysFont("Segoe UI", tam_aviso, bold=True)
    fuente_pequena = pygame.font.SysFont("Segoe UI", tam_pequena, bold=True)
    fuente_placeholder = pygame.font.SysFont("Segoe UI", tam_sub, bold=True)

    pantalla.fill(FONDO)
    t_boot = fuente_aviso.render(f"Iniciando {VERSION_APP}...", True, ACENTO)
    pantalla.blit(t_boot, (ANCHO // 2 - t_boot.get_width() // 2, ALTO // 2 - t_boot.get_height() // 2))
    pygame.display.flip()

    beep = generar_beep(880, 90, 0.35)

    def rep_sonido_beep():
        if beep:
            try:
                beep.play()
            except Exception:
                pass

    cliente_codi = PeyCodiClient() if PEY_CLIENTE_DISPONIBLE else None

    config = cargar_json_seguro(ARCHIVO_CONFIG, CONFIG_DEFAULT)
    if not str(config.get("ruta_musica") or "").strip():
        config["ruta_musica"] = RUTA_MUSICA_DEFAULT

    estado = cargar_json_seguro(ARCHIVO_ESTADO, ESTADO_DEFAULT)
    estado.setdefault("creditos_desde_codi_corte", 0)
    estado.setdefault("ultimo_evento_codi_aplicado", "")

    historial_cortes = cargar_json_seguro(ARCHIVO_HISTORIAL_CORTES, [])
    if not isinstance(historial_cortes, list):
        historial_cortes = []
    guardar_json_seguro(ARCHIVO_CONFIG, config)

    def aplicar_volumen(guardar=False):
        vol_max = max(10, min(100, int(config.get("volumen_maximo", 100))))
        config["volumen_maximo"] = vol_max
        vol_pct = max(0, min(vol_max, int(config.get("volumen_porcentaje", 85))))
        config["volumen_porcentaje"] = vol_pct
        try:
            if pygame.mixer.get_init():
                pygame.mixer.music.set_volume(vol_pct / 100.0)
        except Exception as e:
            log_error(f"set_volume: {e}")
        if guardar:
            guardar_json_seguro(ARCHIVO_CONFIG, config)

    aplicar_volumen(guardar=False)

    tam_carrusel = max(120, int(ALTO * 0.18))
    tam_grande = max(200, int(ALTO * 0.30))
    tam_central = int(tam_carrusel * 1.38)
    separacion_carrusel = tam_carrusel + 32
    separacion_adyacente = separacion_carrusel + int(tam_carrusel * 0.20) + 14

    ph_grande = crear_portada_placeholder((tam_grande, tam_grande), fuente_placeholder)
    ph_mini = crear_portada_placeholder((tam_carrusel, tam_carrusel), fuente_placeholder)
    ph_central = crear_portada_placeholder((tam_central, tam_central), fuente_placeholder)

    fuente_abc_central = pygame.font.SysFont("Segoe UI", max(48, int(tam_carrusel * 0.72)), bold=True)
    fuente_abc_mini = pygame.font.SysFont("Segoe UI", max(36, int(tam_carrusel * 0.52)), bold=True)

    albumes_todos = []
    albumes = []
    todas_canciones = []
    ruta_musica_activa = RUTA_MUSICA_DEFAULT
    filtro_letra_activa = None

    escaneo_en_curso = False
    resultado_escaneo = None
    lock_escaneo = threading.Lock()
    token_escaneo = 0

    idx_album = 0
    idx_cancion = 0
    cola_reproduccion = []
    sonando_info = "En espera... Inserta creditos o selecciona cancion"
    sonando_ruta = None
    sonando_album_idx = None
    sonando_item_guardado = None
    duracion_actual = 0.0
    ultimo_random_gratis = time.time()
    mensaje_flash = ""
    tiempo_mensaje = 0.0
    creditos_anim = []
    ultimo_check_codi = 0.0

    qr_overlay_activo = False
    qr_paquetes = 1
    qr_overlay_cobro = {}
    qr_overlay_surf = None
    qr_overlay_estado_txt = "PENDIENTE_PAGO"
    qr_overlay_cerrar_en = 0.0

    def guardar_estado_completo():
        cola_serializable = [
            [x[0], x[1], x[2], bool(x[3]), bool(x[4])]
            for x in cola_reproduccion
        ]
        estado["cola_pendiente"] = cola_serializable
        estado["cancion_activa"] = (
            list(sonando_item_guardado) if sonando_item_guardado else None
        )
        guardar_json_seguro(ARCHIVO_ESTADO, estado)

    cola_prev = estado.get("cola_pendiente")
    if isinstance(cola_prev, list):
        for item in cola_prev:
            if isinstance(item, (list, tuple)) and len(item) >= 3:
                nom_c = str(item[0])
                rut_c = str(item[1])
                nom_a = str(item[2])
                es_g = bool(item[3]) if len(item) > 3 else False
                es_ad = bool(item[4]) if len(item) > 4 else False
                if os.path.exists(rut_c):
                    cola_reproduccion.append((nom_c, rut_c, nom_a, es_g, es_ad))

    act_prev = estado.get("cancion_activa")
    if isinstance(act_prev, (list, tuple)) and len(act_prev) >= 3:
        rut_prev = str(act_prev[1])
        if os.path.exists(rut_prev):
            cola_reproduccion.insert(
                0,
                (
                    str(act_prev[0]),
                    rut_prev,
                    str(act_prev[2]),
                    bool(act_prev[3]) if len(act_prev) > 3 else False,
                    bool(act_prev[4]) if len(act_prev) > 4 else False,
                ),
            )
    guardar_estado_completo()

    def notificar(msg, dur=2.5):
        nonlocal mensaje_flash, tiempo_mensaje
        mensaje_flash = msg
        tiempo_mensaje = time.time() + dur

    def cerrar_qr_overlay():
        nonlocal qr_overlay_activo, qr_overlay_cerrar_en
        qr_overlay_activo = False
        qr_overlay_cerrar_en = 0.0

    def generar_cobro_qr_por_paquetes(num_paquetes):
        nonlocal qr_overlay_cobro, qr_overlay_surf, qr_overlay_estado_txt
        paq = max(1, min(MAX_PAQUETES_CODI, int(num_paquetes)))
        monto_total = round(paq * MONTO_PAQUETE_CODI, 2)
        cred_total = paq * CREDITOS_PAQUETE_CODI
        concepto = f"Rocola {cred_total} creditos ({paq}x${formatear_monto_mxn(MONTO_PAQUETE_CODI)})"

        cobro = {}
        if cliente_codi is not None:
            try:
                res = cliente_codi.crear_qr_codi(
                    amount=monto_total,
                    concept=concepto,
                    creditos=cred_total,
                    expiration=360,
                )
                if isinstance(res, dict) and isinstance(res.get("cobro"), dict):
                    cobro = res["cobro"]
            except Exception as e:
                log_error(f"crear_qr_codi: {e}")

        if not cobro:
            cobro = {
                "id": f"QR-{int(time.time())}-{paq}",
                "numRef": str(random.randint(100000, 999999)),
                "amount": monto_total,
                "creditos": cred_total,
                "status": "PENDIENTE_PAGO",
                "qrString": f"CODI_SIM|PAQ:{paq}|MONTO:{monto_total}|CREDITOS:{cred_total}",
            }
        else:
            cobro["amount"] = monto_total
            cobro["creditos"] = cred_total

        qr_overlay_cobro = cobro
        qr_overlay_surf = crear_superficie_qr(cobro.get("qrString", "CODI_SIM"), 205)
        qr_overlay_estado_txt = str(cobro.get("status") or "PENDIENTE_PAGO")

    def abrir_o_alternar_qr_codi():
        nonlocal qr_overlay_activo, qr_paquetes, qr_overlay_cerrar_en
        if qr_overlay_activo:
            cerrar_qr_overlay()
            notificar("QR cerrado", 1.4)
            return

        qr_paquetes = 1
        qr_overlay_cerrar_en = 0.0
        generar_cobro_qr_por_paquetes(qr_paquetes)
        qr_overlay_activo = True
        notificar("QR listo (VOL+ / VOL- ajusta creditos)", 2.4)

    def ajustar_paquetes_qr_codi(delta):
        nonlocal qr_paquetes
        if not qr_overlay_activo:
            return
        nuevo_paq = max(1, min(MAX_PAQUETES_CODI, qr_paquetes + int(delta)))
        if nuevo_paq == qr_paquetes:
            return
        qr_paquetes = nuevo_paq
        generar_cobro_qr_por_paquetes(qr_paquetes)
        rep_sonido_beep()

    def confirmar_pago_qr_en_overlay():
        nonlocal qr_overlay_estado_txt, qr_overlay_cerrar_en
        if not qr_overlay_activo:
            return
        sumar = int(qr_overlay_cobro.get("creditos", CREDITOS_PAQUETE_CODI) or CREDITOS_PAQUETE_CODI)
        monto = qr_overlay_cobro.get("amount", MONTO_PAQUETE_CODI)
        ref = qr_overlay_cobro.get("numRef", "")
        id_qr = qr_overlay_cobro.get("id", "")

        if cliente_codi is not None:
            try:
                res_p = cliente_codi.confirmar_pago_simulado()
                if isinstance(res_p, dict) and isinstance(res_p.get("cobro"), dict):
                    cob_p = res_p["cobro"]
                    ref = cob_p.get("numRef", ref)
                    id_qr = cob_p.get("id", id_qr)
            except Exception as e:
                log_error(f"confirmar_pago_simulado: {e}")

        evento = {
            "id_evento": f"SIM-{int(time.time())}",
            "recibido_en": int(time.time()),
            "type": "codi.qr.payment_received",
            "amount": monto,
            "creditos": sumar,
            "numRef": ref,
            "codiQrId": id_qr,
        }
        guardar_json_seguro(ARCHIVO_EVENTO_CREDITO, evento)
        sincronizar_creditos_codi()
        qr_overlay_estado_txt = f"PAGADO (+{sumar} CREDITOS)"
        qr_overlay_cerrar_en = time.time() + 1.2

    def sincronizar_creditos_codi():
        nonlocal estado, qr_overlay_estado_txt, qr_overlay_cerrar_en
        if not os.path.exists(ARCHIVO_EVENTO_CREDITO):
            return
        try:
            with open(ARCHIVO_EVENTO_CREDITO, "r", encoding="utf-8") as f:
                ev = json.load(f)
        except Exception as e:
            log_error(f"leyendo credito_evento.json: {e}")
            return

        if not isinstance(ev, dict):
            return
        id_ev = str(ev.get("id_evento", "")).strip()
        if not id_ev or id_ev == str(estado.get("ultimo_evento_codi_aplicado", "")):
            return

        ganados = int(ev.get("creditos", 0) or 0)
        if ganados <= 0:
            return

        estado["ultimo_evento_codi_aplicado"] = id_ev
        estado["creditos_disponibles"] = int(estado.get("creditos_disponibles", 0)) + ganados
        estado["creditos_corte_actual"] = int(estado.get("creditos_corte_actual", 0)) + ganados
        estado["creditos_desde_codi_corte"] = int(estado.get("creditos_desde_codi_corte", 0)) + ganados
        creditos_anim.append((time.time(), ganados))
        rep_sonido_beep()
        notificar(f"+{ganados} credito(s) RockoPay MX", 2.8)
        guardar_estado_completo()

        if qr_overlay_activo:
            qr_overlay_estado_txt = f"PAGADO (+{ganados} CREDITOS)"
            qr_overlay_cerrar_en = time.time() + 1.2

        if os.path.exists(ARCHIVO_SALDO_CODI):
            try:
                with open(ARCHIVO_SALDO_CODI, "r", encoding="utf-8") as f:
                    s_data = json.load(f)
                if isinstance(s_data, dict):
                    s_data["creditos_disponibles"] = 0
                    s_data["ultimo_id_evento"] = id_ev
                    s_data["actualizado_en"] = int(time.time())
                    guardar_json_seguro(ARCHIVO_SALDO_CODI, s_data)
            except Exception:
                pass

    def asegurar_portadas_album(alb):
        if alb.get("portadas_listas"):
            return
        r_img = alb.get("ruta_img")
        alb["portada"] = cargar_surface_portada(r_img, (tam_grande, tam_grande), ph_grande)
        alb["portada_mini"] = cargar_surface_portada(r_img, (tam_carrusel, tam_carrusel), ph_mini)
        alb["portada_central"] = cargar_surface_portada(r_img, (tam_central, tam_central), ph_central)
        alb["portadas_listas"] = True

    def aplicar_datos_en_memoria(datos, msg_notificacion=None):
        nonlocal albumes_todos, todas_canciones
        albumes_todos = []
        todas_canciones = []
        for reg in datos:
            alb_obj = {
                "nombre": reg["nombre"],
                "letra": reg["letra"],
                "ruta": reg["ruta"],
                "ruta_img": reg["ruta_img"],
                "portada": ph_grande,
                "portada_mini": ph_mini,
                "portada_central": ph_central,
                "portadas_listas": False,
                "canciones": reg["canciones"],
            }
            albumes_todos.append(alb_obj)
            for c in reg["canciones"]:
                todas_canciones.append((os.path.splitext(os.path.basename(c))[0], c, reg["nombre"]))
        tarjetas_abc_central.clear()
        tarjetas_abc_mini.clear()
        aplicar_filtro_letra(None)
        if msg_notificacion:
            notificar(msg_notificacion, 2.6)

    def aplicar_filtro_letra(letra=None):
        nonlocal albumes, filtro_letra_activa, idx_album, idx_cancion
        filtro_letra_activa = letra
        if letra is None:
            albumes = list(albumes_todos)
        else:
            albumes = [a for a in albumes_todos if a.get("letra") == letra]
        idx_album = 0
        idx_cancion = 0

    def lanzar_escaneo_biblioteca(crear_si_falta=False, forzar_todo=False):
        nonlocal escaneo_en_curso, ruta_musica_activa, token_escaneo
        ruta_musica_activa = resolver_ruta_musica(config, crear_si_falta=crear_si_falta)
        token_escaneo += 1
        mi_token = token_escaneo
        escaneo_en_curso = True

        def _worker():
            nonlocal resultado_escaneo
            datos = sincronizar_biblioteca_db(ruta_musica_activa, forzar_todo=forzar_todo)
            with lock_escaneo:
                resultado_escaneo = (mi_token, datos)

        threading.Thread(target=_worker, daemon=True).start()

    arduino = ConexionArduino(config["puerto_com"])

    desplazamiento_carrusel = 0.0
    pulso_disco = 0.0
    pulso_cancion = 0.0
    scroll_x = 0.0

    t_anim_central = -999.0
    DUR_ANIM_CENTRAL = 0.55

    modo_abecedario = False
    idx_letra_abc = 0

    pidiendo_pin = False
    pin_ingresado = ["0", "0", "0", "0"]
    pin_cursor = 0

    accion_sostenida = None
    fuente_sostenida = None
    t_inicio_sostenido = 0.0
    t_ultimo_repetido = 0.0
    RETARDO_INICIAL_REP = 0.30
    INTERVALO_REP = 0.065

    modo_pantalla = "PRINCIPAL"
    editando_titulo = False
    editando_ruta_musica = False
    editando_pin = False
    idx_menu = 0
    puertos_disp = listar_puertos_com()
    ejecutando = True

    tarjetas_abc_central = {}
    tarjetas_abc_mini = {}

    ruta_inicial_mus = resolver_ruta_musica(config, crear_si_falta=False)
    indice_previo = cargar_indice_rapido_db(ruta_inicial_mus)
    if indice_previo:
        aplicar_datos_en_memoria(
            indice_previo,
            f"Indice cargado ({len(indice_previo)} discos). Verificando cambios...",
        )

    lanzar_escaneo_biblioteca(crear_si_falta=False, forzar_todo=False)
    sincronizar_creditos_codi()

    EVENTO_FIN_CANCION = pygame.USEREVENT + 1
    try:
        pygame.mixer.music.set_endevent(EVENTO_FIN_CANCION)
    except Exception as e:
        log_error(f"set_endevent: {e}")

    cache_paneles = {}

    def panel_cache(clave, ancho, alto, radio=14, color=PANEL, sombra=6):
        k = (clave, ancho, alto, radio, color, sombra)
        if k not in cache_paneles:
            cache_paneles[k] = crear_panel_sombra(ancho, alto, radio, color, (0, 0, 0, 90), sombra)
        return cache_paneles[k]

    def iniciar_sostenido(evento_accion, fuente):
        nonlocal accion_sostenida, fuente_sostenida, t_inicio_sostenido, t_ultimo_repetido
        ahora_s = time.time()
        accion_sostenida = evento_accion
        fuente_sostenida = fuente
        t_inicio_sostenido = ahora_s
        t_ultimo_repetido = ahora_s

    def detener_sostenido(fuente=None):
        nonlocal accion_sostenida, fuente_sostenida
        if fuente is None or fuente_sostenida == fuente:
            accion_sostenida = None
            fuente_sostenida = None

    def cambiar_volumen(delta):
        vol_max = max(10, min(100, int(config.get("volumen_maximo", 100))))
        nuevo = max(0, min(vol_max, int(config.get("volumen_porcentaje", 85)) + delta))
        config["volumen_porcentaje"] = nuevo
        aplicar_volumen(guardar=True)
        notificar(f"Volumen: {nuevo}% (Max {vol_max}%)", 1.3)

    def procesar_pulso(origen):
        nonlocal estado
        if origen == "MONEDERO":
            req = max(1, int(config.get("pulsos_monedero_por_credito", 1)))
            cred_x_moneda = max(1, int(config.get("creditos_por_moneda", 1)))
            estado["pulsos_monedero_pendientes"] += 1
            if estado["pulsos_monedero_pendientes"] >= req:
                ciclos = estado["pulsos_monedero_pendientes"] // req
                estado["pulsos_monedero_pendientes"] %= req
                ganados = ciclos * cred_x_moneda
                estado["creditos_disponibles"] += ganados
                estado["creditos_corte_actual"] += ganados
                estado["creditos_desde_monedero_corte"] += ganados
                creditos_anim.append((time.time(), ganados))
                rep_sonido_beep()
                notificar(f"+{ganados} credito(s)")
            guardar_estado_completo()

    def entrar_a_config():
        nonlocal modo_pantalla, idx_menu, puertos_disp, editando_titulo, editando_ruta_musica, editando_pin, pidiendo_pin
        pidiendo_pin = False
        modo_pantalla = "CONFIG"
        idx_menu = 0
        editando_titulo = False
        editando_ruta_musica = False
        editando_pin = False
        puertos_disp = listar_puertos_com()

    def toggle_busqueda_abc():
        nonlocal modo_abecedario, idx_letra_abc, t_anim_central, pulso_disco
        if not modo_abecedario:
            modo_abecedario = True
            if albumes:
                letra_act = albumes[idx_album].get("letra", "A")
                if letra_act in LETRAS_ABC:
                    idx_letra_abc = LETRAS_ABC.index(letra_act)
            t_anim_central = time.time()
            pulso_disco = 1.0
            notificar("BUSCAR POR LETRA: elige con Izq/Der y pulsa BOTON VERDE", 2.4)
        else:
            modo_abecedario = False
            if filtro_letra_activa is not None:
                aplicar_filtro_letra(None)
                notificar(f"Mostrando todos ({len(albumes)} discos)", 2.0)
            else:
                notificar("Busqueda cancelada", 1.5)

    def confirmar_letra_abc():
        nonlocal modo_abecedario, t_anim_central, pulso_disco
        letra = LETRAS_ABC[idx_letra_abc]
        coincidencias = [a for a in albumes_todos if a.get("letra") == letra]
        if not coincidencias:
            notificar(f"No hay artistas/discos con '{letra}'", 2.0)
            return
        aplicar_filtro_letra(letra)
        modo_abecedario = False
        t_anim_central = time.time()
        pulso_disco = 1.0
        notificar(f"Letra {letra}: {len(albumes)} disco(s)  [Buscar = ver todos]", 2.6)

    def accion_carpeta_ant():
        nonlocal idx_album, idx_cancion, idx_letra_abc, desplazamiento_carrusel, pulso_disco, t_anim_central
        if modo_abecedario:
            idx_letra_abc = (idx_letra_abc - 1) % len(LETRAS_ABC)
            desplazamiento_carrusel = -float(separacion_carrusel)
            pulso_disco = 1.0
            t_anim_central = time.time()
            return
        if albumes:
            idx_album = (idx_album - 1) % len(albumes)
            idx_cancion = 0
            desplazamiento_carrusel = -float(separacion_carrusel)
            pulso_disco = 1.0
            t_anim_central = time.time()

    def accion_carpeta_sig():
        nonlocal idx_album, idx_cancion, idx_letra_abc, desplazamiento_carrusel, pulso_disco, t_anim_central
        if modo_abecedario:
            idx_letra_abc = (idx_letra_abc + 1) % len(LETRAS_ABC)
            desplazamiento_carrusel = float(separacion_carrusel)
            pulso_disco = 1.0
            t_anim_central = time.time()
            return
        if albumes:
            idx_album = (idx_album + 1) % len(albumes)
            idx_cancion = 0
            desplazamiento_carrusel = float(separacion_carrusel)
            pulso_disco = 1.0
            t_anim_central = time.time()

    def accion_cancion_ant():
        nonlocal idx_cancion, pulso_cancion
        if modo_abecedario:
            return
        if albumes:
            total = len(albumes[idx_album]["canciones"])
            idx_cancion = (idx_cancion - 1) % total
            pulso_cancion = 1.0

    def accion_cancion_sig():
        nonlocal idx_cancion, pulso_cancion
        if modo_abecedario:
            return
        if albumes:
            total = len(albumes[idx_album]["canciones"])
            idx_cancion = (idx_cancion + 1) % total
            pulso_cancion = 1.0

    def accion_pedir():
        nonlocal estado
        if qr_overlay_activo:
            confirmar_pago_qr_en_overlay()
            return
        if modo_abecedario:
            confirmar_letra_abc()
            return
        if not albumes:
            return
        costo = max(1, int(config.get("creditos_por_cancion", 1)))
        if estado["creditos_disponibles"] < costo:
            notificar(f"Requiere {costo} credito(s)", 2.0)
            return
        ruta_c = albumes[idx_album]["canciones"][idx_cancion]
        nombre_c = os.path.splitext(os.path.basename(ruta_c))[0]
        nombre_a = albumes[idx_album]["nombre"]
        cola_reproduccion.append((nombre_c, ruta_c, nombre_a, False, False))
        estado["creditos_disponibles"] -= costo
        guardar_estado_completo()
        notificar(f"A la cola (-{costo}): {nombre_c[:32]}", 2.0)

    def accion_adelantar():
        nonlocal estado
        if modo_abecedario or not albumes:
            return
        costo_base = max(1, int(config.get("creditos_por_cancion", 1)))
        costo = max(costo_base * 2, int(config.get("costo_adelantar", costo_base * 2)))
        if estado["creditos_disponibles"] < costo:
            notificar(f"Adelantar requiere {costo} creditos", 2.5)
            return
        ruta_c = albumes[idx_album]["canciones"][idx_cancion]
        nombre_c = os.path.splitext(os.path.basename(ruta_c))[0]
        nombre_a = albumes[idx_album]["nombre"]
        cola_reproduccion.insert(0, (nombre_c, ruta_c, nombre_a, False, True))
        estado["creditos_disponibles"] -= costo
        guardar_estado_completo()
        notificar(f"ADELANTADA (-{costo}): {nombre_c[:30]}", 2.5)

    def accion_saltar():
        if pygame.mixer.music.get_busy():
            pygame.mixer.music.stop()
            notificar("Cancion omitida", 1.5)

    def aplicar_seleccion_carpeta():
        elegida = seleccionar_carpeta_dialogo(ruta_musica_activa)
        if elegida:
            config["ruta_musica"] = elegida
            guardar_json_seguro(ARCHIVO_CONFIG, config)
            lanzar_escaneo_biblioteca(crear_si_falta=False, forzar_todo=False)
            notificar(f"Cargando carpeta: {elegida}", 2.8)
        else:
            notificar("Sin cambios de carpeta", 1.8)

    def ajustar_item_config(delta):
        nonlocal puertos_disp
        if idx_menu == 1:
            aplicar_seleccion_carpeta()
        elif idx_menu == 2:
            lanzar_escaneo_biblioteca(crear_si_falta=False, forzar_todo=True)
            notificar("Reescaneando biblioteca completa...", 2.0)
        elif idx_menu == 3:
            vol_max = max(10, min(100, int(config.get("volumen_maximo", 100))))
            config["volumen_porcentaje"] = max(0, min(vol_max, int(config.get("volumen_porcentaje", 85)) + delta))
            aplicar_volumen(guardar=False)
        elif idx_menu == 4:
            config["volumen_maximo"] = max(10, min(100, int(config.get("volumen_maximo", 100)) + delta))
            aplicar_volumen(guardar=False)
        elif idx_menu == 5:
            config["creditos_por_cancion"] = max(1, int(config.get("creditos_por_cancion", 1)) + delta)
            config["costo_adelantar"] = config["creditos_por_cancion"] * 2
        elif idx_menu == 6:
            config["creditos_por_moneda"] = max(1, int(config.get("creditos_por_moneda", 1)) + delta)
        elif idx_menu == 7:
            config["pulsos_monedero_por_credito"] = max(1, int(config.get("pulsos_monedero_por_credito", 1)) + delta)
        elif idx_menu == 8:
            config["random_gratis_activo"] = not config["random_gratis_activo"]
        elif idx_menu == 9:
            config["random_gratis_minutos"] = max(1, config["random_gratis_minutos"] + delta)
        elif idx_menu == 10:
            config["solo_random_si_esta_libre"] = not config["solo_random_si_esta_libre"]
        elif idx_menu == 11:
            puertos_disp = listar_puertos_com()
            if config["puerto_com"] in puertos_disp:
                pos = puertos_disp.index(config["puerto_com"])
                config["puerto_com"] = puertos_disp[(pos + delta) % len(puertos_disp)]
            else:
                config["puerto_com"] = puertos_disp[0]
            arduino.conectar(config["puerto_com"])
        elif idx_menu == 12:
            puertos_disp = listar_puertos_com()
            arduino.conectar(config["puerto_com"])
            notificar(f"Puertos: {', '.join(puertos_disp)}", 2.4)
        elif idx_menu == 13:
            config["escala_letrero_sup"] = round(
                max(0.6, min(1.6, float(config.get("escala_letrero_sup", 1.0)) + delta * 0.1)), 1
            )
        elif idx_menu == 14:
            config["escala_firma_inf"] = round(
                max(0.6, min(1.6, float(config.get("escala_firma_inf", 1.0)) + delta * 0.1)), 1
            )
        elif idx_menu == 15:
            config["pin_activo"] = not bool(config.get("pin_activo", False))
        guardar_json_seguro(ARCHIVO_CONFIG, config)

    def activar_item_config():
        nonlocal estado, editando_titulo, editando_ruta_musica, editando_pin, ejecutando, historial_cortes
        if idx_menu == 0:
            editando_ruta_musica = False
            editando_pin = False
            editando_titulo = not editando_titulo
            guardar_json_seguro(ARCHIVO_CONFIG, config)
        elif idx_menu == 1:
            if TK_DISPONIBLE:
                aplicar_seleccion_carpeta()
            else:
                editando_titulo = False
                editando_pin = False
                editando_ruta_musica = not editando_ruta_musica
                guardar_json_seguro(ARCHIVO_CONFIG, config)
        elif idx_menu == 2:
            lanzar_escaneo_biblioteca(crear_si_falta=False, forzar_todo=True)
            notificar("Reescaneando biblioteca completa...", 2.0)
        elif idx_menu in (3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15):
            ajustar_item_config(1)
        elif idx_menu == 16:
            editando_titulo = False
            editando_ruta_musica = False
            editando_pin = not editando_pin
            guardar_json_seguro(ARCHIVO_CONFIG, config)
        elif idx_menu == 17:
            ahora_str = time.strftime("%Y-%m-%d %H:%M:%S")
            registro_corte = {
                "fecha": ahora_str,
                "creditos_total": estado["creditos_corte_actual"],
                "por_monedero": estado["creditos_desde_monedero_corte"],
                "por_codi": estado.get("creditos_desde_codi_corte", 0),
            }
            historial_cortes.insert(0, registro_corte)
            historial_cortes = historial_cortes[:50]
            guardar_json_seguro(ARCHIVO_HISTORIAL_CORTES, historial_cortes)

            estado["creditos_corte_actual"] = 0
            estado["creditos_desde_monedero_corte"] = 0
            estado["creditos_desde_codi_corte"] = 0
            estado["ultimo_corte_timestamp"] = ahora_str
            guardar_estado_completo()
            notificar("Corte guardado en historial y reiniciado a 0", 3.0)
        elif idx_menu == 18:
            cola_reproduccion.clear()
            guardar_estado_completo()
            notificar("Cola de reproduccion vaciada", 2.0)
        elif idx_menu == 19:
            try:
                subprocess.Popen("explorer.exe")
            except Exception as e:
                log_error(f"explorer: {e}")
            pygame.display.iconify()
        elif idx_menu == 20:
            try:
                subprocess.Popen("explorer.exe")
            except Exception:
                pass
            ejecutando = False

    def aplicar_evento_control(ev):
        nonlocal modo_pantalla, idx_menu, puertos_disp, editando_titulo, editando_ruta_musica
        nonlocal editando_pin, modo_abecedario, pidiendo_pin, pin_ingresado, pin_cursor

        if ev.startswith("BTN_HOLD:"):
            accion = "BTN:" + ev.split(":", 1)[1]
            aplicar_evento_control(accion)
            iniciar_sostenido(accion, f"SERIAL:{ev.split(':', 1)[1]}")
            return
        if ev.startswith("BTN_RELEASE:"):
            detener_sostenido(f"SERIAL:{ev.split(':', 1)[1]}")
            return

        if ev == "BTN:QR_CODI":
            abrir_o_alternar_qr_codi()
            return
        if ev == "BTN:VOL_MAS":
            if qr_overlay_activo:
                ajustar_paquetes_qr_codi(1)
            else:
                cambiar_volumen(1)
            return
        if ev == "BTN:VOL_MENOS":
            if qr_overlay_activo:
                ajustar_paquetes_qr_codi(-1)
            else:
                cambiar_volumen(-1)
            return
        if ev == "PULSO:MONEDERO":
            procesar_pulso("MONEDERO")
            return

        if qr_overlay_activo:
            if ev == "BTN:PEDIR":
                confirmar_pago_qr_en_overlay()
            elif ev in ("BTN:SALTAR", "BTN:CONFIG"):
                cerrar_qr_overlay()
                notificar("QR cerrado", 1.4)
            return

        if ev == "BTN:CONFIG":
            modo_abecedario = False
            detener_sostenido()
            if pidiendo_pin:
                pidiendo_pin = False
                return
            if modo_pantalla == "PRINCIPAL":
                if bool(config.get("pin_activo", False)):
                    pidiendo_pin = True
                    pin_ingresado = ["0", "0", "0", "0"]
                    pin_cursor = 0
                else:
                    entrar_a_config()
            else:
                editando_titulo = False
                editando_ruta_musica = False
                editando_pin = False
                modo_pantalla = "PRINCIPAL"
                guardar_json_seguro(ARCHIVO_CONFIG, config)
            return

        if pidiendo_pin:
            if ev == "BTN:CARPETA_ANT":
                pin_cursor = (pin_cursor - 1) % 4
            elif ev == "BTN:CARPETA_SIG":
                pin_cursor = (pin_cursor + 1) % 4
            elif ev == "BTN:CANCION_ANT":
                pin_ingresado[pin_cursor] = str((int(pin_ingresado[pin_cursor]) + 1) % 10)
            elif ev == "BTN:CANCION_SIG":
                pin_ingresado[pin_cursor] = str((int(pin_ingresado[pin_cursor]) - 1) % 10)
            elif ev == "BTN:PEDIR":
                esperado = str(config.get("pin_codigo") or "1234").zfill(4)[:4]
                if "".join(pin_ingresado) == esperado:
                    entrar_a_config()
                else:
                    notificar("PIN incorrecto", 2.0)
                    pin_ingresado = ["0", "0", "0", "0"]
                    pin_cursor = 0
            elif ev == "BTN:SALTAR":
                pidiendo_pin = False
            return

        if modo_pantalla == "PRINCIPAL":
            if ev == "BTN:BUSCAR":
                toggle_busqueda_abc()
            elif ev == "BTN:CARPETA_ANT":
                accion_carpeta_ant()
            elif ev == "BTN:CARPETA_SIG":
                accion_carpeta_sig()
            elif ev == "BTN:CANCION_ANT":
                accion_cancion_ant()
            elif ev == "BTN:CANCION_SIG":
                accion_cancion_sig()
            elif ev == "BTN:PEDIR":
                accion_pedir()
            elif ev == "BTN:ADELANTAR":
                accion_adelantar()
            elif ev == "BTN:SALTAR":
                if modo_abecedario:
                    modo_abecedario = False
                    notificar("Busqueda cerrada", 1.4)
                else:
                    accion_saltar()
        else:
            total_items = 21
            if ev == "BTN:CANCION_ANT":
                editando_titulo = False
                editando_ruta_musica = False
                editando_pin = False
                idx_menu = (idx_menu - 1) % total_items
            elif ev == "BTN:CANCION_SIG":
                editando_titulo = False
                editando_ruta_musica = False
                editando_pin = False
                idx_menu = (idx_menu + 1) % total_items
            elif ev == "BTN:CARPETA_ANT":
                ajustar_item_config(-1)
            elif ev == "BTN:CARPETA_SIG":
                ajustar_item_config(1)
            elif ev == "BTN:PEDIR":
                activar_item_config()
            elif ev == "BTN:SALTAR":
                editando_titulo = False
                editando_ruta_musica = False
                editando_pin = False
                modo_pantalla = "PRINCIPAL"
                guardar_json_seguro(ARCHIVO_CONFIG, config)

    letrero_cache = {"texto": None, "escala": None, "surf": None}

    def obtener_surf_letrero(texto, escala):
        if letrero_cache["texto"] != texto or letrero_cache["escala"] != escala:
            fuente_dyn = pygame.font.SysFont("Segoe UI", max(16, int(tam_titulo * escala)), bold=True)
            surf = fuente_dyn.render(texto, True, (255, 255, 255))
            letrero_cache.update({"texto": texto, "escala": escala, "surf": surf})
        return letrero_cache["surf"]

    firma_cache = {"escala": None, "surf": None, "sombra": None}

    def obtener_surf_firma(escala):
        if firma_cache["escala"] != escala:
            f = pygame.font.SysFont("Consolas", max(13, int(tam_info * escala)), bold=True)
            base = f.render("-= Made By Don A.E =-", True, (255, 255, 255))
            ancho, alto_t = base.get_size()
            grad = pygame.Surface((ancho, alto_t), pygame.SRCALPHA)
            for y in range(alto_t):
                ff = y / max(1, alto_t - 1)
                c = mezclar(DORADO, DORADO_OSCURO, ff)
                pygame.draw.line(grad, (*c, 255), (0, y), (ancho, y))
            grad.blit(base, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            sombra = pygame.Surface((ancho + 4, alto_t + 4), pygame.SRCALPHA)
            tmp = grad.copy()
            tmp.fill((0, 0, 0, 160), special_flags=pygame.BLEND_RGBA_MULT)
            sombra.blit(tmp, (2, 2))
            firma_cache.update({"escala": escala, "surf": grad, "sombra": sombra})
        return firma_cache["surf"], firma_cache["sombra"]

    def dibujar_texto_sombra(surf_dest, surf_texto, x, y, offs=(2, 2)):
        sombra = surf_texto.copy()
        sombra.fill((0, 0, 0, 140), special_flags=pygame.BLEND_RGBA_MULT)
        surf_dest.blit(sombra, (x + offs[0], y + offs[1]))
        surf_dest.blit(surf_texto, (x, y))

    def obtener_tarjeta_abc(letra, es_central):
        cache = tarjetas_abc_central if es_central else tarjetas_abc_mini
        if letra in cache:
            return cache[letra]
        lado = tam_central if es_central else tam_carrusel
        fnt = fuente_abc_central if es_central else fuente_abc_mini
        sup = pygame.Surface((lado, lado), pygame.SRCALPHA)
        fondo_c = PANEL_HL if es_central else PANEL_ALT
        pygame.draw.rect(sup, (*fondo_c, 255), (0, 0, lado, lado), border_radius=14)
        borde_c = DORADO if es_central else ACENTO_SUAVE
        pygame.draw.rect(sup, borde_c, (0, 0, lado, lado), 3 if es_central else 2, border_radius=14)
        txt = fnt.render(letra, True, DORADO if es_central else TEXTO)
        sup.blit(txt, (lado // 2 - txt.get_width() // 2, lado // 2 - txt.get_height() // 2 - 4))
        conteo = sum(1 for a in albumes_todos if a.get("letra") == letra)
        t_cnt = fuente_pequena.render(f"{conteo}", True, ACENTO if conteo > 0 else TEXTO_TENUE)
        sup.blit(t_cnt, (lado // 2 - t_cnt.get_width() // 2, lado - t_cnt.get_height() - 8))
        cache[letra] = sup
        return sup

    # ------------------------------------------------------------------
    # Loop principal
    # ------------------------------------------------------------------
    while ejecutando:
        ahora = time.time()
        dt = reloj.tick(FPS) / 1000.0

        if (ahora - ultimo_check_codi) >= 1.0:
            ultimo_check_codi = ahora
            sincronizar_creditos_codi()

        if qr_overlay_activo and qr_overlay_cerrar_en > 0 and ahora >= qr_overlay_cerrar_en:
            cerrar_qr_overlay()

        pendiente = None
        with lock_escaneo:
            if resultado_escaneo is not None:
                pendiente = resultado_escaneo
                resultado_escaneo = None
        if pendiente is not None:
            tok, datos = pendiente
            if tok == token_escaneo:
                escaneo_en_curso = False
                aplicar_datos_en_memoria(
                    datos,
                    f"Biblioteca lista: {len(datos)} discos / {sum(len(d['canciones']) for d in datos)} temas",
                )

        scroll_x += float(config.get("velocidad_letrero_sup", 95.0)) * dt

        if abs(desplazamiento_carrusel) > 0.5:
            desplazamiento_carrusel *= 0.72
        else:
            desplazamiento_carrusel = 0.0
        if pulso_disco > 0.01:
            pulso_disco *= 0.82
        else:
            pulso_disco = 0.0
        if pulso_cancion > 0.01:
            pulso_cancion *= 0.80
        else:
            pulso_cancion = 0.0

        if accion_sostenida is not None:
            if (ahora - t_inicio_sostenido) >= RETARDO_INICIAL_REP:
                if (ahora - t_ultimo_repetido) >= INTERVALO_REP:
                    t_ultimo_repetido = ahora
                    aplicar_evento_control(accion_sostenida)

        for linea in arduino.leer_eventos():
            if linea.startswith(("BTN:", "BTN_HOLD:", "BTN_RELEASE:", "PULSO:")):
                aplicar_evento_control(linea)

        if config["random_gratis_activo"] and todas_canciones:
            intervalo = max(1, int(config["random_gratis_minutos"])) * 60
            libre = (not pygame.mixer.music.get_busy()) and (len(cola_reproduccion) == 0)
            if (ahora - ultimo_random_gratis) >= intervalo:
                if (not config["solo_random_si_esta_libre"]) or libre:
                    el = random.choice(todas_canciones)
                    cola_reproduccion.append((el[0], el[1], el[2], True, False))
                    ultimo_random_gratis = ahora
                    guardar_estado_completo()

        if not pygame.mixer.music.get_busy():
            if cola_reproduccion:
                nombre_c, ruta_c, nombre_a, es_gratis, adelantada = cola_reproduccion.pop(0)
                etiqueta = ""
                if adelantada:
                    etiqueta = " [ADELANTADA]"
                elif es_gratis:
                    etiqueta = " [GRATIS]"
                sonando_info = f"{nombre_c} — {nombre_a}{etiqueta}"
                sonando_ruta = ruta_c
                sonando_item_guardado = (nombre_c, ruta_c, nombre_a, es_gratis, adelantada)
                sonando_album_idx = None
                for i, a in enumerate(albumes):
                    if ruta_c in a["canciones"]:
                        asegurar_portadas_album(a)
                        sonando_album_idx = i
                        break
                try:
                    pygame.mixer.music.load(ruta_c)
                    aplicar_volumen(guardar=False)
                    pygame.mixer.music.play()
                    duracion_actual = obtener_duracion(ruta_c) or 0.0
                    ultimo_random_gratis = time.time()
                    guardar_estado_completo()
                except Exception as e:
                    log_error(f"reproduciendo {ruta_c}: {e}")
                    sonando_item_guardado = None
                    guardar_estado_completo()
            else:
                if sonando_item_guardado is not None:
                    sonando_item_guardado = None
                    guardar_estado_completo()
                sonando_info = "En espera... Inserta creditos o selecciona cancion"
                sonando_ruta = None
                sonando_album_idx = None
                duracion_actual = 0.0

        for evento in pygame.event.get():
            if evento.type == pygame.QUIT:
                if modo_pantalla == "CONFIG":
                    ejecutando = False
            elif evento.type == pygame.KEYUP:
                detener_sostenido(f"KEY:{evento.key}")
            elif evento.type == EVENTO_FIN_CANCION:
                pass
            elif evento.type == pygame.KEYDOWN:
                if modo_pantalla == "CONFIG" and editando_titulo:
                    if evento.key in (pygame.K_RETURN, pygame.K_ESCAPE):
                        editando_titulo = False
                        guardar_json_seguro(ARCHIVO_CONFIG, config)
                    elif evento.key == pygame.K_BACKSPACE:
                        config["nombre_rockola"] = config["nombre_rockola"][:-1]
                    elif evento.unicode and evento.unicode.isprintable():
                        if len(config["nombre_rockola"]) < 48:
                            config["nombre_rockola"] += evento.unicode
                    continue

                if modo_pantalla == "CONFIG" and editando_ruta_musica:
                    if evento.key in (pygame.K_RETURN, pygame.K_ESCAPE):
                        editando_ruta_musica = False
                        guardar_json_seguro(ARCHIVO_CONFIG, config)
                        lanzar_escaneo_biblioteca(crear_si_falta=False, forzar_todo=False)
                        notificar("Cargando nueva ruta...", 2.2)
                    elif evento.key == pygame.K_BACKSPACE:
                        config["ruta_musica"] = str(config.get("ruta_musica") or "")[:-1]
                    elif evento.unicode and evento.unicode.isprintable():
                        actual = str(config.get("ruta_musica") or "")
                        if len(actual) < 180:
                            config["ruta_musica"] = actual + evento.unicode
                    continue

                if modo_pantalla == "CONFIG" and editando_pin:
                    if evento.key in (pygame.K_RETURN, pygame.K_ESCAPE):
                        editando_pin = False
                        guardar_json_seguro(ARCHIVO_CONFIG, config)
                    elif evento.key == pygame.K_BACKSPACE:
                        config["pin_codigo"] = str(config.get("pin_codigo") or "")[:-1]
                    elif evento.unicode and evento.unicode.isdigit():
                        actual_p = str(config.get("pin_codigo") or "")
                        if len(actual_p) < 4:
                            config["pin_codigo"] = actual_p + evento.unicode
                    continue

                if evento.key == pygame.K_ESCAPE:
                    if qr_overlay_activo:
                        cerrar_qr_overlay()
                        notificar("QR cerrado", 1.4)
                    elif pidiendo_pin:
                        pidiendo_pin = False
                    elif modo_abecedario:
                        modo_abecedario = False
                        notificar("Busqueda cerrada", 1.4)
                    elif modo_pantalla == "CONFIG":
                        modo_pantalla = "PRINCIPAL"
                        guardar_json_seguro(ARCHIVO_CONFIG, config)
                elif evento.key == pygame.K_q:
                    aplicar_evento_control("BTN:QR_CODI")
                elif qr_overlay_activo and evento.key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                    aplicar_evento_control("BTN:VOL_MAS")
                elif qr_overlay_activo and evento.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    aplicar_evento_control("BTN:VOL_MENOS")
                elif qr_overlay_activo and evento.key == pygame.K_RETURN:
                    confirmar_pago_qr_en_overlay()
                elif qr_overlay_activo:
                    pass
                elif evento.key in (pygame.K_F3, pygame.K_SLASH):
                    aplicar_evento_control("BTN:BUSCAR")
                elif evento.key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                    aplicar_evento_control("BTN:VOL_MAS")
                    iniciar_sostenido("BTN:VOL_MAS", f"KEY:{evento.key}")
                elif evento.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    aplicar_evento_control("BTN:VOL_MENOS")
                    iniciar_sostenido("BTN:VOL_MENOS", f"KEY:{evento.key}")
                elif evento.key == pygame.K_F10:
                    aplicar_evento_control("BTN:CONFIG")
                elif evento.key == pygame.K_m:
                    aplicar_evento_control("PULSO:MONEDERO")
                elif evento.key == pygame.K_LEFT:
                    aplicar_evento_control("BTN:CARPETA_ANT")
                    iniciar_sostenido("BTN:CARPETA_ANT", f"KEY:{evento.key}")
                elif evento.key == pygame.K_RIGHT:
                    aplicar_evento_control("BTN:CARPETA_SIG")
                    iniciar_sostenido("BTN:CARPETA_SIG", f"KEY:{evento.key}")
                elif evento.key == pygame.K_UP:
                    aplicar_evento_control("BTN:CANCION_ANT")
                    iniciar_sostenido("BTN:CANCION_ANT", f"KEY:{evento.key}")
                elif evento.key == pygame.K_DOWN:
                    aplicar_evento_control("BTN:CANCION_SIG")
                    iniciar_sostenido("BTN:CANCION_SIG", f"KEY:{evento.key}")
                elif evento.key == pygame.K_RETURN:
                    aplicar_evento_control("BTN:PEDIR")
                elif evento.key == pygame.K_a:
                    aplicar_evento_control("BTN:ADELANTAR")
                elif evento.key == pygame.K_n:
                    aplicar_evento_control("BTN:SALTAR")

        pantalla.fill(FONDO)

        alto_barra_sup = max(58, int(ALTO * 0.085))
        alto_barra_inf = max(142, int(ALTO * 0.21))

        barra_sup = panel_cache("sup", ANCHO, alto_barra_sup, radio=0, color=PANEL, sombra=4)
        pantalla.blit(barra_sup, (0, 0))
        pygame.draw.line(pantalla, ACENTO_SUAVE, (0, alto_barra_sup - 1), (ANCHO, alto_barra_sup - 1))

        radio_c = 12
        cx = ANCHO - 30 - radio_c
        cy = alto_barra_sup // 2
        color_c = AZUL_CELESTE if arduino.conectado else ROJO
        halo = pygame.Surface((radio_c * 4, radio_c * 4), pygame.SRCALPHA)
        pygame.draw.circle(halo, (*color_c, 60), (radio_c * 2, radio_c * 2), radio_c * 2)
        pygame.draw.circle(halo, (*color_c, 120), (radio_c * 2, radio_c * 2), int(radio_c * 1.5))
        pantalla.blit(halo, (cx - radio_c * 2, cy - radio_c * 2))
        pygame.draw.circle(pantalla, color_c, (cx, cy), radio_c)

        creditos_num = int(estado.get("creditos_disponibles", 0))
        color_bolita_cred = VERDE if creditos_num > 0 else DORADO
        color_borde_cred = oscurecer(VERDE, 0.35) if creditos_num > 0 else DORADO_OSCURO

        radio_moneda = max(12, int(tam_titulo * 0.5))
        cx_moneda = cx - radio_c - 18 - radio_moneda
        cy_moneda = alto_barra_sup // 2
        pygame.draw.circle(pantalla, color_borde_cred, (cx_moneda, cy_moneda), radio_moneda)
        pygame.draw.circle(pantalla, color_bolita_cred, (cx_moneda, cy_moneda), radio_moneda - 2)
        pygame.draw.circle(
            pantalla,
            aclarar(color_bolita_cred, 0.4),
            (cx_moneda - radio_moneda // 3, cy_moneda - radio_moneda // 3),
            max(2, radio_moneda // 4),
        )

        texto_cred = f"CREDITOS: {creditos_num}"
        pulso_cred = 0.0
        for t0, _ in creditos_anim:
            d = ahora - t0
            if 0 <= d < 0.5:
                pulso_cred = max(pulso_cred, 1.0 - d / 0.5)
        color_txt = aclarar(DORADO, pulso_cred) if pulso_cred > 0.01 else DORADO
        txt_cred = fuente_titulo.render(texto_cred, True, color_txt)
        x_cred = cx_moneda - radio_moneda - 10 - txt_cred.get_width()
        y_cred = alto_barra_sup // 2 - txt_cred.get_height() // 2
        dibujar_texto_sombra(pantalla, txt_cred, x_cred, y_cred)

        creditos_anim = [(t, n) for (t, n) in creditos_anim if ahora - t < 1.2]
        for t0, n in creditos_anim:
            d = ahora - t0
            if 0 <= d < 1.2:
                alpha = max(0, int(255 * (1.0 - d / 1.2)))
                subida = int(40 * ease_out_cubic(d / 1.2))
                txt = fuente_sub.render(f"+{n}", True, VERDE)
                tmp = pygame.Surface(txt.get_size(), pygame.SRCALPHA)
                tmp.blit(txt, (0, 0))
                tmp.set_alpha(alpha)
                pantalla.blit(tmp, (cx_moneda - 10, y_cred - 10 - subida))

        escala_letrero = float(config.get("escala_letrero_sup", 1.0))
        nombre_sup = str(config.get("nombre_rockola") or "ROCKOLA").upper()
        surf_let = obtener_surf_letrero(nombre_sup, escala_letrero)
        color_l = color_marquesina(ahora)
        surf_let_col = surf_let.copy()
        surf_let_col.fill((*color_l, 255), special_flags=pygame.BLEND_RGBA_MULT)
        sombra_l = surf_let_col.copy()
        sombra_l.fill((0, 0, 0, 140), special_flags=pygame.BLEND_RGBA_MULT)

        ancho_let_box = max(200, x_cred - 44)
        rect_let = pygame.Rect(24, 4, ancho_let_box, alto_barra_sup - 8)
        pantalla.set_clip(rect_let)
        ancho_txt = surf_let_col.get_width()
        paso = ancho_txt + 80
        desp = scroll_x % paso
        x_dib = rect_let.right - desp
        while x_dib > rect_let.left - ancho_txt:
            pantalla.blit(sombra_l, (int(x_dib) + 2, int(rect_let.centery - surf_let_col.get_height() // 2) + 2))
            pantalla.blit(surf_let_col, (int(x_dib), int(rect_let.centery - surf_let_col.get_height() // 2)))
            x_dib -= paso
        pantalla.set_clip(None)

        area_top = alto_barra_sup + 10
        area_bot = ALTO - alto_barra_inf - 10

        if modo_pantalla == "PRINCIPAL":
            if escaneo_en_curso and not albumes_todos:
                aviso = fuente_aviso.render(f"Cargando biblioteca en: {ruta_musica_activa} ...", True, ACENTO)
                pantalla.blit(aviso, (ANCHO // 2 - aviso.get_width() // 2, ALTO // 2 - 20))
            elif not albumes_todos:
                aviso = fuente_aviso.render(f"Sin musica en {ruta_musica_activa} (usa Config para elegir carpeta)", True, TEXTO)
                pantalla.blit(aviso, (ANCHO // 2 - aviso.get_width() // 2, ALTO // 2 - 20))
            else:
                alto_carrusel = max(tam_carrusel + 50, tam_central + 30)
                panel_c = panel_cache("carrusel", ANCHO - 56, alto_carrusel, 14, PANEL, 6)
                pantalla.blit(panel_c, (28, area_top - 6))

                if modo_abecedario:
                    badge = fuente_pequena.render(
                        "BUSQUEDA POR ABECEDARIO · IZQ/DER = LETRA · BOTON VERDE = ABRIR",
                        True,
                        DORADO,
                    )
                    pantalla.blit(badge, (44, area_top - 2))
                elif filtro_letra_activa is not None:
                    badge = fuente_pequena.render(
                        f"FILTRO LETRA: [{filtro_letra_activa}]  (Pulsa BUSCAR para ver todos)",
                        True,
                        ACENTO,
                    )
                    pantalla.blit(badge, (44, area_top - 2))

                centro_x = ANCHO // 2
                y_carrusel = area_top + 12 + (alto_carrusel - tam_central) // 2 - 4
                total_items_carr = len(LETRAS_ABC) if modo_abecedario else len(albumes)
                idx_actual_carr = idx_letra_abc if modo_abecedario else idx_album
                max_offset = max(1, int((ANCHO // 2 - 40) // separacion_carrusel))
                offsets = list(range(-max_offset, max_offset + 1))

                dt_anim = ahora - t_anim_central
                if 0 <= dt_anim <= DUR_ANIM_CENTRAL:
                    progreso = dt_anim / DUR_ANIM_CENTRAL
                    escala_pop = 1.0 + 0.10 * (1.0 - ease_out_back(progreso))
                    grosor_extra = int(round(7 * (1.0 - ease_out_cubic(progreso))))
                    alpha_halo = int(140 * (1.0 - ease_out_cubic(progreso)))
                else:
                    escala_pop = 1.0
                    grosor_extra = 0
                    alpha_halo = 0

                for off in offsets:
                    idx_c = (idx_actual_carr + off) % total_items_carr
                    if total_items_carr == 1 and off != 0:
                        continue
                    if off == 0:
                        if modo_abecedario:
                            mini = obtener_tarjeta_abc(LETRAS_ABC[idx_c], True)
                        else:
                            asegurar_portadas_album(albumes[idx_c])
                            mini = albumes[idx_c]["portada_central"]
                        tam_dib = int(mini.get_width() * escala_pop)
                        mini_dib = (
                            pygame.transform.smoothscale(mini, (tam_dib, tam_dib))
                            if abs(escala_pop - 1.0) > 0.01
                            else mini
                        )
                        pos_x = int(centro_x - tam_dib // 2)
                        pos_y = int(area_top + 12 + (tam_central - tam_dib) // 2)
                        if pos_x < 34 or pos_x > ANCHO - 34 - tam_dib:
                            continue

                        if alpha_halo > 0:
                            margen_halo = 14
                            halo_sup = pygame.Surface(
                                (tam_dib + margen_halo * 2, tam_dib + margen_halo * 2),
                                pygame.SRCALPHA,
                            )
                            for k in range(6):
                                alpha_k = max(0, alpha_halo - k * 22)
                                if alpha_k <= 0:
                                    continue
                                pygame.draw.rect(
                                    halo_sup,
                                    (*DORADO, alpha_k),
                                    (
                                        margen_halo - k * 2,
                                        margen_halo - k * 2,
                                        tam_dib + k * 4,
                                        tam_dib + k * 4,
                                    ),
                                    border_radius=12 + k,
                                    width=2,
                                )
                            pantalla.blit(halo_sup, (pos_x - margen_halo, pos_y - margen_halo))

                        pantalla.blit(mini_dib, (pos_x, pos_y))
                        reflejo = pygame.transform.flip(mini_dib, False, True)
                        reflejo.set_alpha(80)
                        pantalla.blit(reflejo, (pos_x, pos_y + tam_dib + 2))
                        grad = pygame.Surface((tam_dib, tam_dib), pygame.SRCALPHA)
                        for yy in range(tam_dib):
                            a = int(200 * (yy / tam_dib))
                            pygame.draw.line(grad, (10, 12, 20, a), (0, yy), (tam_dib, yy))
                        pantalla.blit(grad, (pos_x, pos_y + tam_dib + 2))

                        grosor_base = 4 if pulso_disco > 0.2 else 3
                        grosor_actual = grosor_base + grosor_extra
                        pygame.draw.rect(
                            pantalla,
                            DORADO_OSCURO,
                            (pos_x - 6, pos_y - 6, tam_dib + 12, tam_dib + 12),
                            grosor_actual + 1,
                            border_radius=10,
                        )
                        pygame.draw.rect(
                            pantalla,
                            DORADO,
                            (pos_x - 4, pos_y - 4, tam_dib + 8, tam_dib + 8),
                            grosor_actual,
                            border_radius=10,
                        )
                    else:
                        if modo_abecedario:
                            mini = obtener_tarjeta_abc(LETRAS_ABC[idx_c], False)
                        else:
                            asegurar_portadas_album(albumes[idx_c])
                            mini = albumes[idx_c]["portada_mini"]
                        if abs(off) == 1:
                            dist = separacion_adyacente
                        else:
                            dist = separacion_adyacente + (abs(off) - 1) * separacion_carrusel
                        if off < 0:
                            dist = -dist
                        pos_x = int(centro_x + dist + desplazamiento_carrusel - tam_carrusel // 2)
                        if pos_x < 34 or pos_x > ANCHO - 34 - tam_carrusel:
                            continue
                        pos_y = int(y_carrusel + (tam_central - tam_carrusel) // 2)
                        pantalla.blit(mini, (pos_x, pos_y))
                        reflejo = pygame.transform.flip(mini, False, True)
                        reflejo.set_alpha(70)
                        pantalla.blit(reflejo, (pos_x, pos_y + tam_carrusel + 2))
                        grad = pygame.Surface((tam_carrusel, tam_carrusel), pygame.SRCALPHA)
                        for yy in range(tam_carrusel):
                            a = int(200 * (yy / tam_carrusel))
                            pygame.draw.line(grad, (10, 12, 20, a), (0, yy), (tam_carrusel, yy))
                        pantalla.blit(grad, (pos_x, pos_y + tam_carrusel + 2))

                y_zona = area_top + alto_carrusel + 12
                alto_zona = max(220, area_bot - y_zona)
                ancho_izq = max(320, tam_grande + 64)

                panel_izq = panel_cache("izq", ancho_izq, alto_zona, 14, PANEL, 6)
                pantalla.blit(panel_izq, (28, y_zona))
                if pulso_disco > 0.05:
                    pygame.draw.rect(pantalla, ACENTO, (28, y_zona, ancho_izq, alto_zona), 2, border_radius=14)

                x_der = 28 + ancho_izq + 14
                ancho_der = ANCHO - x_der - 28
                panel_der = panel_cache("der", ancho_der, alto_zona, 14, PANEL, 6)
                pantalla.blit(panel_der, (x_der, y_zona))

                if modo_abecedario:
                    letra_sel = LETRAS_ABC[idx_letra_abc]
                    coinc = [a for a in albumes_todos if a.get("letra") == letra_sel]
                    tarjeta_g = pygame.transform.smoothscale(
                        obtener_tarjeta_abc(letra_sel, True), (tam_grande, tam_grande)
                    )
                    x_portada = 28 + (ancho_izq - tam_grande) // 2
                    y_portada = y_zona + 16
                    pantalla.blit(tarjeta_g, (x_portada, y_portada))
                    y_meta = y_portada + tam_grande + 12
                    t_nombre = fuente_sub.render(f"LETRA: {letra_sel}", True, DORADO)
                    dibujar_texto_sombra(pantalla, t_nombre, 44, y_meta)
                    t_sub = fuente_info.render(f"Discos con {letra_sel}: {len(coinc)}", True, TEXTO_SEC)
                    pantalla.blit(t_sub, (44, y_meta + t_nombre.get_height() + 6))

                    t_cab = fuente_sub.render(
                        f"ARTISTAS / DISCOS CON '{letra_sel}' (Pulsa BOTON VERDE)",
                        True,
                        ACENTO,
                    )
                    dibujar_texto_sombra(pantalla, t_cab, x_der + 22, y_zona + 14)
                    paso_fila = max(32, int(fuente_lista.get_height() * 1.28))
                    y_lista_ini = y_zona + 16 + t_cab.get_height() + 10
                    max_vis = max(4, (y_zona + alto_zona - 14 - y_lista_ini) // paso_fila)
                    y_pos = y_lista_ini
                    if not coinc:
                        pantalla.blit(
                            fuente_lista.render("Sin artistas en esta letra", True, TEXTO_SEC),
                            (x_der + 28, y_pos),
                        )
                    else:
                        for i, a in enumerate(coinc[:max_vis]):
                            cant = len(a["canciones"])
                            txt = fuente_lista.render(f"{i + 1:02d}. {a['nombre'][:46]} ({cant})", True, TEXTO)
                            pantalla.blit(txt, (x_der + 28, y_pos))
                            y_pos += paso_fila
                else:
                    alb = albumes[idx_album]
                    asegurar_portadas_album(alb)
                    x_portada = 28 + (ancho_izq - tam_grande) // 2
                    y_portada = y_zona + 16
                    sombra_port = pygame.Surface((tam_grande + 8, tam_grande + 8), pygame.SRCALPHA)
                    pygame.draw.rect(sombra_port, (0, 0, 0, 120), (0, 0, tam_grande + 8, tam_grande + 8), border_radius=8)
                    pantalla.blit(sombra_port, (x_portada + 4, y_portada + 4))
                    pantalla.blit(alb["portada"], (x_portada, y_portada))

                    y_meta = y_portada + tam_grande + 12
                    t_nombre = fuente_sub.render(alb["nombre"][:26], True, TEXTO)
                    dibujar_texto_sombra(pantalla, t_nombre, 44, y_meta)
                    t_sub = fuente_info.render(f"Discos: {idx_album + 1} / {len(albumes)}", True, TEXTO_SEC)
                    pantalla.blit(t_sub, (44, y_meta + t_nombre.get_height() + 6))

                    costo_c = max(1, int(config.get("creditos_por_cancion", 1)))
                    t_cab = fuente_sub.render(f"CANCIONES DISPONIBLES ({costo_c} cred/rola)", True, ACENTO)
                    dibujar_texto_sombra(pantalla, t_cab, x_der + 22, y_zona + 14)

                    canciones = alb["canciones"]
                    paso_fila = max(32, int(fuente_lista.get_height() * 1.28))
                    y_lista_ini = y_zona + 16 + t_cab.get_height() + 10
                    max_vis = max(4, (y_zona + alto_zona - 14 - y_lista_ini) // paso_fila)

                    inicio = max(0, idx_cancion - max_vis // 2)
                    fin = min(len(canciones), inicio + max_vis)
                    y_pos = y_lista_ini

                    if len(canciones) > max_vis:
                        bx = x_der + ancho_der - 14
                        by0 = y_lista_ini
                        total_h = max_vis * paso_fila
                        pygame.draw.rect(pantalla, PANEL_ALT, (bx, by0, 5, total_h), border_radius=3)
                        prop_ini = inicio / max(1, len(canciones))
                        prop_len = max_vis / max(1, len(canciones))
                        ry = by0 + int(total_h * prop_ini)
                        rh = max(8, int(total_h * prop_len))
                        pygame.draw.rect(pantalla, ACENTO, (bx, ry, 5, rh), border_radius=3)

                    for i in range(inicio, fin):
                        nombre_t = os.path.splitext(os.path.basename(canciones[i]))[0]
                        sel = (i == idx_cancion)
                        if sel:
                            off_s = int(8 * pulso_cancion)
                            pygame.draw.rect(
                                pantalla,
                                PANEL_ALT,
                                (x_der + 16, y_pos - 3, ancho_der - 40, paso_fila - 4),
                                border_radius=8,
                            )
                            pygame.draw.rect(
                                pantalla,
                                ACENTO_SUAVE,
                                (x_der + 16, y_pos - 3, ancho_der - 40, paso_fila - 4),
                                1,
                                border_radius=8,
                            )
                            lado = max(14, int(fuente_lista.get_height() * 0.56))
                            xc = x_der + 26 + off_s
                            yc = y_pos + (fuente_lista.get_height() - lado) // 2
                            pygame.draw.rect(pantalla, VERDE, (xc, yc, lado, lado), border_radius=3)
                            txt = fuente_lista.render(f"{i + 1:02d}. {nombre_t[:60]}", True, TEXTO)
                            pantalla.blit(txt, (xc + lado + 10, y_pos))
                        else:
                            txt = fuente_lista.render(f"{i + 1:02d}. {nombre_t[:62]}", True, TEXTO_SEC)
                            pantalla.blit(txt, (x_der + 28, y_pos))
                        y_pos += paso_fila

            if pidiendo_pin:
                velo = pygame.Surface((ANCHO, ALTO), pygame.SRCALPHA)
                velo.fill((0, 0, 0, 180))
                pantalla.blit(velo, (0, 0))
                bw_p, bh_p = 540, 260
                bx_p, by_p = (ANCHO - bw_p) // 2, (ALTO - bh_p) // 2
                pantalla.blit(crear_panel_sombra(bw_p, bh_p, 16, PANEL, (0, 0, 0, 120), 8), (bx_p, by_p))
                pygame.draw.rect(pantalla, DORADO, (bx_p, by_p, bw_p, bh_p), 2, border_radius=16)

                t_p1 = fuente_sub.render("PIN DE PROGRAMACION TECNOPLAY", True, DORADO)
                pantalla.blit(t_p1, (bx_p + bw_p // 2 - t_p1.get_width() // 2, by_p + 22))
                t_p2 = fuente_info.render("Arr/Abj = Digito · Izq/Der = Pos · Verde = Entrar", True, TEXTO_SEC)
                pantalla.blit(t_p2, (bx_p + bw_p // 2 - t_p2.get_width() // 2, by_p + 58))

                for d_i in range(4):
                    cx_d = bx_p + 120 + d_i * 80
                    cy_d = by_p + 105
                    rect_d = pygame.Rect(cx_d, cy_d, 60, 74)
                    pygame.draw.rect(pantalla, PANEL_HL if d_i == pin_cursor else PANEL_ALT, rect_d, border_radius=10)
                    pygame.draw.rect(pantalla, DORADO if d_i == pin_cursor else ACENTO_SUAVE, rect_d, 2, border_radius=10)
                    t_dig = fuente_titulo.render(pin_ingresado[d_i], True, TEXTO)
                    pantalla.blit(t_dig, (rect_d.centerx - t_dig.get_width() // 2, rect_d.centery - t_dig.get_height() // 2))

        else:
            ancho_izq_cfg = int((ANCHO - 70) * 0.62)
            x_der_cfg = 28 + ancho_izq_cfg + 14
            ancho_der_cfg = ANCHO - x_der_cfg - 28
            alto_cfg = area_bot - area_top

            panel_cfg = panel_cache("cfg_izq", ancho_izq_cfg, alto_cfg, 14, PANEL, 6)
            pantalla.blit(panel_cfg, (28, area_top))
            t_cfg = fuente_sub.render(f"PROGRAMACION Y MANTENIMIENTO ({VERSION_APP})", True, ACENTO)
            dibujar_texto_sombra(pantalla, t_cfg, 50, area_top + 12)

            titulo_display = config["nombre_rockola"] + ("_" if editando_titulo else "")
            ruta_raw_disp = str(config.get("ruta_musica") or "").strip()
            if editando_ruta_musica:
                ruta_display = (ruta_raw_disp + "_")[-50:]
            else:
                ruta_display = (ruta_raw_disp or RUTA_MUSICA_DEFAULT)[-46:]
            pin_disp = str(config.get("pin_codigo") or "1234") + ("_" if editando_pin else "")

            planos = [
                (0, f"Nombre superior: {titulo_display}"),
                (1, f"Carpeta / Drive musica: {ruta_display}"),
                (2, f"Reescanear todo ({len(albumes_todos)} discos)"),
                (3, f"Volumen actual: {int(config.get('volumen_porcentaje', 85))}%"),
                (4, f"Limite volumen maximo: {int(config.get('volumen_maximo', 100))}%"),
                (5, f"Creditos que cuesta 1 cancion: {config.get('creditos_por_cancion', 1)}"),
                (6, f"Creditos que da 1 moneda: {config.get('creditos_por_moneda', 1)}"),
                (7, f"Pulsos por cada moneda: {config['pulsos_monedero_por_credito']}"),
                (8, f"Cancion aleatoria gratis: {'SI' if config['random_gratis_activo'] else 'NO'}"),
                (9, f"Intervalo cancion aleatoria: {config['random_gratis_minutos']} min"),
                (10, f"Solo aleatoria si esta libre: {'SI' if config['solo_random_si_esta_libre'] else 'NO'}"),
                (11, f"Puerto COM Arduino: {config['puerto_com']}"),
                (12, "Reescanear puertos COM disponibles"),
                (13, f"Tamano letrero superior: {config.get('escala_letrero_sup', 1.0):.1f}x"),
                (14, f"Tamano firma inferior: {config.get('escala_firma_inf', 1.0):.1f}x"),
                (15, f"Proteccion con PIN al entrar: {'SI' if config.get('pin_activo') else 'NO'}"),
                (16, f"Codigo PIN (4 digitos): {pin_disp}"),
                (17, "GUARDAR Y REINICIAR CONTADOR DE CORTE A 0"),
                (18, "VACIAR COLA DE REPRODUCCION"),
                (19, "ABRIR EXPLORER (MANTENIMIENTO)"),
                (20, "CERRAR PROGRAMA ROCKOLA"),
            ]
            seccion_de = {
                0: "IDENTIDAD",
                1: "BIBLIOTECA MUSICAL",
                2: "BIBLIOTECA MUSICAL",
                3: "AUDIO Y PROTECCION",
                4: "AUDIO Y PROTECCION",
                5: "TARIFAS Y CREDITOS",
                6: "TARIFAS Y CREDITOS",
                7: "TARIFAS Y CREDITOS",
                8: "RANDOM",
                9: "RANDOM",
                10: "RANDOM",
                11: "HARDWARE ARDUINO",
                12: "HARDWARE ARDUINO",
                13: "APARIENCIA",
                14: "APARIENCIA",
                15: "SEGURIDAD Y CORTE",
                16: "SEGURIDAD Y CORTE",
                17: "SEGURIDAD Y CORTE",
                18: "MANTENIMIENTO",
                19: "MANTENIMIENTO",
                20: "MANTENIMIENTO",
            }

            paso_base = max(26, int(fuente_lista.get_height() * 1.28))
            alto_tit_sec = int(fuente_pequena.get_height() * 1.1) + 7
            filas = []
            y_local = 0
            ultima_sec = None
            for idx_o, texto_o in planos:
                sec = seccion_de[idx_o]
                if sec != ultima_sec:
                    filas.append((None, sec, "sec", y_local))
                    y_local += alto_tit_sec
                    ultima_sec = sec
                filas.append((idx_o, texto_o, "opt", y_local))
                y_local += paso_base
            alto_total = y_local

            y_ini_lista = area_top + 48
            alto_visible = area_bot - y_ini_lista - 12
            necesita_scroll = alto_total > alto_visible
            scroll_off = 0
            if necesita_scroll:
                y_sel_local = 0
                for f_idx, f_txt, f_tipo, f_y in filas:
                    if f_tipo == "opt" and f_idx == idx_menu:
                        y_sel_local = f_y
                        break
                scroll_off = max(0, min(alto_total - alto_visible, y_sel_local - alto_visible // 2))

            pantalla.set_clip(pygame.Rect(28, y_ini_lista - 4, ancho_izq_cfg - 20, alto_visible + 8))
            for f_idx, f_txt, f_tipo, f_y in filas:
                y_dib = y_ini_lista + f_y - scroll_off
                if y_dib < y_ini_lista - paso_base or y_dib > y_ini_lista + alto_visible + paso_base:
                    continue
                if f_tipo == "sec":
                    t_sec = fuente_pequena.render(f_txt, True, ACENTO_SUAVE)
                    pantalla.blit(t_sec, (50, y_dib))
                    pygame.draw.line(
                        pantalla,
                        PANEL_HL,
                        (46, y_dib + t_sec.get_height() + 2),
                        (ancho_izq_cfg - 18, y_dib + t_sec.get_height() + 2),
                        1,
                    )
                else:
                    activo = (f_idx == idx_menu)
                    if activo:
                        pygame.draw.rect(
                            pantalla,
                            PANEL_ALT,
                            (46, y_dib - 2, ancho_izq_cfg - 36, paso_base - 4),
                            border_radius=8,
                        )
                        pygame.draw.rect(
                            pantalla,
                            ACENTO_SUAVE,
                            (46, y_dib - 2, ancho_izq_cfg - 36, paso_base - 4),
                            1,
                            border_radius=8,
                        )
                    if f_idx in (17, 20):
                        color_o = ROJO
                    elif f_idx in (2, 12, 19):
                        color_o = VERDE
                    else:
                        color_o = DORADO if activo else TEXTO
                    pref = "> " if activo else "  "
                    pantalla.blit(fuente_lista.render(f"{pref}{f_txt[:66]}", True, color_o), (58, y_dib))
            pantalla.set_clip(None)

            if necesita_scroll:
                bx = 28 + ancho_izq_cfg - 14
                by0 = y_ini_lista
                total_h = alto_visible
                pygame.draw.rect(pantalla, PANEL_ALT, (bx, by0, 6, total_h), border_radius=3)
                prop_ini = scroll_off / max(1, alto_total)
                prop_len = alto_visible / max(1, alto_total)
                ry = by0 + int(total_h * prop_ini)
                rh = max(16, int(total_h * prop_len))
                pygame.draw.rect(pantalla, ACENTO, (bx, ry, 6, rh), border_radius=3)

            panel_aud = panel_cache("cfg_der", ancho_der_cfg, alto_cfg, 14, PANEL, 6)
            pantalla.blit(panel_aud, (x_der_cfg, area_top))
            t_aud = fuente_sub.render("DIAGNOSTICO Y CORTE DE CAJA", True, VERDE)
            dibujar_texto_sombra(pantalla, t_aud, x_der_cfg + 22, area_top + 12)

            ultimo_h = historial_cortes[0] if historial_cortes else None
            txt_hist = (
                f"{ultimo_h['fecha']} ({ultimo_h['creditos_total']} cred)"
                if ultimo_h
                else "Sin cortes guardados"
            )
            estado_ard = "CONECTADO" if arduino.conectado else "DESCONECTADO"

            lineas_aud = [
                f"Creditos en corte actual: {estado['creditos_corte_actual']}",
                f"  - Por Monedero: {estado['creditos_desde_monedero_corte']}",
                f"  - Por RockoPay MX: {estado.get('creditos_desde_codi_corte', 0)}",
                f"Ultimo corte: {txt_hist}",
                "",
                f"Arduino ({config['puerto_com']}): {estado_ard}",
                f"Ultimo serial: {arduino.ultimo_evento_txt[:26]}",
                f"Puertos detectados: {', '.join(puertos_disp)[:24]}",
                "",
                "Pines Arduino Uno:",
                "  D8: Monedero | D9: BUSCAR",
                "  D10: CONFIG | D11: ADELANTAR",
                "  D12: VOL+ | D13: VOL-",
            ]
            y_a = area_top + 50
            for l in lineas_aud:
                c = TEXTO if l else TEXTO_SEC
                pantalla.blit(fuente_info.render(l, True, c), (x_der_cfg + 22, y_a))
                y_a += max(22, int(fuente_info.get_height() * 1.24))

        y_inf = ALTO - alto_barra_inf
        barra_inf = panel_cache("inf", ANCHO, alto_barra_inf, radio=0, color=PANEL, sombra=4)
        pantalla.blit(barra_inf, (0, y_inf))
        pygame.draw.line(pantalla, ACENTO_SUAVE, (0, y_inf), (ANCHO, y_inf))

        y_son = y_inf + 8
        if sonando_album_idx is not None and sonando_album_idx < len(albumes):
            tam_mini_son = max(36, int(fuente_sonando.get_height() * 1.05))
            mini = albumes[sonando_album_idx]["portada_mini"]
            mini_esc = pygame.transform.smoothscale(mini, (tam_mini_son, tam_mini_son))
            t_son_tmp = fuente_sonando.render(f"SONANDO: {sonando_info[:76]}", True, ACENTO)
            ancho_bloque_son = tam_mini_son + 10 + t_son_tmp.get_width()
            x_bloque_son = max(28, (ANCHO - ancho_bloque_son) // 2)
            sombra_mini = pygame.Surface((tam_mini_son + 4, tam_mini_son + 4), pygame.SRCALPHA)
            pygame.draw.rect(sombra_mini, (0, 0, 0, 130), (0, 0, tam_mini_son + 4, tam_mini_son + 4), border_radius=5)
            pantalla.blit(sombra_mini, (x_bloque_son + 2, y_son + 2))
            pantalla.blit(mini_esc, (x_bloque_son, y_son))
            if pygame.mixer.music.get_busy():
                pulso = 0.5 + 0.5 * math.sin(ahora * 4.0)
                pygame.draw.rect(
                    pantalla,
                    mezclar(PANEL, ACENTO, pulso),
                    (x_bloque_son - 2, y_son - 2, tam_mini_son + 4, tam_mini_son + 4),
                    2,
                    border_radius=5,
                )
            x_son_txt = x_bloque_son + tam_mini_son + 10
            y_son_txt = y_son + max(0, (tam_mini_son - t_son_tmp.get_height()) // 2)
            dibujar_texto_sombra(pantalla, t_son_tmp, x_son_txt, y_son_txt)
            fila_actual_y = y_son + max(tam_mini_son, t_son_tmp.get_height()) + 6
        else:
            t_son = fuente_sonando.render(f"SONANDO: {sonando_info[:82]}", True, ACENTO)
            x_son_txt = max(28, (ANCHO - t_son.get_width()) // 2)
            dibujar_texto_sombra(pantalla, t_son, x_son_txt, y_son)
            fila_actual_y = y_son + t_son.get_height() + 6

        if duracion_actual > 0 and pygame.mixer.music.get_busy():
            pos_ms = pygame.mixer.music.get_pos()
            if pos_ms > 0:
                frac = min(1.0, (pos_ms / 1000.0) / duracion_actual)
                bw = max(220, int(ANCHO * 0.34))
                bx = (ANCHO - bw) // 2
                by = fila_actual_y
                bh = 6
                pygame.draw.rect(pantalla, PANEL_ALT, (bx, by, bw, bh), border_radius=3)
                pygame.draw.rect(pantalla, ACENTO, (bx, by, int(bw * frac), bh), border_radius=3)
                seg = int(pos_ms / 1000)
                tot = int(duracion_actual)
                t_txt = f"{seg // 60:02d}:{seg % 60:02d} / {tot // 60:02d}:{tot % 60:02d}"
                txt_t = fuente_info.render(t_txt, True, TEXTO_SEC)
                pantalla.blit(txt_t, (bx + bw + 12, by + bh // 2 - txt_t.get_height() // 2))
                fila_actual_y += bh + 8

        limite_izq = ANCHO - 340
        rect_cola = pygame.Rect(28, fila_actual_y, max(160, limite_izq - 28), fuente_info.get_height() + 4)
        cola_items = []
        for idx_q, x in enumerate(cola_reproduccion[:4], start=1):
            tag_q = " [ADEL]" if x[4] else (" [GRATIS]" if x[3] else "")
            cola_items.append(f"{idx_q}.{x[0]}{tag_q}")
        cola_str = "COLA: " + (" | ".join(cola_items) if cola_items else "Vacia")
        pantalla.set_clip(rect_cola)
        pantalla.blit(fuente_info.render(cola_str, True, TEXTO_SEC), (rect_cola.x, rect_cola.y))
        pantalla.set_clip(None)
        fila_actual_y = rect_cola.bottom + 4

        if ahora < tiempo_mensaje and mensaje_flash:
            rect_av = pygame.Rect(28, fila_actual_y, max(160, limite_izq - 28), fuente_info.get_height() + 4)
            pantalla.set_clip(rect_av)
            pantalla.blit(fuente_info.render(f"AVISO: {mensaje_flash}", True, DORADO), (rect_av.x, rect_av.y))
            pantalla.set_clip(None)

        escala_firma = float(config.get("escala_firma_inf", 1.0))
        surf_firma, surf_firma_sombra = obtener_surf_firma(escala_firma)
        mx = int(config.get("margen_firma_x", 28))
        my = int(config.get("margen_firma_y", 16))
        xf = ANCHO - surf_firma.get_width() - mx
        yf = ALTO - surf_firma.get_height() - my
        pantalla.blit(surf_firma_sombra, (xf + 2, yf + 2))
        pantalla.blit(surf_firma, (xf, yf))

        # Recuadro QR RockoPay MX dibujado encima de la rockola con ajuste por VOL+ / VOL-
        if qr_overlay_activo:
            velo_qr = pygame.Surface((ANCHO, ALTO), pygame.SRCALPHA)
            velo_qr.fill((0, 0, 0, 155))
            pantalla.blit(velo_qr, (0, 0))

            bw_q = min(560, ANCHO - 70)
            bh_q = min(490, ALTO - 90)
            bx_q = (ANCHO - bw_q) // 2
            by_q = (ALTO - bh_q) // 2

            pantalla.blit(crear_panel_sombra(bw_q, bh_q, 18, PANEL, (0, 0, 0, 140), 8), (bx_q, by_q))
            pygame.draw.rect(pantalla, ACENTO, (bx_q, by_q, bw_q, bh_q), 3, border_radius=18)

            t_q1 = fuente_sub.render("COBRO QR CODI / PEY", True, ACENTO)
            pantalla.blit(t_q1, (bx_q + bw_q // 2 - t_q1.get_width() // 2, by_q + 14))

            monto_str = formatear_monto_mxn(qr_overlay_cobro.get("amount", MONTO_PAQUETE_CODI))
            cred_q = qr_overlay_cobro.get("creditos", CREDITOS_PAQUETE_CODI)
            t_q2 = fuente_info.render(f"${monto_str} MXN = {cred_q} CREDITOS", True, VERDE)
            pantalla.blit(t_q2, (bx_q + bw_q // 2 - t_q2.get_width() // 2, by_q + 44))

            if qr_overlay_surf is not None:
                qx = bx_q + bw_q // 2 - qr_overlay_surf.get_width() // 2
                qy = by_q + 72
                pygame.draw.rect(
                    pantalla,
                    ACENTO_SUAVE,
                    (qx - 4, qy - 4, qr_overlay_surf.get_width() + 8, qr_overlay_surf.get_height() + 8),
                    2,
                    border_radius=8,
                )
                pantalla.blit(qr_overlay_surf, (qx, qy))
                y_qr_pie = qy + qr_overlay_surf.get_height() + 10
            else:
                y_qr_pie = by_q + 290

            es_pagado = qr_overlay_estado_txt.startswith("PAGADO")
            t_q3 = fuente_info.render(f"Estado: {qr_overlay_estado_txt}", True, VERDE if es_pagado else DORADO)
            pantalla.blit(t_q3, (bx_q + bw_q // 2 - t_q3.get_width() // 2, y_qr_pie))

            ref_q = str(qr_overlay_cobro.get("numRef") or "")
            id_q = str(qr_overlay_cobro.get("id") or "")
            t_q4 = fuente_pequena.render(f"ID: {id_q} | Ref: {ref_q}", True, TEXTO_SEC)
            pantalla.blit(t_q4, (bx_q + bw_q // 2 - t_q4.get_width() // 2, y_qr_pie + 22))

            t_q5_l1 = fuente_pequena.render(
                "VOL+ sube creditos · VOL- baja creditos (actualiza QR)",
                True,
                DORADO,
            )
            t_q5_l2 = fuente_pequena.render(
                "Enter = Simular pago · Q / ESC = Cerrar",
                True,
                ACENTO_SUAVE,
            )
            y_l2 = by_q + bh_q - t_q5_l2.get_height() - 12
            y_l1 = y_l2 - t_q5_l1.get_height() - 4
            pantalla.blit(t_q5_l1, (bx_q + bw_q // 2 - t_q5_l1.get_width() // 2, y_l1))
            pantalla.blit(t_q5_l2, (bx_q + bw_q // 2 - t_q5_l2.get_width() // 2, y_l2))

        pygame.display.flip()

    arduino.cerrar()
    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log_error("EXCEPCION GLOBAL:\n" + traceback.format_exc())
        try:
            pygame.quit()
        except Exception:
            pass
        sys.exit(1)

