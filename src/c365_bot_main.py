#!/usr/bin/env python3
"""
c365_bot_main.py — Bot público de Contenido365 para Telegram.

Comandos:
  /start      - Bienvenida e instrucciones
  /menu       - Navegar contenido por especialidad
  /dia <N>    - Ir al día específico
  /buscar <t> - Buscar en todo el contenido
  /diagnostico- Iniciar examen diagnóstico
  /perfil     - Ver progreso y resultados
  /hoy        - Contenido del día actual

Requiere: python-telegram-bot, httpx
"""

import json
import logging
import os
import re
import sqlite3
import sys
import time
import html as _html
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Any

try:
    from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
    from telegram.ext import (
        Application, CommandHandler, CallbackQueryHandler,
        MessageHandler, filters, ContextTypes,
    )
    from telegram.constants import ParseMode
    TELEGRAM_AVAILABLE = True
except ImportError:
    TELEGRAM_AVAILABLE = False

# ─── Configuración ───────────────────────────────────────────────────
TOKEN = "8849592681:AAHbAjClhoMv5HjFHYt1jhyycig6asd2aik"
CONTENIDO_DIR = Path.home() / "Documents" / "misdocs" / "contenido_365"
DB_PATH = Path.home() / ".hermes" / "scripts" / "c365_bot.db"

# Especialidades ordenadas
ESPECIALIDADES = [
    "Medicina Interna", "Cirugía General", "Pediatría",
    "Ginecología y Obstetricia", "Dermatología", "Oftalmología",
    "Ortopedia", "Otorrinolaringología", "Psiquiatría", "Urología",
]

# ─── Logging ─────────────────────────────────────────────────────────
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("c365_bot")

# ═══════════════════════════════════════════════════════════════════════
# BASE DE DATOS
# ═══════════════════════════════════════════════════════════════════════

