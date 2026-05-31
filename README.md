# Contenido365 Bot

| Bot de Telegram para acceder a 365 dias de contenido clinico organizado por especialidades medicas. Incluye examen diagnostico, busqueda de contenido y notificaciones programadas.

## Como usar

La forma mas facil de usar Contenido365 es como usuario final:

1. Abre Telegram y busca el bot **@contenido365_bot**
2. Envia **/start** para recibir las instrucciones iniciales
3. Usa **/menu** para navegar el contenido por especialidad medica, o **/dia 1** para ir directamente a un dia especifico

No requiere instalacion, registro ni configuracion. Funciona en cualquier dispositivo con Telegram (movil, escritorio o web).

## Funcionalidades

- **Navegacion por especialidades** -- Accede al contenido de 10 especialidades medicas: Medicina Interna, Cirugia General, Pediatria, Ginecologia, Dermatologia, Oftalmologia, Ortopedia, Otorrinolaringologia, Psiquiatria y Urologia.
- **Examen diagnostico** -- Evalua conocimientos con 20 o 40 preguntas de opcion multiple. Al finalizar, muestra un ranking de rendimiento por especialidad para identificar areas de oportunidad.
- **Busqueda de contenido** -- Busca por palabra clave en los 365 archivos del programa.
- **Notificaciones opcionales** -- Los usuarios pueden activar recordatorios diarios para recibir el contenido programado a lo largo del dia.
- **Perfil de usuario** -- Cada usuario tiene su propio historial de examenes y progreso.
- **Comentarios al creador** -- Los usuarios pueden enviar sugerencias o reportes que quedan almacenados para su revision.

## Comandos

| Comando | Descripcion |
|---------|-------------|
| /start | Mensaje de bienvenida e instrucciones |
| /menu | Navegar contenido por especialidad |
| /dia [N] | Ir al dia especifico (ej: /dia 7) |
| /buscar [termino] | Buscar en todo el contenido |
| /diagnostico | Iniciar examen diagnostico |
| /perfil | Ver progreso y resultados |
| /hoy | Contenido del dia actual |
| /notificaciones | Activar o desactivar recordatorios diarios |
| /comentario | Enviar sugerencia al creador |
| /cancelar | Cancelar operacion actual |

## Arquitectura

El bot corre como un servicio systemd independiente. No interfiere con otros procesos.

```
Bot de Telegram (@contenido365_bot)
        |
    c365_bot_main.py (servicio systemd, 24/7)
        |                        |
    SQLite (perfiles,     Indice en memoria
    examenes,             (365 archivos indexados)
    comentarios)
        |
    System cron --> c365_notify.py (recordatorios diarios)
```

### Componentes

- **c365_bot_main.py** -- Servicio principal del bot. Corre como proceso systemd. Responde comandos, maneja la navegacion inline y los examenes diagnosticos.
- **c365_notify.py** -- Script invocado por cron del sistema a las 8, 10, 12, 14, 16, 18, 20 y 22 horas. Envia recordatorios del dia a usuarios que activaron notificaciones.
- **build_index.py** -- Construye el indice JSON de los 365 archivos de contenido para carga rapida en memoria.

### Base de datos

SQLite con las siguientes tablas:

- **usuarios** -- Datos de perfil y preferencia de notificaciones.
- **examenes** -- Resultados de examenes diagnosticos por usuario.
- **progreso** -- Ultimo dia consultado por especialidad.
- **comentarios** -- Retroalimentacion enviada por usuarios.

## Requisitos

- Python 3.10+
- python-telegram-bot >= 20.0
- httpx >= 0.27

## Instalacion Rapida

```bash
# Clonar repositorio
git clone https://github.com/waltgarcia/contenido365-bot
cd contenido365-bot

# Instalar dependencias
pip install -r requirements.txt

# Configurar token de bot
cp .env.example .env
# Editar .env con el token de @BotFather

# Construir indice de contenido
python scripts/build_index.py

# Iniciar el bot
python src/c365_bot_main.py
```

### Instalacion como servicio systemd

```bash
cp config/c365-bot.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable c365-bot
systemctl --user start c365-bot
```

### Programar notificaciones (cron)

```bash
crontab -e
# Agregar:
0 8,10,12,14,16,18,20,22 * * * /usr/bin/python3 /ruta/a/c365_notify.py
```

## Licencia

MIT
