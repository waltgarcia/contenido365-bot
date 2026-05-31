# Arquitectura

## Vision General

Contenido365 Bot es un bot de Telegram que proporciona acceso a una biblioteca de 365 archivos de contenido clinico organizado por especialidades. El sistema consta de tres componentes principales que se ejecutan de forma independiente.

## Componentes

### 1. Servicio Principal (c365_bot_main.py)

Servicio systemd que se ejecuta 24/7. Utiliza python-telegram-bot para mantener una conexion de long polling con Telegram y responder a los comandos de los usuarios.

**Flujo de inicio:**
1. Carga el archivo .env con el token del bot.
2. Inicializa la base de datos SQLite.
3. Carga el indice de contenido en memoria (~779 KB para 365 archivos).
4. Registra los comandos del bot en Telegram via setMyCommands API.
5. Inicia el loop de polling para recibir mensajes.

**Manejo de mensajes:**
- Los comandos son atendidos por handlers especificos (CommandHandler).
- Los botones inline son atendidos por un callback handler central que dirige segun el prefijo del callback_data.
- Los mensajes de texto sin comando son redirigidos al flujo de captura de comentarios si el usuario esta en modo "esperando comentario".

### 2. Sistema de Notificaciones (c365_notify.py)

Script independiente invocado por cron del sistema en horarios fijos. Consulta la base de datos del bot para identificar usuarios con notificaciones activadas y les envia un recordatorio via Telegram API.

**Horarios de envio:**
- 8:00 - Definicion + Epidemiologia
- 10:00 - Factores de Riesgo + Fisiopatologia
- 12:00 - Diagnostico + Escalas
- 14:00 - Tratamiento
- 16:00 - Prevencion + Puntos Clave
- 18:00 - Parte A (Preguntas 1-5)
- 20:00 - Parte A (Preguntas 6-10)
- 22:00 - Parte B (Casos Clinicos)

### 3. Indice de Contenido (build_index.py)

Script de construccion que escanea el directorio de contenido y genera un archivo .indice.json. Este indice incluye:
- Mapa de especialidad -> lista de dias con titulos y rutas.
- Mapa de dia -> especialidades que lo contienen.
- Cache de contenido para los primeros 30 dias (los mas consultados).

## Base de Datos

SQLite ubicado en data/c365_bot.db.

### Esquema

**usuarios**
- user_id (INTEGER, PK)
- nombre (TEXT)
- created_at (REAL)
- last_active (REAL)
- notificaciones (INTEGER, DEFAULT 0)

**examenes**
- id (INTEGER, PK AUTOINCREMENT)
- user_id (INTEGER)
- fecha (REAL)
- tipo (TEXT) -- 'rapido' o 'completo'
- total_preguntas (INTEGER)
- aciertos (INTEGER)
- resultado (TEXT) -- JSON con detalle por especialidad

**progreso**
- user_id (INTEGER)
- especialidad (TEXT)
- ultimo_dia (INTEGER)
- PK (user_id, especialidad)

**comentarios**
- id (INTEGER, PK AUTOINCREMENT)
- user_id (INTEGER)
- nombre (TEXT)
- username (TEXT)
- texto (TEXT)
- fecha (REAL)
- leido (INTEGER, DEFAULT 0)

## Preguntas del Diagnostico

El banco de preguntas esta definido directamente en c365_bot_main.py como dos listas:

- DIAGNOSTICO_RAPIDO: 20 preguntas (2 por especialidad)
- DIAGNOSTICO_COMPLETO: 40 preguntas (4 por especialidad)

Cada pregunta tiene: id, especialidad, pregunta, opciones (4), y el indice de la respuesta correcta.

## Modelo de Datos en Memoria

Para evitar lecturas de disco en cada interaccion, el bot carga al inicio un indice JSON con la estructura completa del contenido:

```python
_INDICE = {
    "especialidades": {
        "Medicina Interna": [{"dia": 1, "titulo": "...", "path": "..."}, ...],
        ...
    },
    "por_dia": {
        1: [{"esp": "Medicina Interna", "titulo": "...", "path": "..."}, ...],
        ...
    },
    "cache": {
        "Medicina Interna:1": "contenido del dia 1...",
        ...
    },
    "total_archivos": 365
}
```