def init_db():
    """Inicializa la base de datos SQLite."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    c = conn.cursor()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS usuarios (
            user_id INTEGER PRIMARY KEY,
            nombre TEXT,
            created_at REAL,
            last_active REAL,
            notificaciones INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS examenes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            fecha REAL,
            tipo TEXT,
            total_preguntas INTEGER,
            aciertos INTEGER,
            resultado TEXT
        );
        CREATE TABLE IF NOT EXISTS progreso (
            user_id INTEGER,
            especialidad TEXT,
            ultimo_dia INTEGER,
            PRIMARY KEY (user_id, especialidad)
        );
        CREATE TABLE IF NOT EXISTS comentarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            nombre TEXT,
            username TEXT,
            texto TEXT,
            fecha REAL,
            leido INTEGER DEFAULT 0
        );
    """)
    # Migración: agregar columna notificaciones si no existe
    try:
        conn.execute("ALTER TABLE usuarios ADD COLUMN notificaciones INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass  # Ya existe
    conn.commit()
    conn.commit()
    return conn

def get_db():
    return sqlite3.connect(str(DB_PATH))

def registrar_usuario(user_id: int, nombre: str):
    conn = get_db()
    now = time.time()
    conn.execute(
        "INSERT OR REPLACE INTO usuarios (user_id, nombre, created_at, last_active) "
        "VALUES (?, ?, COALESCE((SELECT created_at FROM usuarios WHERE user_id=?), ?), ?)",
        (user_id, nombre, user_id, now, now),
    )
    conn.commit()
    conn.close()

def guardar_examen(user_id: int, tipo: str, total: int, aciertos: int, resultado: dict):
    conn = get_db()
    conn.execute(
        "INSERT INTO examenes (user_id, fecha, tipo, total_preguntas, aciertos, resultado) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, time.time(), tipo, total, aciertos, json.dumps(resultado)),
    )
    conn.commit()
    conn.close()

def obtener_ultimo_examen(user_id: int) -> Optional[dict]:
    conn = get_db()
    c = conn.execute(
        "SELECT fecha, tipo, total_preguntas, aciertos, resultado FROM examenes "
        "WHERE user_id=? ORDER BY fecha DESC LIMIT 1", (user_id,)
    )
    row = c.fetchone()
    conn.close()
    if row:
        return {
            "fecha": row[0], "tipo": row[1],
            "total": row[2], "aciertos": row[3],
            "resultado": json.loads(row[4]),
        }
    return None

def guardar_comentario(user_id: int, nombre: str, username: str, texto: str):
    conn = get_db()
    conn.execute(
        "INSERT INTO comentarios (user_id, nombre, username, texto, fecha) VALUES (?, ?, ?, ?, ?)",
        (user_id, nombre, username, texto, time.time()),
    )
    conn.commit()
    conn.close()

def comentarios_no_leidos() -> list[dict]:
    conn = get_db()
    c = conn.execute(
        "SELECT id, user_id, nombre, username, texto, fecha FROM comentarios WHERE leido=0 ORDER BY fecha ASC"
    )
    rows = c.fetchall()
    conn.close()
    return [
        {"id": r[0], "user_id": r[1], "nombre": r[2], "username": r[3], "texto": r[4], "fecha": r[5]}
        for r in rows
    ]

def marcar_comentarios_leidos():
    conn = get_db()
    conn.execute("UPDATE comentarios SET leido=1 WHERE leido=0")
    conn.commit()
    conn.close()

# ─── Notificaciones ─────────────────────────────────────────────

def toggle_notificaciones(user_id: int) -> bool:
    """Activa/desactiva y devuelve el nuevo estado."""
    conn = get_db()
    c = conn.execute("SELECT notificaciones FROM usuarios WHERE user_id=?", (user_id,))
    row = c.fetchone()
    if row:
        nuevo = 0 if row[0] else 1
        conn.execute("UPDATE usuarios SET notificaciones=? WHERE user_id=?", (nuevo, user_id))
    else:
        nuevo = 1
        conn.execute("INSERT INTO usuarios (user_id, notificaciones) VALUES (?, ?)", (user_id, nuevo))
    conn.commit()
    conn.close()
    return bool(nuevo)

def usuarios_con_notificaciones() -> list[int]:
    conn = get_db()
    c = conn.execute("SELECT user_id FROM usuarios WHERE notificaciones=1")
    rows = [r[0] for r in c.fetchall()]
    conn.close()
    return rows

# ═══════════════════════════════════════════════════════════════════════
# NAVEGACIÓN DEL CONTENIDO (basada en índice precargado)
# ═══════════════════════════════════════════════════════════════════════

# Índice global cargado al inicio
_INDICE: dict[str, Any] = {}
_CACHE_CONTENIDOS: dict[str, str] = {}

# ─── Envío seguro con MARKDOWN ──────────────────────────────────────

async def responder_seguro(target, texto: str, reply_markup=None):
    """Envía texto con MARKDOWN, y si falla por entidades mal formadas,
    lo reenvía como texto plano."""
    kwargs = dict(parse_mode=ParseMode.MARKDOWN)
    if reply_markup:
        kwargs["reply_markup"] = reply_markup
    try:
        if hasattr(target, "edit_message_text"):
            await target.edit_message_text(texto, **kwargs)
        elif hasattr(target, "message") and hasattr(target.message, "reply_text"):
            await target.message.reply_text(texto, **kwargs)
        else:
            await target.reply_text(texto, **kwargs)
    except Exception as e:
        err_str = str(e)
        if "Can't parse entities" in err_str or "can't find end of entity" in err_str:
            # Limpiar markdown problemático y reintentar sin parse_mode
            texto_plano = re.sub(r"[_*~`]", "", texto)
            texto_plano = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", texto_plano)
            texto_plano = re.sub(r"^#+\s*", "", texto_plano, flags=re.MULTILINE)
            kwargs.pop("parse_mode")
            if hasattr(target, "edit_message_text"):
                await target.edit_message_text(texto_plano, **kwargs)
            elif hasattr(target, "message") and hasattr(target.message, "reply_text"):
                await target.message.reply_text(texto_plano, **kwargs)
            else:
                await target.reply_text(texto_plano, **kwargs)
        else:
            raise  # Otro tipo de error, relanzar

def cargar_indice():
    global _INDICE, _CACHE_CONTENIDOS
    idx_path = CONTENIDO_DIR / ".indice.json"
    if not idx_path.exists():
        logger.error("Índice no encontrado. Ejecuta primero la construcción del índice.")
        return False
    try:
        with open(idx_path, encoding="utf-8") as f:
            _INDICE = json.load(f)
        _CACHE_CONTENIDOS = _INDICE.get("cache", {})
        logger.info(
            "Índice cargado: %d especialidades, %d archivos, %d en caché",
            len(_INDICE.get("especialidades", {})),
            _INDICE.get("total_archivos", 0),
            len(_CACHE_CONTENIDOS),
        )
        return True
    except Exception as e:
        logger.error("Error cargando índice: %s", e)
        return False

def listar_dias(especialidad: str) -> list[dict]:
    """Devuelve lista de {dia, titulo} desde el índice."""
    return _INDICE.get("especialidades", {}).get(especialidad, [])

def leer_dia(especialidad: str, dia: int) -> Optional[str]:
    """Lee contenido del día desde caché o disco."""
    clave = f"{especialidad}:{dia}"
    # 1. Intentar caché en memoria
    if clave in _CACHE_CONTENIDOS:
        return _CACHE_CONTENIDOS[clave]
    # 2. Buscar en disco usando la ruta del índice
    entries = _INDICE.get("por_dia", {}).get(dia, [])
    for entry in entries:
        if entry["esp"] == especialidad:
            try:
                texto = Path(entry["path"]).read_text(encoding="utf-8")
                texto = re.sub(r"^\*\*Especialidad:\*\*.*\n", "", texto, flags=re.MULTILINE)
                texto = re.sub(r"^\*\*Día:\*\*.*\n", "", texto, flags=re.MULTILINE)
                texto = re.sub(r"^---\n", "", texto, flags=re.MULTILINE)
                # Guardar en caché para próxima vez
                _CACHE_CONTENIDOS[clave] = texto
                return texto.strip()
            except Exception as e:
                logger.warning("Error leyendo %s: %s", entry["path"], e)
                return None
    return None

def extraer_secciones(contenido: str) -> list[dict]:
    """Extrae secciones (##) del contenido."""
    secciones = []
    for m in re.finditer(r"^##\s+(.+)$", contenido, re.MULTILINE):
        secciones.append({"titulo": m.group(1).strip(), "pos": m.start()})
    return secciones

def extraer_seccion(contenido: str, idx: int) -> Optional[str]:
    """Extrae una sección específica por índice."""
    secciones = list(re.finditer(r"^##\s+(.+)$", contenido, re.MULTILINE))
    if idx >= len(secciones):
        return None
    inicio = secciones[idx].end()
    fin = secciones[idx + 1].start() if idx + 1 < len(secciones) else len(contenido)
    titulo = secciones[idx].group(1).strip()
    texto = contenido[inicio:fin].strip()
    # Limpiar caracteres especiales de Markdown que rompen Telegram
    texto = re.sub(r"[_*\[\]()~`>#+\-=|{}.!]", "", texto)
    if len(texto) > 3800:
        texto = texto[:3777] + "..."
    return f"📌 *{titulo}*\n\n{texto}"

def buscar_contenido(termino: str, limite: int = 8) -> list[dict]:
    """Busca en el índice (títulos) y contenido precargado. Sin escanear disco."""
    termino_lower = termino.lower()
    resultados = []

    # 1. Buscar en títulos (más rápido)
    for esp, dias in _INDICE.get("especialidades", {}).items():
        for d in dias:
            if termino_lower in d["titulo"].lower():
                resultados.append({
                    "especialidad": esp,
                    "dia": d["dia"],
                    "titulo": d["titulo"],
                    "snippet": d["titulo"][:150],
                })
                if len(resultados) >= limite:
                    return resultados

    # 2. Buscar en contenido cacheados (días 1-30)
    if len(resultados) < limite:
        for clave, texto in _CACHE_CONTENIDOS.items():
            if termino_lower in texto.lower():
                esp, dia_str = clave.split(":")
                dia = int(dia_str)
                # Extraer snippet de la primera línea con match
                for linea in texto.split("\n"):
                    if termino_lower in linea.lower():
                        resultados.append({
                            "especialidad": esp,
                            "dia": dia,
                            "titulo": _INDICE.get("por_dia", {}).get(dia, [{}])[0].get("titulo", ""),
                            "snippet": linea.strip()[:150],
                        })
                        break
                if len(resultados) >= limite:
                    return resultados

    # 3. Solo si no hay suficientes resultados, escanear disco
    if len(resultados) < limite:
        from concurrent.futures import ThreadPoolExecutor
        def escanear_archivo(entry):
            if len(resultados) >= limite:
                return []
            try:
                texto = Path(entry["path"]).read_text(encoding="utf-8", errors="ignore")
                if termino_lower in texto.lower():
                    for linea in texto.split("\n"):
                        if termino_lower in linea.lower():
                            return [{
                                "especialidad": entry["esp"],
                                "dia": entry["dia"],
                                "titulo": entry["titulo"],
                                "snippet": linea.strip()[:150],
                            }]
            except:
                pass
            return []

        restantes = limite - len(resultados)
        with ThreadPoolExecutor(max_workers=4) as pool:
            todos = []
            for esp, dias in _INDICE.get("especialidades", {}).items():
                for d in dias:
                    clave = f"{esp}:{d['dia']}"
                    if clave not in _CACHE_CONTENIDOS:
                        todos.append({"esp": esp, "dia": d["dia"], "titulo": d["titulo"], "path": d.get("path", "")})
            for res in pool.map(escanear_archivo, todos):
                resultados.extend(res)
                if len(resultados) >= limite:
                    break

    return resultados[:limite]

def obtener_dia_actual() -> int:
    """Calcula el día actual desde el inicio."""
    estado_path = CONTENIDO_DIR / ".estado.json"
    if estado_path.exists():
        try:
            estado = json.loads(estado_path.read_text())
            return estado.get("dia_actual", 1)
        except Exception:
            pass
    inicio = datetime(2026, 5, 23, tzinfo=timezone.utc)
    delta = datetime.now(timezone.utc) - inicio
    return max(1, delta.days + 1)

# ═══════════════════════════════════════════════════════════════════════
# EXAMEN DIAGNÓSTICO
# ═══════════════════════════════════════════════════════════════════════

# Preguntas: 2 por especialidad = 20 (rápido), 4 por especialidad = 40 (completo)
# Formato: {"id": N, "especialidad": "...", "pregunta": "...", "opciones": [...], "correcta": 0-3}

DIAGNOSTICO_RAPIDO = [
    # --- Medicina Interna (2 preguntas) ---
    {"id": 1, "especialidad": "Medicina Interna",
     "pregunta": "¿Cuál es el umbral diagnóstico de PAS para hipertensión según AHA/ACC 2017?",
     "opciones": [">= 130 mmHg", ">= 140 mmHg", ">= 120 mmHg", ">= 150 mmHg"],
     "correcta": 0},
    {"id": 2, "especialidad": "Medicina Interna",
     "pregunta": "¿Cuál es el tratamiento de primera línea en hipertensión arterial no complicada?",
     "opciones": ["IECA/ARA II", "Betabloqueadores", "Diuréticos tiazídicos", "Calcioantagonistas"],
     "correcta": 0},
    # --- Cirugía General (2 preguntas) ---
    {"id": 3, "especialidad": "Cirugía General",
     "pregunta": "¿Cuál es la clasificación de heridas quirúrgicas según contaminación?",
     "opciones": ["Clase I-IV (Limpia, Contaminada, Sucia, Infectada)", "Clase A-D", "Tipo 1-5", "Grado I-IV"],
     "correcta": 0},
    {"id": 4, "especialidad": "Cirugía General",
     "pregunta": "¿Cuál es el antibiótico profiláctico más usado en cirugía abdominal?",
     "opciones": ["Cefalotina", "Ceftriaxona", "Metronidazol", "Gentamicina"],
     "correcta": 1},
    # --- Pediatría (2 preguntas) ---
    {"id": 5, "especialidad": "Pediatría",
     "pregunta": "¿Cuál es la causa más común de fiebre sin foco en lactantes < 3 meses?",
     "opciones": ["Infección urinaria", "Infección respiratoria viral", "Meningitis bacteriana", "Otitis media"],
     "correcta": 0},
    {"id": 6, "especialidad": "Pediatría",
     "pregunta": "¿Cuál es el esquema de vacunación recomendado para la primera dosis de SRP?",
     "opciones": ["12 meses", "6 meses", "18 meses", "Al nacer"],
     "correcta": 0},
    # --- Ginecología y Obstetricia (2 preguntas) ---
    {"id": 7, "especialidad": "Ginecología y Obstetricia",
     "pregunta": "¿Cuál es la prueba de tamizaje recomendada para cáncer cervicouterino en mujeres > 30 años?",
     "opciones": ["Papanicolaou + VPH cada 5 años", "Papanicolaou anual", "Colposcopía cada 3 años", "VPH cada año"],
     "correcta": 0},
    {"id": 8, "especialidad": "Ginecología y Obstetricia",
     "pregunta": "¿Cuál es la definición de preeclampsia?",
     "opciones": ["PAS >= 140 mmHg + proteinuria > 300 mg/24h > 20 SDG", "PAS >= 130 mmHg + edema", "PAS >= 160 mmHg sin proteinuria", "PAS >= 140 mmHg > 12 SDG"],
     "correcta": 0},
    # --- Dermatología (2 preguntas) ---
    {"id": 9, "especialidad": "Dermatología",
     "pregunta": "¿Cuál es el tratamiento de primera línea para acné leve?",
     "opciones": ["Peróxido de benzoilo + retinoides tópicos", "Doxiciclina oral", "Isotretinoína oral", "Corticoides tópicos"],
     "correcta": 0},
    {"id": 10, "especialidad": "Dermatología",
     "pregunta": "¿Cuál es el signo clínico característico de la dermatitis atópica?",
     "opciones": ["Prurito intenso + eccema en flexuras", "Descamación palmoplantar", "Vesículas en distribución dermatomal", "Pápulas eritematosas no pruriginosas"],
     "correcta": 0},
    # --- Oftalmología (2 preguntas) ---
    {"id": 11, "especialidad": "Oftalmología",
     "pregunta": "¿Cuál es la causa más frecuente de ceguera reversible en adultos?",
     "opciones": ["Catarata", "Glaucoma", "Retinopatía diabética", "Degeneración macular"],
     "correcta": 0},
    {"id": 12, "especialidad": "Oftalmología",
     "pregunta": "¿Cuál es la presión intraocular normal?",
     "opciones": ["10-21 mmHg", "5-15 mmHg", "15-25 mmHg", "20-30 mmHg"],
     "correcta": 0},
    # --- Ortopedia (2 preguntas) ---
    {"id": 13, "especialidad": "Ortopedia",
     "pregunta": "¿Cuál es la fractura más frecuente en adultos mayores por osteoporosis?",
     "opciones": ["Cadera (fémur proximal)", "Muñeca (Colles)", "Vértebra lumbar", "Húmero proximal"],
     "correcta": 0},
    {"id": 14, "especialidad": "Ortopedia",
     "pregunta": "¿Cuál es la clasificación más usada para fracturas abiertas?",
     "opciones": ["Gustilo-Anderson", "AO/OTA", "Neer", "Salter-Harris"],
     "correcta": 0},
    # --- Otorrinolaringología (2 preguntas) ---
    {"id": 15, "especialidad": "Otorrinolaringología",
     "pregunta": "¿Cuál es la causa más común de hipoacusia conductiva en niños?",
     "opciones": ["Otitis media con efusión", "Tapón de cerumen", "Otosclerosis", "Colesteatoma"],
     "correcta": 0},
    {"id": 16, "especialidad": "Otorrinolaringología",
     "pregunta": "¿Cuál es el tratamiento de elección para rinosinusitis bacteriana aguda?",
     "opciones": ["Amoxicilina/Ácido clavulánico por 10-14 días", "Lavados nasales + AINEs", "Corticoides intranasales solos", "Azitromicina 3 días"],
     "correcta": 0},
    # --- Psiquiatría (2 preguntas) ---
    {"id": 17, "especialidad": "Psiquiatría",
     "pregunta": "¿Cuál es el fármaco de primera línea para trastorno depresivo mayor moderado?",
     "opciones": ["ISRS (Fluoxetina, Sertralina)", "Benzodiacepinas", "Antipsicóticos atípicos", "Litio"],
     "correcta": 0},
    {"id": 18, "especialidad": "Psiquiatría",
     "pregunta": "¿Cuál es el síntoma cardinal del trastorno de ansiedad generalizada?",
     "opciones": ["Preocupación excesiva e incontrolable", "Ataques de pánico recurrentes", "Miedo a situaciones sociales", "Pensamientos obsesivos"],
     "correcta": 0},
    # --- Urología (2 preguntas) ---
    {"id": 19, "especialidad": "Urología",
     "pregunta": "¿Cuál es el marcador tumoral usado para tamizaje de cáncer de próstata?",
     "opciones": ["PSA (Antígeno Prostático Específico)", "AFP", "CA-125", "CEA"],
     "correcta": 0},
    {"id": 20, "especialidad": "Urología",
     "pregunta": "¿Cuál es el tratamiento de primera línea para infección urinaria no complicada en mujeres?",
     "opciones": ["Fosfomicina trometamol dosis única", "Ciprofloxacino 7 días", "Ceftriaxona IM", "Nitrofurantoína 10 días"],
     "correcta": 0},
]

# 40 preguntas: las 20 anteriores + 2 más por especialidad
DIAGNOSTICO_COMPLETO = DIAGNOSTICO_RAPIDO + [
    # Medicina Interna +2
    {"id": 21, "especialidad": "Medicina Interna",
     "pregunta": "En diabetes tipo 2, ¿cuál es la meta de HbA1c según guías ADA?",
     "opciones": ["< 7%", "< 6.5%", "< 8%", "< 7.5%"],
     "correcta": 0},
    {"id": 22, "especialidad": "Medicina Interna",
     "pregunta": "¿Cuál es la escala de riesgo cardiovascular más usada en atención primaria?",
     "opciones": ["SCORE / Framingham", "APACHE II", "SOFA", "CHADS2-VASc"],
     "correcta": 0},
    # Cirugía General +2
    {"id": 23, "especialidad": "Cirugía General",
     "pregunta": "¿Cuál es el signo clásico de apendicitis aguda?",
     "opciones": ["Dolor en FID que migra desde epigastrio", "Dolor en epigastrio irradiado a espalda", "Dolor en hipocondrio derecho", "Dolor lumbar bilateral"],
     "correcta": 0},
    {"id": 24, "especialidad": "Cirugía General",
     "pregunta": "¿Cuándo está indicado el cierre primario diferido de una herida?",
     "opciones": ["Heridas contaminadas > 6 horas", "Heridas limpias < 6 horas", "Heridas faciales", "Heridas por arma blanca sin contaminación"],
     "correcta": 0},
    # Pediatría +2
    {"id": 25, "especialidad": "Pediatría",
     "pregunta": "¿Cuál es la reanimación inicial en paro cardíaco pediátrico?",
     "opciones": ["RCP 15:2 + desfibrilación si FV", "RCP 30:2 + vía aérea avanzada", "Solo compresiones 100-120/min", "Adrenalina inmediata antes de RCP"],
     "correcta": 0},
    {"id": 26, "especialidad": "Pediatría",
     "pregunta": "¿Cuál es tamiz metabólico neonatal obligatorio en México?",
     "opciones": ["Hipotiroidismo + Fenilcetonuria + Hiperplasia suprarrenal", "Fibrosis quística", "Anemia falciforme", "Todos los anteriores"],
     "correcta": 0},
    # Ginecología +2
    {"id": 27, "especialidad": "Ginecología y Obstetricia",
     "pregunta": "¿Cuál es la dosis de MgSO4 para preeclampsia severa?",
     "opciones": ["4g IV choque + 1g/h mantenimiento", "2g IV choque + 0.5g/h", "6g IM cada 4h", "10g IV lento"],
     "correcta": 0},
    {"id": 28, "especialidad": "Ginecología y Obstetricia",
     "pregunta": "¿Cuál es la clasificación de hemorragia obstétrica?",
     "opciones": ["Grado 1-4 (> 500 ml vaginal, > 1000 ml cesárea)", "Grado A-D", "Tipo I-III", "Leve-Moderada-Grave"],
     "correcta": 0},
    # Dermatología +2
    {"id": 29, "especialidad": "Dermatología",
     "pregunta": "¿Cuál es el agente causal de la tiña corporis?",
     "opciones": ["Trichophyton rubrum", "Malassezia furfur", "Candida albicans", "Staphylococcus aureus"],
     "correcta": 0},
    {"id": 30, "especialidad": "Dermatología",
     "pregunta": "¿Cuál es la clasificación de melanoma según Breslow?",
     "opciones": ["Profundidad en mm (< 1, 1-2, 2-4, > 4)", "Diámetro en cm", "Nivel de Clark (I-V)", "TNM del AJCC"],
     "correcta": 0},
    # Oftalmología +2
    {"id": 31, "especialidad": "Oftalmología",
     "pregunta": "¿Cómo se presenta clásicamente un glaucoma agudo de ángulo cerrado?",
     "opciones": ["Ojo rojo + dolor intenso + visión borrosa + pupila media", "Pérdida gradual de visión periférica", "Miodesopsias + destellos", "Diplopía repentina"],
     "correcta": 0},
    {"id": 32, "especialidad": "Oftalmología",
     "pregunta": "¿Cuál es la clasificación de retinopatía diabética?",
     "opciones": ["No proliferativa y proliferativa", "Leve, moderada y severa", "Macular y periférica", "Exudativa e isquémica"],
     "correcta": 0},
    # Ortopedia +2
    {"id": 33, "especialidad": "Ortopedia",
     "pregunta": "¿Cuál es la clasificación de fracturas de cadera más usada?",
     "opciones": ["Garden (I-IV) para fracturas intracapsulares", "Neer para húmero proximal", "Mason para cabeza radial", "Weber para tobillo"],
     "correcta": 0},
    {"id": 34, "especialidad": "Ortopedia",
     "pregunta": "¿Cuánto tiempo de inmovilización para una fractura no desplazada de Colles?",
     "opciones": ["6 semanas con yeso antebraquial", "3 semanas", "12 semanas", "4 meses"],
     "correcta": 0},
    # ORL +2
    {"id": 35, "especialidad": "Otorrinolaringología",
     "pregunta": "¿Cuál es el signo de Battle?",
     "opciones": ["Equimosis retroauricular (fractura base de cráneo)", "Hematoma periorbitario", "Otorrea de LCR", "Parálisis facial periférica"],
     "correcta": 0},
    {"id": 36, "especialidad": "Otorrinolaringología",
     "pregunta": "¿Cuál es la indicación quirúrgica para amigdalectomía?",
     "opciones": ["> 7 episodios/año de amigdalitis", "> 3 episodios/año", "Cualquier absceso periamigdalino", "Hipertrofia asintomática"],
     "correcta": 0},
    # Psiquiatría +2
    {"id": 37, "especialidad": "Psiquiatría",
     "pregunta": "¿Cuáles son los síntomas negativos de la esquizofrenia?",
     "opciones": ["Apatía, abulia, alogia, anhedonia", "Alucinaciones y delirios", "Agitación psicomotriz", "Pensamiento acelerado y fuga de ideas"],
     "correcta": 0},
    {"id": 38, "especialidad": "Psiquiatría",
     "pregunta": "¿Cuál es la escala más usada para evaluar riesgo suicida?",
     "opciones": ["Escala de Beck (SSI) / Columbia (C-SSRS)", "HAM-D", "YMRS", "PANSS"],
     "correcta": 0},
    # Urología +2
    {"id": 39, "especialidad": "Urología",
     "pregunta": "¿Cuál es la causa más frecuente de hematuria microscópica en adultos?",
     "opciones": ["Infección urinaria", "Cálculo renal", "Cáncer urotelial", "Glomerulonefritis"],
     "correcta": 0},
    {"id": 40, "especialidad": "Urología",
     "pregunta": "¿Cuál es la clasificación de Masera para enfermedad renal crónica?",
     "opciones": ["Estadios 1-5 por TFG", "Estadios A-D por creatinina", "Tipo I-IV por proteinuria", "Grado 1-3 por ecografía"],
     "correcta": 0},
]

# Estado de exámenes en memoria
_examenes_activos: dict[int, dict] = {}
# Estado de espera de comentarios
_esperando_comentario: set[int] = set()

# ═══════════════════════════════════════════════════════════════════════
# HANDLERS DEL BOT
# ═══════════════════════════════════════════════════════════════════════

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user:
        nombre = user.first_name or "Usuario"
        registrar_usuario(user.id, nombre)

    texto = (
        f"👋 Bienvenido, {_html.escape(user.first_name or '')}\n\n"
        "Soy el asistente de <b>Contenido365</b>, tu biblioteca médica "
        "con 365 días de contenido clínico organizado por especialidades.\n\n"
        "📌 <b>Comandos:</b>\n"
        "/menu — Navegar contenido por especialidad\n"
        "/dia 7 — Ir al día específico\n"
        "/buscar hipertensión — Buscar en todo el contenido\n"
        "/diagnostico — Evaluar tu nivel con un examen\n"
        "/perfil — Ver tu progreso\n"
        "/comentario — Enviar sugerencia al creador\n"
        "/notificaciones — Activar recordatorios diarios\n"
        "/hoy — Contenido del día actual\n\n"
        "Hecho por @midoctorfavorito"
    )
    await update.message.reply_text(texto, parse_mode=ParseMode.HTML)

async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = []
    for esp in ESPECIALIDADES:
        keyboard.append([InlineKeyboardButton(esp, callback_data=f"c365_menu:{esp}")])
    reply = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        "📚 *Selecciona una especialidad:*",
        reply_markup=reply, parse_mode=ParseMode.MARKDOWN,
    )

