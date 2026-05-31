# Guia de Instalacion

## Requisitos

- Python 3.10 o superior
- pip (gestor de paquetes de Python)
- Acceso a internet para conectar con Telegram API
- Token de bot de Telegram (obtener de @BotFather)

## Instalacion

### 1. Clonar el repositorio

```bash
git clone https://github.com/waltgarcia/contenido365-bot
cd contenido365-bot
```

### 2. Entorno virtual (recomendado)

```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Instalar dependencias

```bash
pip install -r requirements.txt
```

### 4. Configurar token

```bash
cp .env.example .env
```

Editar .env y reemplazar `tu_token_aqui` con el token obtenido de @BotFather:

```
TELEGRAM_BOT_TOKEN_C365=123456789:ABCdefGHIjklMNOpqrsTUVwxyz
```

### 5. Preparar contenido

El bot requiere acceso a los archivos de contenido en formato markdown (.md), organizados en subdirectorios por especialidad medica. Cada archivo debe seguir el formato:

```
001_Nombre_del_Tema.md
```

Estructura esperada:

```
contenido_365/
  Medicina Interna/
    001_Hipertension_Arterial.md
    002_Diabetes_Mellitus.md
    ...
  Cirugia General/
    001_Apendicitis.md
    ...
  ...
```

La ruta por defecto es `~/Documents/misdocs/contenido_365/`. Para cambiarla, modificar la variable `CONTENIDO_DIR` en el codigo fuente.

### 6. Construir indice

```bash
python scripts/build_index.py
```

### 7. Iniciar el bot

```bash
python src/c365_bot_main.py
```

## Instalacion como Servicio systemd

Para que el bot inicie automaticamente al arrancar el sistema y se reinicie si falla:

```bash
# Copiar archivo de servicio
cp config/c365-bot.service ~/.config/systemd/user/

# Ajustar rutas en el archivo (usuario, directorio del proyecto)
# Editar ~/.config/systemd/user/c365-bot.service

# Recargar systemd
systemctl --user daemon-reload

# Habilitar e iniciar
systemctl --user enable c365-bot
systemctl --user start c365-bot

# Verificar estado
systemctl --user status c365-bot
```

## Programar Notificaciones

Las notificaciones se envian mediante cron del sistema (no internamente en el bot, para evitar dependencias extra):

```bash
# Editar crontab
crontab -e

# Agregar linea para ejecutar cada 2 horas de 8:00 a 22:00
0 8,10,12,14,16,18,20,22 * * * /ruta/completa/a/venv/bin/python3 /ruta/completa/a/src/c365_notify.py
```

## Notas de Seguridad

- El archivo .env contiene el token del bot. No debe compartirse ni subirse al repositorio.
- El .gitignore ya excluye .env, *.db y otros archivos sensibles.
- Si el bot se despliega en un servidor compartido, asegurarse de que los permisos del archivo .env sean restrictivos (chmod 600).

## Solucion de Problemas

**El bot no responde:**
- Verificar que el token en .env sea correcto.
- Verificar que el servicio systemd este activo: `systemctl --user status c365-bot`.
- Revisar logs: `journalctl --user -u c365-bot -n 50`.

**Error de conexion con Telegram:**
- Verificar conectividad a internet.
- Verificar que api.telegram.org sea accesible.

**El indice no se carga:**
- Ejecutar `python scripts/build_index.py` manualmente.
- Verificar que los archivos de contenido existan en CONTENIDO_DIR.
