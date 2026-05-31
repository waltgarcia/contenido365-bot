     1|#!/usr/bin/env python3
     2|"""
     3|c365_bot_main.py — Bot público de Contenido365 para Telegram.
     4|
     5|Comandos:
     6|  /start      - Bienvenida e instrucciones
     7|  /menu       - Navegar contenido por especialidad
     8|  /dia <N>    - Ir al día específico
     9|  /buscar <t> - Buscar en todo el contenido
    10|  /diagnostico- Iniciar examen diagnóstico
    11|  /perfil     - Ver progreso y resultados
    12|  /hoy        - Contenido del día actual
    13|
    14|Requiere: python-telegram-bot, httpx
    15|"""
    16|
    17|import json
    18|import logging
    19|import os
    20|import re
    21|import sqlite3
    22|import sys
    23|import time
    24|import html as _html
    25|from datetime import datetime, timezone
    26|from pathlib import Path
    27|from typing import Optional, Any
    28|
    29|try:
    30|    from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
    31|    from telegram.ext import (
    32|        Application, CommandHandler, CallbackQueryHandler,
    33|        MessageHandler, filters, ContextTypes,
    34|    )
    35|    from telegram.constants import ParseMode
    36|    TELEGRAM_AVAILABLE = True
    37|except ImportError:
    38|    TELEGRAM_AVAILABLE = False
    39|
    40|# ─── Configuración ───────────────────────────────────────────────────
    41|TOKEN = "8849592681:***"
    42|CONTENIDO_DIR = Path.home() / "Documents" / "misdocs" / "contenido_365"
    43|DB_PATH = Path.home() / ".hermes" / "scripts" / "c365_bot.db"
    44|
    45|# Especialidades ordenadas
    46|ESPECIALIDADES = [
    47|    "Medicina Interna", "Cirugía General", "Pediatría",
    48|    "Ginecología y Obstetricia", "Dermatología", "Oftalmología",
    49|    "Ortopedia", "Otorrinolaringología", "Psiquiatría", "Urología",
    50|]
    51|
    52|# ─── Logging ─────────────────────────────────────────────────────────
    53|logging.basicConfig(
    54|    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    55|    level=logging.INFO,
    56|)
    57|logger = logging.getLogger("c365_bot")
    58|
    59|# ═══════════════════════════════════════════════════════════════════════
    60|# BASE DE DATOS
    61|# ═══════════════════════════════════════════════════════════════════════
    62|
    63|def init_db():
    64|    """Inicializa la base de datos SQLite."""
    65|    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    66|    conn = sqlite3.connect(str(DB_PATH))
    67|    c = conn.cursor()
    68|    conn.executescript("""
    69|        CREATE TABLE IF NOT EXISTS usuarios (
    70|            user_id INTEGER PRIMARY KEY,
    71|            nombre TEXT,
    72|            created_at REAL,
    73|            last_active REAL,
    74|            notificaciones INTEGER DEFAULT 0
    75|        );
    76|        CREATE TABLE IF NOT EXISTS examenes (
    77|            id INTEGER PRIMARY KEY AUTOINCREMENT,
    78|            user_id INTEGER,
    79|            fecha REAL,
    80|            tipo TEXT,
    81|            total_preguntas INTEGER,
    82|            aciertos INTEGER,
    83|            resultado TEXT
    84|        );
    85|        CREATE TABLE IF NOT EXISTS progreso (
    86|            user_id INTEGER,
    87|            especialidad TEXT,
    88|            ultimo_dia INTEGER,
    89|            PRIMARY KEY (user_id, especialidad)
    90|        );
    91|        CREATE TABLE IF NOT EXISTS comentarios (
    92|            id INTEGER PRIMARY KEY AUTOINCREMENT,
    93|            user_id INTEGER,
    94|            nombre TEXT,
    95|            username TEXT,
    96|            texto TEXT,
    97|            fecha REAL,
    98|            leido INTEGER DEFAULT 0
    99|        );
   100|    """)
   101|    # Migración: agregar columna notificaciones si no existe
   102|    try:
   103|        conn.execute("ALTER TABLE usuarios ADD COLUMN notificaciones INTEGER DEFAULT 0")
   104|    except sqlite3.OperationalError:
   105|        pass  # Ya existe
   106|    conn.commit()
   107|    conn.commit()
   108|    return conn
   109|
   110|def get_db():
   111|    return sqlite3.connect(str(DB_PATH))
   112|
   113|def registrar_usuario(user_id: int, nombre: str):
   114|    conn = get_db()
   115|    now = time.time()
   116|    conn.execute(
   117|        "INSERT OR REPLACE INTO usuarios (user_id, nombre, created_at, last_active) "
   118|        "VALUES (?, ?, COALESCE((SELECT created_at FROM usuarios WHERE user_id=?), ?), ?)",
   119|        (user_id, nombre, user_id, now, now),
   120|    )
   121|    conn.commit()
   122|    conn.close()
   123|
   124|def guardar_examen(user_id: int, tipo: str, total: int, aciertos: int, resultado: dict):
   125|    conn = get_db()
   126|    conn.execute(
   127|        "INSERT INTO examenes (user_id, fecha, tipo, total_preguntas, aciertos, resultado) "
   128|        "VALUES (?, ?, ?, ?, ?, ?)",
   129|        (user_id, time.time(), tipo, total, aciertos, json.dumps(resultado)),
   130|    )
   131|    conn.commit()
   132|    conn.close()
   133|
   134|def obtener_ultimo_examen(user_id: int) -> Optional[dict]:
   135|    conn = get_db()
   136|    c = conn.execute(
   137|        "SELECT fecha, tipo, total_preguntas, aciertos, resultado FROM examenes "
   138|        "WHERE user_id=? ORDER BY fecha DESC LIMIT 1", (user_id,)
   139|    )
   140|    row = c.fetchone()
   141|    conn.close()
   142|    if row:
   143|        return {
   144|            "fecha": row[0], "tipo": row[1],
   145|            "total": row[2], "aciertos": row[3],
   146|            "resultado": json.loads(row[4]),
   147|        }
   148|    return None
   149|
   150|def guardar_comentario(user_id: int, nombre: str, username: str, texto: str):
   151|    conn = get_db()
   152|    conn.execute(
   153|        "INSERT INTO comentarios (user_id, nombre, username, texto, fecha) VALUES (?, ?, ?, ?, ?)",
   154|        (user_id, nombre, username, texto, time.time()),
   155|    )
   156|    conn.commit()
   157|    conn.close()
   158|
   159|def comentarios_no_leidos() -> list[dict]:
   160|    conn = get_db()
   161|    c = conn.execute(
   162|        "SELECT id, user_id, nombre, username, texto, fecha FROM comentarios WHERE leido=0 ORDER BY fecha ASC"
   163|    )
   164|    rows = c.fetchall()
   165|    conn.close()
   166|    return [
   167|        {"id": r[0], "user_id": r[1], "nombre": r[2], "username": r[3], "texto": r[4], "fecha": r[5]}
   168|        for r in rows
   169|    ]
   170|
   171|def marcar_comentarios_leidos():
   172|    conn = get_db()
   173|    conn.execute("UPDATE comentarios SET leido=1 WHERE leido=0")
   174|    conn.commit()
   175|    conn.close()
   176|
   177|# ─── Notificaciones ─────────────────────────────────────────────
   178|
   179|def toggle_notificaciones(user_id: int) -> bool:
   180|    """Activa/desactiva y devuelve el nuevo estado."""
   181|    conn = get_db()
   182|    c = conn.execute("SELECT notificaciones FROM usuarios WHERE user_id=?", (user_id,))
   183|    row = c.fetchone()
   184|    if row:
   185|        nuevo = 0 if row[0] else 1
   186|        conn.execute("UPDATE usuarios SET notificaciones=? WHERE user_id=?", (nuevo, user_id))
   187|    else:
   188|        nuevo = 1
   189|        conn.execute("INSERT INTO usuarios (user_id, notificaciones) VALUES (?, ?)", (user_id, nuevo))
   190|    conn.commit()
   191|    conn.close()
   192|    return bool(nuevo)
   193|
   194|def usuarios_con_notificaciones() -> list[int]:
   195|    conn = get_db()
   196|    c = conn.execute("SELECT user_id FROM usuarios WHERE notificaciones=1")
   197|    rows = [r[0] for r in c.fetchall()]
   198|    conn.close()
   199|    return rows
   200|
   201|# ═══════════════════════════════════════════════════════════════════════
   202|# NAVEGACIÓN DEL CONTENIDO (basada en índice precargado)
   203|# ═══════════════════════════════════════════════════════════════════════
   204|
   205|# Índice global cargado al inicio
   206|_INDICE: dict[str, Any] = {}
   207|_CACHE_CONTENIDOS: dict[str, str] = {}
   208|
   209|def cargar_indice():
   210|    global _INDICE, _CACHE_CONTENIDOS
   211|    idx_path = CONTENIDO_DIR / ".indice.json"
   212|    if not idx_path.exists():
   213|        logger.error("Índice no encontrado. Ejecuta primero la construcción del índice.")
   214|        return False
   215|    try:
   216|        with open(idx_path, encoding="utf-8") as f:
   217|            _INDICE = json.load(f)
   218|        _CACHE_CONTENIDOS = _INDICE.get("cache", {})
   219|        logger.info(
   220|            "Índice cargado: %d especialidades, %d archivos, %d en caché",
   221|            len(_INDICE.get("especialidades", {})),
   222|            _INDICE.get("total_archivos", 0),
   223|            len(_CACHE_CONTENIDOS),
   224|        )
   225|        return True
   226|    except Exception as e:
   227|        logger.error("Error cargando índice: %s", e)
   228|        return False
   229|
   230|def listar_dias(especialidad: str) -> list[dict]:
   231|    """Devuelve lista de {dia, titulo} desde el índice."""
   232|    return _INDICE.get("especialidades", {}).get(especialidad, [])
   233|
   234|def leer_dia(especialidad: str, dia: int) -> Optional[str]:
   235|    """Lee contenido del día desde caché o disco."""
   236|    clave = f"{especialidad}:{dia}"
   237|    # 1. Intentar caché en memoria
   238|    if clave in _CACHE_CONTENIDOS:
   239|        return _CACHE_CONTENIDOS[clave]
   240|    # 2. Buscar en disco usando la ruta del índice
   241|    entries = _INDICE.get("por_dia", {}).get(dia, [])
   242|    for entry in entries:
   243|        if entry["esp"] == especialidad:
   244|            try:
   245|                texto = Path(entry["path"]).read_text(encoding="utf-8")
   246|                texto = re.sub(r"^\*\*Especialidad:\*\*.*\n", "", texto, flags=re.MULTILINE)
   247|                texto = re.sub(r"^\*\*Día:\*\*.*\n", "", texto, flags=re.MULTILINE)
   248|                texto = re.sub(r"^---\n", "", texto, flags=re.MULTILINE)
   249|                # Guardar en caché para próxima vez
   250|                _CACHE_CONTENIDOS[clave] = texto
   251|                return texto.strip()
   252|            except Exception as e:
   253|                logger.warning("Error leyendo %s: %s", entry["path"], e)
   254|                return None
   255|    return None
   256|
   257|def extraer_secciones(contenido: str) -> list[dict]:
   258|    """Extrae secciones (##) del contenido."""
   259|    secciones = []
   260|    for m in re.finditer(r"^##\s+(.+)$", contenido, re.MULTILINE):
   261|        secciones.append({"titulo": m.group(1).strip(), "pos": m.start()})
   262|    return secciones
   263|
   264|def extraer_seccion(contenido: str, idx: int) -> Optional[str]:
   265|    """Extrae una sección específica por índice."""
   266|    secciones = list(re.finditer(r"^##\s+(.+)$", contenido, re.MULTILINE))
   267|    if idx >= len(secciones):
   268|        return None
   269|    inicio = secciones[idx].end()
   270|    fin = secciones[idx + 1].start() if idx + 1 < len(secciones) else len(contenido)
   271|    titulo = secciones[idx].group(1).strip()
   272|    texto = contenido[inicio:fin].strip()
   273|    # Limpiar caracteres especiales de Markdown que rompen Telegram
   274|    texto = re.sub(r"[_*\[\]()~`>#+\-=|{}.!]", "", texto)
   275|    if len(texto) > 3800:
   276|        texto = texto[:3777] + "..."
   277|    return f"📌 *{titulo}*\n\n{texto}"
   278|
   279|def buscar_contenido(termino: str, limite: int = 8) -> list[dict]:
   280|    """Busca en el índice (títulos) y contenido precargado. Sin escanear disco."""
   281|    termino_lower = termino.lower()
   282|    resultados = []
   283|
   284|    # 1. Buscar en títulos (más rápido)
   285|    for esp, dias in _INDICE.get("especialidades", {}).items():
   286|        for d in dias:
   287|            if termino_lower in d["titulo"].lower():
   288|                resultados.append({
   289|                    "especialidad": esp,
   290|                    "dia": d["dia"],
   291|                    "titulo": d["titulo"],
   292|                    "snippet": d["titulo"][:150],
   293|                })
   294|                if len(resultados) >= limite:
   295|                    return resultados
   296|
   297|    # 2. Buscar en contenido cacheados (días 1-30)
   298|    if len(resultados) < limite:
   299|        for clave, texto in _CACHE_CONTENIDOS.items():
   300|            if termino_lower in texto.lower():
   301|                esp, dia_str = clave.split(":")
   302|                dia = int(dia_str)
   303|                # Extraer snippet de la primera línea con match
   304|                for linea in texto.split("\n"):
   305|                    if termino_lower in linea.lower():
   306|                        resultados.append({
   307|                            "especialidad": esp,
   308|                            "dia": dia,
   309|                            "titulo": _INDICE.get("por_dia", {}).get(dia, [{}])[0].get("titulo", ""),
   310|                            "snippet": linea.strip()[:150],
   311|                        })
   312|                        break
   313|                if len(resultados) >= limite:
   314|                    return resultados
   315|
   316|    # 3. Solo si no hay suficientes resultados, escanear disco
   317|    if len(resultados) < limite:
   318|        from concurrent.futures import ThreadPoolExecutor
   319|        def escanear_archivo(entry):
   320|            if len(resultados) >= limite:
   321|                return []
   322|            try:
   323|                texto = Path(entry["path"]).read_text(encoding="utf-8", errors="ignore")
   324|                if termino_lower in texto.lower():
   325|                    for linea in texto.split("\n"):
   326|                        if termino_lower in linea.lower():
   327|                            return [{
   328|                                "especialidad": entry["esp"],
   329|                                "dia": entry["dia"],
   330|                                "titulo": entry["titulo"],
   331|                                "snippet": linea.strip()[:150],
   332|                            }]
   333|            except:
   334|                pass
   335|            return []
   336|
   337|        restantes = limite - len(resultados)
   338|        with ThreadPoolExecutor(max_workers=4) as pool:
   339|            todos = []
   340|            for esp, dias in _INDICE.get("especialidades", {}).items():
   341|                for d in dias:
   342|                    clave = f"{esp}:{d['dia']}"
   343|                    if clave not in _CACHE_CONTENIDOS:
   344|                        todos.append({"esp": esp, "dia": d["dia"], "titulo": d["titulo"], "path": d.get("path", "")})
   345|            for res in pool.map(escanear_archivo, todos):
   346|                resultados.extend(res)
   347|                if len(resultados) >= limite:
   348|                    break
   349|
   350|    return resultados[:limite]
   351|
   352|def obtener_dia_actual() -> int:
   353|    """Calcula el día actual desde el inicio."""
   354|    estado_path = CONTENIDO_DIR / ".estado.json"
   355|    if estado_path.exists():
   356|        try:
   357|            estado = json.loads(estado_path.read_text())
   358|            return estado.get("dia_actual", 1)
   359|        except Exception:
   360|            pass
   361|    inicio = datetime(2026, 5, 23, tzinfo=timezone.utc)
   362|    delta = datetime.now(timezone.utc) - inicio
   363|    return max(1, delta.days + 1)
   364|
   365|# ═══════════════════════════════════════════════════════════════════════
   366|# EXAMEN DIAGNÓSTICO
   367|# ═══════════════════════════════════════════════════════════════════════
   368|
   369|# Preguntas: 2 por especialidad = 20 (rápido), 4 por especialidad = 40 (completo)
   370|# Formato: {"id": N, "especialidad": "...", "pregunta": "...", "opciones": [...], "correcta": 0-3}
   371|
   372|DIAGNOSTICO_RAPIDO = [
   373|    # --- Medicina Interna (2 preguntas) ---
   374|    {"id": 1, "especialidad": "Medicina Interna",
   375|     "pregunta": "¿Cuál es el umbral diagnóstico de PAS para hipertensión según AHA/ACC 2017?",
   376|     "opciones": [">= 130 mmHg", ">= 140 mmHg", ">= 120 mmHg", ">= 150 mmHg"],
   377|     "correcta": 0},
   378|    {"id": 2, "especialidad": "Medicina Interna",
   379|     "pregunta": "¿Cuál es el tratamiento de primera línea en hipertensión arterial no complicada?",
   380|     "opciones": ["IECA/ARA II", "Betabloqueadores", "Diuréticos tiazídicos", "Calcioantagonistas"],
   381|     "correcta": 0},
   382|    # --- Cirugía General (2 preguntas) ---
   383|    {"id": 3, "especialidad": "Cirugía General",
   384|     "pregunta": "¿Cuál es la clasificación de heridas quirúrgicas según contaminación?",
   385|     "opciones": ["Clase I-IV (Limpia, Contaminada, Sucia, Infectada)", "Clase A-D", "Tipo 1-5", "Grado I-IV"],
   386|     "correcta": 0},
   387|    {"id": 4, "especialidad": "Cirugía General",
   388|     "pregunta": "¿Cuál es el antibiótico profiláctico más usado en cirugía abdominal?",
   389|     "opciones": ["Cefalotina", "Ceftriaxona", "Metronidazol", "Gentamicina"],
   390|     "correcta": 1},
   391|    # --- Pediatría (2 preguntas) ---
   392|    {"id": 5, "especialidad": "Pediatría",
   393|     "pregunta": "¿Cuál es la causa más común de fiebre sin foco en lactantes < 3 meses?",
   394|     "opciones": ["Infección urinaria", "Infección respiratoria viral", "Meningitis bacteriana", "Otitis media"],
   395|     "correcta": 0},
   396|    {"id": 6, "especialidad": "Pediatría",
   397|     "pregunta": "¿Cuál es el esquema de vacunación recomendado para la primera dosis de SRP?",
   398|     "opciones": ["12 meses", "6 meses", "18 meses", "Al nacer"],
   399|     "correcta": 0},
   400|    # --- Ginecología y Obstetricia (2 preguntas) ---
   401|    {"id": 7, "especialidad": "Ginecología y Obstetricia",
   402|     "pregunta": "¿Cuál es la prueba de tamizaje recomendada para cáncer cervicouterino en mujeres > 30 años?",
   403|     "opciones": ["Papanicolaou + VPH cada 5 años", "Papanicolaou anual", "Colposcopía cada 3 años", "VPH cada año"],
   404|     "correcta": 0},
   405|    {"id": 8, "especialidad": "Ginecología y Obstetricia",
   406|     "pregunta": "¿Cuál es la definición de preeclampsia?",
   407|     "opciones": ["PAS >= 140 mmHg + proteinuria > 300 mg/24h > 20 SDG", "PAS >= 130 mmHg + edema", "PAS >= 160 mmHg sin proteinuria", "PAS >= 140 mmHg > 12 SDG"],
   408|     "correcta": 0},
   409|    # --- Dermatología (2 preguntas) ---
   410|    {"id": 9, "especialidad": "Dermatología",
   411|     "pregunta": "¿Cuál es el tratamiento de primera línea para acné leve?",
   412|     "opciones": ["Peróxido de benzoilo + retinoides tópicos", "Doxiciclina oral", "Isotretinoína oral", "Corticoides tópicos"],
   413|     "correcta": 0},
   414|    {"id": 10, "especialidad": "Dermatología",
   415|     "pregunta": "¿Cuál es el signo clínico característico de la dermatitis atópica?",
   416|     "opciones": ["Prurito intenso + eccema en flexuras", "Descamación palmoplantar", "Vesículas en distribución dermatomal", "Pápulas eritematosas no pruriginosas"],
   417|     "correcta": 0},
   418|    # --- Oftalmología (2 preguntas) ---
   419|    {"id": 11, "especialidad": "Oftalmología",
   420|     "pregunta": "¿Cuál es la causa más frecuente de ceguera reversible en adultos?",
   421|     "opciones": ["Catarata", "Glaucoma", "Retinopatía diabética", "Degeneración macular"],
   422|     "correcta": 0},
   423|    {"id": 12, "especialidad": "Oftalmología",
   424|     "pregunta": "¿Cuál es la presión intraocular normal?",
   425|     "opciones": ["10-21 mmHg", "5-15 mmHg", "15-25 mmHg", "20-30 mmHg"],
   426|     "correcta": 0},
   427|    # --- Ortopedia (2 preguntas) ---
   428|    {"id": 13, "especialidad": "Ortopedia",
   429|     "pregunta": "¿Cuál es la fractura más frecuente en adultos mayores por osteoporosis?",
   430|     "opciones": ["Cadera (fémur proximal)", "Muñeca (Colles)", "Vértebra lumbar", "Húmero proximal"],
   431|     "correcta": 0},
   432|    {"id": 14, "especialidad": "Ortopedia",
   433|     "pregunta": "¿Cuál es la clasificación más usada para fracturas abiertas?",
   434|     "opciones": ["Gustilo-Anderson", "AO/OTA", "Neer", "Salter-Harris"],
   435|     "correcta": 0},
   436|    # --- Otorrinolaringología (2 preguntas) ---
   437|    {"id": 15, "especialidad": "Otorrinolaringología",
   438|     "pregunta": "¿Cuál es la causa más común de hipoacusia conductiva en niños?",
   439|     "opciones": ["Otitis media con efusión", "Tapón de cerumen", "Otosclerosis", "Colesteatoma"],
   440|     "correcta": 0},
   441|    {"id": 16, "especialidad": "Otorrinolaringología",
   442|     "pregunta": "¿Cuál es el tratamiento de elección para rinosinusitis bacteriana aguda?",
   443|     "opciones": ["Amoxicilina/Ácido clavulánico por 10-14 días", "Lavados nasales + AINEs", "Corticoides intranasales solos", "Azitromicina 3 días"],
   444|     "correcta": 0},
   445|    # --- Psiquiatría (2 preguntas) ---
   446|    {"id": 17, "especialidad": "Psiquiatría",
   447|     "pregunta": "¿Cuál es el fármaco de primera línea para trastorno depresivo mayor moderado?",
   448|     "opciones": ["ISRS (Fluoxetina, Sertralina)", "Benzodiacepinas", "Antipsicóticos atípicos", "Litio"],
   449|     "correcta": 0},
   450|    {"id": 18, "especialidad": "Psiquiatría",
   451|     "pregunta": "¿Cuál es el síntoma cardinal del trastorno de ansiedad generalizada?",
   452|     "opciones": ["Preocupación excesiva e incontrolable", "Ataques de pánico recurrentes", "Miedo a situaciones sociales", "Pensamientos obsesivos"],
   453|     "correcta": 0},
   454|    # --- Urología (2 preguntas) ---
   455|    {"id": 19, "especialidad": "Urología",
   456|     "pregunta": "¿Cuál es el marcador tumoral usado para tamizaje de cáncer de próstata?",
   457|     "opciones": ["PSA (Antígeno Prostático Específico)", "AFP", "CA-125", "CEA"],
   458|     "correcta": 0},
   459|    {"id": 20, "especialidad": "Urología",
   460|     "pregunta": "¿Cuál es el tratamiento de primera línea para infección urinaria no complicada en mujeres?",
   461|     "opciones": ["Fosfomicina trometamol dosis única", "Ciprofloxacino 7 días", "Ceftriaxona IM", "Nitrofurantoína 10 días"],
   462|     "correcta": 0},
   463|]
   464|
   465|# 40 preguntas: las 20 anteriores + 2 más por especialidad
   466|DIAGNOSTICO_COMPLETO = DIAGNOSTICO_RAPIDO + [
   467|    # Medicina Interna +2
   468|    {"id": 21, "especialidad": "Medicina Interna",
   469|     "pregunta": "En diabetes tipo 2, ¿cuál es la meta de HbA1c según guías ADA?",
   470|     "opciones": ["< 7%", "< 6.5%", "< 8%", "< 7.5%"],
   471|     "correcta": 0},
   472|    {"id": 22, "especialidad": "Medicina Interna",
   473|     "pregunta": "¿Cuál es la escala de riesgo cardiovascular más usada en atención primaria?",
   474|     "opciones": ["SCORE / Framingham", "APACHE II", "SOFA", "CHADS2-VASc"],
   475|     "correcta": 0},
   476|    # Cirugía General +2
   477|    {"id": 23, "especialidad": "Cirugía General",
   478|     "pregunta": "¿Cuál es el signo clásico de apendicitis aguda?",
   479|     "opciones": ["Dolor en FID que migra desde epigastrio", "Dolor en epigastrio irradiado a espalda", "Dolor en hipocondrio derecho", "Dolor lumbar bilateral"],
   480|     "correcta": 0},
   481|    {"id": 24, "especialidad": "Cirugía General",
   482|     "pregunta": "¿Cuándo está indicado el cierre primario diferido de una herida?",
   483|     "opciones": ["Heridas contaminadas > 6 horas", "Heridas limpias < 6 horas", "Heridas faciales", "Heridas por arma blanca sin contaminación"],
   484|     "correcta": 0},
   485|    # Pediatría +2
   486|    {"id": 25, "especialidad": "Pediatría",
   487|     "pregunta": "¿Cuál es la reanimación inicial en paro cardíaco pediátrico?",
   488|     "opciones": ["RCP 15:2 + desfibrilación si FV", "RCP 30:2 + vía aérea avanzada", "Solo compresiones 100-120/min", "Adrenalina inmediata antes de RCP"],
   489|     "correcta": 0},
   490|    {"id": 26, "especialidad": "Pediatría",
   491|     "pregunta": "¿Cuál es tamiz metabólico neonatal obligatorio en México?",
   492|     "opciones": ["Hipotiroidismo + Fenilcetonuria + Hiperplasia suprarrenal", "Fibrosis quística", "Anemia falciforme", "Todos los anteriores"],
   493|     "correcta": 0},
   494|    # Ginecología +2
   495|    {"id": 27, "especialidad": "Ginecología y Obstetricia",
   496|     "pregunta": "¿Cuál es la dosis de MgSO4 para preeclampsia severa?",
   497|     "opciones": ["4g IV choque + 1g/h mantenimiento", "2g IV choque + 0.5g/h", "6g IM cada 4h", "10g IV lento"],
   498|     "correcta": 0},
   499|    {"id": 28, "especialidad": "Ginecología y Obstetricia",
   500|     "pregunta": "¿Cuál es la clasificación de hemorragia obstétrica?",
   501|