async def dia(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args
    if not args:
        await update.message.reply_text("❌ Usa: /dia 7 (número de día)")
        return
    try:
        num = int(args[0])
    except ValueError:
        await update.message.reply_text("❌ El día debe ser un número")
        return

    # Buscar en todas las especialidades
    resultados = []
    for esp in ESPECIALIDADES:
        dias = listar_dias(esp)
        for d in dias:
            if d["dia"] == num:
                resultados.append((esp, d))

    if not resultados:
        await update.message.reply_text(f"❌ Día {num} no encontrado")
        return

    if len(resultados) == 1:
        esp, info = resultados[0]
        await mostrar_dia(update, context, esp, num)
    else:
        keyboard = [
            [InlineKeyboardButton(esp, callback_data=f"c365_dia:{esp}:{num}")]
            for esp, _ in resultados
        ]
        reply = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            f"📚 Día {num} encontrado en varias especialidades:",
            reply_markup=reply,
        )

async def buscar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("❌ Usa: /buscar hipertensión")
        return
    termino = " ".join(context.args)
    msg = await update.message.reply_text(f"🔍 Buscando *{termino}*...", parse_mode=ParseMode.MARKDOWN)

    resultados = buscar_contenido(termino)
    if not resultados:
        await msg.edit_text(f"❌ No encontré resultados para *{termino}*", parse_mode=ParseMode.MARKDOWN)
        return

    texto = f"🔍 *Resultados para:* {termino}\n\n"
    for r in resultados[:8]:
        texto += f"📄 *{r['especialidad']}* — Día {r['dia']}\n`{r['snippet'][:100]}...`\n\n"

    if len(resultados) > 8:
        texto += f"*... y {len(resultados) - 8} resultados más*"

    await responder_seguro(msg, texto[:4000])

