#!/usr/bin/env python3
"""
c365_notify.py — Envía recordatorios programados de Contenido365.

Llamado por cron del sistema en cada hora de publicación.
Lee la BD del bot para identificar usuarios con notificaciones activadas.
"""
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN_C365", "REEMPLAZA_CON_TU_TOKEN")
CONTENIDO_DIR = Path.home() / "Documents" / "misdocs" / "contenido_365"
DB_PATH = Path.home() / ".hermes" / "scripts" / "c365_bot.db"

SECCIONES_POR_HORA = {
    8: "📖 Definición + Epidemiología",
    10: "📖 Factores de Riesgo + Fisiopatología",
    12: "📖 Diagnóstico + Escalas",
    14: "📖 Tratamiento",
    16: "📖 Prevención + Puntos Clave",
    18: "📋 Parte A — Preguntas 1-5",
    20: "📋 Parte A — Preguntas 6-10",
    22: "📋 Parte B — Casos Clínicos",
}

def obtener_dia_actual() -> int:
    estado_path = CONTENIDO_DIR / ".estado.json"
    if estado_path.exists():
        try:
            return json.loads(estado_path.read_text()).get("dia_actual", 1)
        except Exception:
            pass
    inicio = datetime(2026, 5, 23, tzinfo=timezone.utc)
    return max(1, (datetime.now(timezone.utc) - inicio).days + 1)

def usuarios_con_notificaciones() -> list[int]:
    conn = sqlite3.connect(str(DB_PATH))
    c = conn.execute("SELECT user_id FROM usuarios WHERE notificaciones=1")
    rows = [r[0] for r in c.fetchall()]
    conn.close()
    return rows

def main():
    hora = datetime.now(timezone.utc).astimezone().hour
    if hora not in SECCIONES_POR_HORA:
        return

    texto = (
        f"📚 *Recordatorio Contenido365*\n"
        f"Día {obtener_dia_actual()}/365\n\n"
        f"Ahora: {SECCIONES_POR_HORA[hora]}\n\n"
        f"Usa /menu para explorar o /dia {obtener_dia_actual()} para ver el día completo."
    )

    usuarios = usuarios_con_notificaciones()
    if not usuarios:
        return

    import httpx
    for uid in usuarios:
        try:
            r = httpx.post(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                json={"chat_id": uid, "text": texto, "parse_mode": "Markdown"},
                timeout=15,
            )
            if not r.json().get("ok"):
                print(f"Error {uid}: {r.json().get('description')}", file=sys.stderr)
        except Exception as e:
            print(f"Error {uid}: {e}", file=sys.stderr)

    print(f"✅ {len(usuarios)} usuarios notificados (hora {hora})")

if __name__ == "__main__":
    main()