async def diagnostico(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ofrece elegir entre rápido (20) o completo (40) preguntas."""
    user = update.effective_user
    if user:
        registrar_usuario(user.id, user.first_name or "Usuario")

    keyboard = [
        [InlineKeyboardButton("⏱ Rápido (20 preguntas, ~5 min)", callback_data="diag:rapido")],
        [InlineKeyboardButton("📋 Completo (40 preguntas, ~10 min)", callback_data="diag:completo")],
    ]
    reply = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        "📋 *Examen Diagnóstico*\n\n"
        "Evalúa tu nivel en las 10 especialidades.\n\n"
        "**⏱ Rápido** — 20 preguntas (2 por especialidad)\n"
        "  • Tiempo estimado: ~5 minutos\n"
        "  • Ideal para una evaluación rápida\n\n"
        "**📋 Completo** — 40 preguntas (4 por especialidad)\n"
        "  • Tiempo estimado: ~10 minutos\n"
        "  • Mayor precisión por especialidad\n\n"
        "¿Cuál prefieres?",
        reply_markup=reply, parse_mode=ParseMode.MARKDOWN,
    )

async def perfil(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user:
        return
    ultimo = obtener_ultimo_examen(user.id)
    texto = f"👤 <b>Perfil de {_html.escape(user.first_name or 'Usuario')}</b>\n\n"

    if ultimo:
        fecha = datetime.fromtimestamp(ultimo["fecha"]).strftime("%d/%m/%Y")
        pct = round(ultimo["aciertos"] / ultimo["total"] * 100)
        texto += f"📊 <b>Último examen:</b> {fecha}\n"
        texto += f"Tipo: {'Completo' if ultimo['tipo'] == 'completo' else 'Rápido'}\n"
        texto += f"Puntaje: {ultimo['aciertos']}/{ultimo['total']} ({pct}%)\n\n"
        texto += "<b>Resultado por especialidad:</b>\n"
        for esp, datos in ultimo["resultado"].items():
            barra = "🟩" * datos["ok"] + "⬜" * (datos["total"] - datos["ok"])
            texto += f"{esp}: {barra} ({datos['ok']}/{datos['total']})\n"
    else:
        texto += "Aún no has tomado ningún examen diagnóstico.\n"
        texto += "Usa /diagnostico para empezar.\n"

    await update.message.reply_text(texto, parse_mode=ParseMode.HTML)

async def hoy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    dia_actual = obtener_dia_actual()
    texto = "📅 Hoy es el Dia {} de Contenido365\n\nUsa /menu para navegar o /dia {} para verlo directamente.".format(dia_actual, dia_actual)
    await responder_seguro(update.message, texto)

# ── Comentarios al creador ──

async def comentario(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Inicia el flujo para recibir un comentario del usuario."""
    user_id = update.effective_user.id
    _esperando_comentario.add(user_id)
    await update.message.reply_text(
        "💬 *Enviar comentario al creador*\n\n"
        "Escribe tu mensaje, sugerencia o reporte de error. "
        "Tu nombre de usuario y el texto se enviarán de forma anónima al creador del bot.\n\n"
        "*(Puedes cancelar escribiendo /cancelar)*"
    )

async def cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancela el estado de espera de comentario."""
    user_id = update.effective_user.id
    _esperando_comentario.discard(user_id)
    await update.message.reply_text("✅ Comentario cancelado.")

# ── Notificaciones diarias ──

async def notificaciones(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Activa o desactiva los recordatorios diarios."""
    user_id = update.effective_user.id
    user = update.effective_user
    if user:
        registrar_usuario(user.id, user.first_name or "Usuario")
    activo = toggle_notificaciones(user_id)
    estado = "✅ *Activadas*" if activo else "❌ *Desactivadas*"
    texto = (
        f"{estado}\n\n"
        "Recibirás recordatorios del contenido del día a las "
        "8:00, 10:00, 12:00, 14:00, 16:00, 18:00, 20:00 y 22:00.\n\n"
        "Puedes cambiar esto en cualquier momento con /notificaciones."
        if activo else
        f"{estado}\n\nYa no recibirás recordatorios.\n"
        "Puedes volver a activarlos con /notificaciones."
    )
    await update.message.reply_text(texto)

# ═══════════════════════════════════════════════════════════════════════
# CALLBACK QUERY HANDLERS
# ═══════════════════════════════════════════════════════════════════════

async def manejar_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    # ── Navegación: selección de especialidad ──
    if data.startswith("c365_menu:"):
        esp = data.split(":", 1)[1]
        await mostrar_especialidad(query, esp)

    elif data.startswith("c365_dia:"):
        _, esp, num_str = data.split(":", 2)
        dia_num = int(num_str)
        await mostrar_dia(query, context, esp, dia_num)

    # ── Navegación: selección de día ──
    elif data.startswith("c365_day:"):
        _, esp, num_str = data.split(":", 2)
        dia_num = int(num_str)
        await mostrar_dia(query, context, esp, dia_num)

    # ── Navegación: selección de sección ──
    elif data.startswith("c365_sec:"):
        parts = data.split(":")
        esp = parts[1]
        dia_num = int(parts[2])
        sec_idx = int(parts[3])
        contenido = leer_dia(esp, dia_num)
        if contenido:
            seccion = extraer_seccion(contenido, sec_idx)
            if seccion:
                volver_data = f"c365_day:{esp}:{dia_num}"
                keyboard = [[InlineKeyboardButton("◀ Volver", callback_data=volver_data)]]
                await responder_seguro(query, seccion, reply_markup=InlineKeyboardMarkup(keyboard))
            else:
                await query.answer("Sección no encontrada", show_alert=True)

    # ── Navegación: volver a especialidades ──
    elif data == "c365_volver_menu":
        keyboard = [
            [InlineKeyboardButton(esp, callback_data=f"c365_menu:{esp}")]
            for esp in ESPECIALIDADES
        ]
        await query.edit_message_text(
            "📚 *Selecciona una especialidad:*",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN,
        )

    # ── Diagnóstico: elegir tipo ──
    elif data.startswith("diag:"):
        tipo = data.split(":", 1)[1]
        preguntas = DIAGNOSTICO_COMPLETO if tipo == "completo" else DIAGNOSTICO_RAPIDO
        user_id = query.from_user.id
        _examenes_activos[user_id] = {
            "tipo": tipo,
            "preguntas": preguntas,
            "actual": 0,
            "aciertos": 0,
            "por_especialidad": {},
        }
        # Inicializar contadores
        for p in preguntas:
            esp = p["especialidad"]
            if esp not in _examenes_activos[user_id]["por_especialidad"]:
                _examenes_activos[user_id]["por_especialidad"][esp] = {"total": 0, "ok": 0}
            _examenes_activos[user_id]["por_especialidad"][esp]["total"] += 1

        total = len(preguntas)
        await query.edit_message_text(
            f"📋 *Diagnóstico {tipo.upper()}*\n\n"
            f"*{total} preguntas* en 10 especialidades.\n"
            "Responde cada pregunta y al final te daré tu resultado.\n\n"
            "¿Listo? Presiona *Comenzar* 👇",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("▶ Comenzar", callback_data="diag_sig:0")
            ]]),
            parse_mode=ParseMode.MARKDOWN,
        )

    # ── Diagnóstico: mostrar pregunta ──
    elif data.startswith("diag_sig:"):
        user_id = query.from_user.id
        sesion = _examenes_activos.get(user_id)
        if not sesion:
            await query.edit_message_text(
                "❌ Tu sesión de diagnóstico expiró. Usa /diagnostico para empezar de nuevo."
            )
            return

        idx = int(data.split(":", 1)[1])
        preguntas = sesion["preguntas"]
        if idx >= len(preguntas):
            # Terminó el examen
            await finalizar_diagnostico(query, user_id)
            return

        p = preguntas[idx]
        texto = f"📋 *Diagnóstico* — Pregunta {idx + 1}/{len(preguntas)}\n\n"
        texto += f"*{p['especialidad']}*\n"
        texto += f"_{p['pregunta']}_\n\n"

        keyboard = []
        for i, op in enumerate(p["opciones"]):
            callback = f"diag_rta:{idx}:{i}"
            keyboard.append([InlineKeyboardButton(f"{chr(65+i)}) {op}", callback_data=callback)])

        await query.edit_message_text(
            texto, parse_mode=ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

    # ── Diagnóstico: responder pregunta ──
    elif data.startswith("diag_rta:"):
        parts = data.split(":")
        idx = int(parts[1])
        elegida = int(parts[2])
        user_id = query.from_user.id
        sesion = _examenes_activos.get(user_id)
        if not sesion:
            await query.answer("Sesión expirada", show_alert=True)
            return

        preguntas = sesion["preguntas"]
        p = preguntas[idx]
        correcta = p["correcta"]
        es_correcta = (elegida == correcta)

        if es_correcta:
            sesion["aciertos"] += 1
            sesion["por_especialidad"][p["especialidad"]]["ok"] += 1
            feedback = "✅ *¡Correcto!*"
        else:
            respuesta_correcta = chr(65 + correcta)
            feedback = f"❌ *Incorrecto.*\nRespuesta correcta: {respuesta_correcta}) {p['opciones'][correcta]}"

        sesion["actual"] += 1

        # Mostrar feedback
        keyboard = [[InlineKeyboardButton(
            "▶ Siguiente" if idx + 1 < len(preguntas) else "🏁 Ver resultados",
            callback_data=f"diag_sig:{idx + 1}",
        )]]
        await query.edit_message_text(
            f"{feedback}\n\n"
            f"📊 Progreso: {sesion['actual']}/{len(preguntas)}",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN,
        )

async def mostrar_especialidad(query, especialidad: str):
    dias = listar_dias(especialidad)
    if not dias:
        await query.edit_message_text(f"❌ No encontré contenido para {especialidad}")
        return

    # Mostrar días en grupos
    keyboard = []
    fila = []
    for d in dias:
        fila.append(InlineKeyboardButton(
            str(d["dia"]),
            callback_data=f"c365_day:{especialidad}:{d['dia']}",
        ))
        if len(fila) >= 5:
            keyboard.append(fila)
            fila = []
    if fila:
        keyboard.append(fila)

    keyboard.append([InlineKeyboardButton("◀ Volver a especialidades", callback_data="c365_volver_menu")])

    await query.edit_message_text(
        f"📚 *{especialidad}* — {len(dias)} días\n\nSelecciona un día:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN,
    )

async def mostrar_dia(query_or_update, context, especialidad: str, dia_num: int):
    contenido = leer_dia(especialidad, dia_num)
    if not contenido:
        await query_or_update.message.reply_text(f"❌ Día {dia_num} no encontrado en {especialidad}")
        return

    secciones = extraer_secciones(contenido)
    # Mostrar primeras líneas como resumen
    primeras_lineas = "\n".join(contenido.split("\n")[:6])[:800]

    keyboard = []
    for i, sec in enumerate(secciones):
        keyboard.append([InlineKeyboardButton(
            sec["titulo"][:40],
            callback_data=f"c365_sec:{especialidad}:{dia_num}:{i}",
        )])

    volver_data = f"c365_menu:{especialidad}"
    keyboard.append([InlineKeyboardButton("◀ Volver a especialidad", callback_data=volver_data)])

    # Si es query (callback), editar; si es update directo, responder
    msg_text = "📖 *{}* — Día {}\n\n{}\n\n*Secciones:*".format(especialidad, dia_num, primeras_lineas)
    if hasattr(query_or_update, "edit_message_text"):
        await responder_seguro(query_or_update, msg_text, reply_markup=InlineKeyboardMarkup(keyboard))
    else:
        await responder_seguro(query_or_update.message, msg_text, reply_markup=InlineKeyboardMarkup(keyboard))

async def finalizar_diagnostico(query, user_id: int):
    sesion = _examenes_activos.get(user_id)
    if not sesion:
        return

    total = len(sesion["preguntas"])
    aciertos = sesion["aciertos"]
    pct = round(aciertos / total * 100)

    texto = f"📊 *Resultado del Diagnóstico* ({sesion['tipo'].upper()})\n\n"
    texto += f"✅ *Aciertos:* {aciertos}/{total} ({pct}%)\n\n"

    # Ranking de especialidades
    resultados = sesion["por_especialidad"]

    # Ordenar de menor a mayor (peor rendimiento primero)
    ranking = sorted(resultados.items(), key=lambda x: x[1]["ok"] / max(x[1]["total"], 1))

    texto += "*Áreas de oportunidad (de menor a mayor dominio):*\n"
    for esp, datos in ranking:
        barra = "🟩" * datos["ok"] + "⬜" * (datos["total"] - datos["ok"])
        pct_esp = round(datos["ok"] / datos["total"] * 100)
        texto += f"{barra} *{esp}:* {datos['ok']}/{datos['total']} ({pct_esp}%)\n"

    texto += "\n💡 *Sugerencia:* Navega por las especialidades con menor puntuación usando /menu"

    # Guardar en BD
    guardar_examen(user_id, sesion["tipo"], total, aciertos, {
        esp: datos for esp, datos in resultados.items()
    })

    # Limpiar sesión
    _examenes_activos.pop(user_id, None)

    keyboard = [[InlineKeyboardButton("📚 Ir al menú", callback_data="c365_volver_menu")]]
    await query.edit_message_text(
        texto, parse_mode=ParseMode.MARKDOWN,
        reply_markup=InlineKeyboardMarkup(keyboard),
    )

# ═══════════════════════════════════════════════════════════════════════
# HANDLER PARA MENSAJES NO RECONOCIDOS
# ═══════════════════════════════════════════════════════════════════════

async def mensaje_desconocido(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = update.message.text or ""
    user_id = update.effective_user.id

    # Si el usuario está en modo "esperando comentario", capturar
    if user_id in _esperando_comentario:
        _esperando_comentario.discard(user_id)
        user = update.effective_user
        nombre = user.first_name or "Anónimo"
        username = f"@{user.username}" if user.username else "sin username"
        guardar_comentario(user_id, nombre, username, texto)
        await update.message.reply_text(
            "✅ *¡Gracias por tu comentario!*\n\n"
            "Ha sido enviado al creador. Tu opinión ayuda a mejorar el bot."
        )
        return

    if texto.startswith("/"):
        await update.message.reply_text(
            "❌ Comando no reconocido. Usa /menu para navegar."
        )
    else:
        await update.message.reply_text(
            "No entendí tu mensaje. Usa /menu para explorar el contenido, "
            "/diagnostico para evaluar tu nivel, o /comentario para enviar retroalimentación al creador."
        )

# ═══════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════

def main():
    if not TELEGRAM_AVAILABLE:
        print("ERROR: python-telegram-bot no está instalado")
        sys.exit(1)

    # Cargar índice (una vez, en memoria)
    if not cargar_indice():
        print("ERROR: No se pudo cargar el índice de contenido")
        sys.exit(1)

    init_db()

    app = (
        Application.builder()
        .token(TOKEN)
        .read_timeout(30)
        .write_timeout(30)
        .connect_timeout(30)
        .concurrent_updates(True)
        .build()
    )

    # Registrar comandos en Telegram (vía API directa)
    import httpx as _httpx
    try:
        _httpx.post(
            f"https://api.telegram.org/bot{TOKEN}/setMyCommands",
            json={"commands": [
                {"command": "start", "description": "Bienvenida e instrucciones"},
                {"command": "menu", "description": "Navegar contenido por especialidad"},
                {"command": "dia", "description": "Ver un día específico: /dia 7"},
                {"command": "buscar", "description": "Buscar en el contenido: /buscar diabetes"},
                {"command": "diagnostico", "description": "Examen diagnóstico (20 o 40 preguntas)"},
                {"command": "perfil", "description": "Ver tu progreso y resultados"},
                {"command": "hoy", "description": "Contenido del día actual"},
                {"command": "comentario", "description": "Enviar comentario o sugerencia al creador"},
                {"command": "cancelar", "description": "Cancelar la operación actual"},
                {"command": "notificaciones", "description": "Activar/desactivar recordatorios diarios"},
            ]},
            timeout=10,
        )
        logger.info("✅ Comandos registrados en Telegram")
    except Exception as e:
        logger.warning("No se pudieron registrar comandos: %s", e)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("menu", menu))
    app.add_handler(CommandHandler("dia", dia))
    app.add_handler(CommandHandler("buscar", buscar))
    app.add_handler(CommandHandler("diagnostico", diagnostico))
    app.add_handler(CommandHandler("perfil", perfil))
    app.add_handler(CommandHandler("hoy", hoy))
    app.add_handler(CommandHandler("comentario", comentario))
    app.add_handler(CommandHandler("cancelar", cancelar))
    app.add_handler(CommandHandler("notificaciones", notificaciones))

    # Callbacks
    app.add_handler(CallbackQueryHandler(manejar_callback))

    # Mensajes no reconocidos
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, mensaje_desconocido))

    logger.info("✅ Bot Contenido365 iniciado")

    # ── Notificaciones: se manejan via system cron (c365_notify.py) ─

    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
