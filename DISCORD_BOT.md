# Base profesional del bot de Discord

La base del bot está en `bot/` y usa `discord.py` con comandos slash. El token
no aparece en el código: el proceso solo lee la variable `DISCORD_TOKEN`.

## Estructura

```text
bot/
├── __main__.py          # Permite ejecutar: python -m bot
├── main.py              # Arranque, apagado y reintentos del proceso
├── client.py            # Cliente Discord, carga de Cogs y sincronización
├── config.py            # Configuración validada desde el entorno
├── logging_config.py    # Logs en stdout para Replit/Render
└── cogs/
    ├── __init__.py
    ├── embed.py         # Comando administrativo /embed
    ├── events.py        # Welcome, Leave y auditoría pública
    ├── health.py        # Comando slash /ping de comprobación
    └── information.py   # Comandos de ayuda e información
```

Cada bloque de comandos nuevo debe vivir en un archivo independiente dentro
de `bot/cogs/`. Se cargará automáticamente sin modificar el núcleo.

Las funciones compartidas para crear y validar embeds viven en
`bot/utils/embeds.py`, para poder reutilizarlas en anuncios, bienvenidas y
logs.

## Canales de eventos

Los canales de Welcome, Leave y Logs se configuran por defecto en
`bot/config.py` y pueden sobrescribirse con variables de entorno:

- `WELCOME_CHANNEL_ID`: `1532953323890675804`
- `LEAVE_CHANNEL_ID`: `1532953418929537195`
- `LOGS_CHANNEL_ID`: `1533257301526319175`
- `MUTE_ROLE_ID`: `1534947710329815234`

Para recibir entradas, salidas, baneos y eventos completos de mensajes,
habilita en Discord Developer Portal los intents privilegiados **Server Members
Intent** y **Message Content Intent**. El bot también necesita permisos para
ver y enviar mensajes en los tres canales y, si se quieren identificar kicks y
moderadores, **View Audit Log**.

Los warns no tienen un evento nativo de Discord. El Cog expone `log_warn()` para
que el futuro módulo de moderación registre los warns en el mismo formato que
los bans, kicks y mutes.

## Moderación

El módulo `bot/cogs/moderation.py` contiene `/warn`, `/kick`, `/ban`, `/unban`,
`/mute`, `/unmute` y `/clear`. Cada acción valida permisos, jerarquía de roles,
razón obligatoria cuando corresponde y publica un embed de auditoría en
`LOGS_CHANNEL_ID`.

El rol indicado por `MUTE_ROLE_ID` debe existir y estar por debajo del rol más
alto del bot. El bot también necesita los permisos de Discord correspondientes
para expulsar, banear, gestionar roles y borrar mensajes.

## Variables de entorno

### Replit

El secreto `DISCORD_TOKEN` ya está configurado de forma segura. Para desarrollo
local, usa `.env.example` como referencia, pero no guardes el valor real en
archivos del proyecto.

Opcionales:

- `DISCORD_GUILD_ID`: ID del servidor de pruebas. Con esta variable, los
  comandos aparecen casi al instante en ese servidor.
- `LOG_LEVEL`: `DEBUG`, `INFO`, `WARNING` o `ERROR`.

### Ejecución local

```bash
export DISCORD_TOKEN="tu_token_fuera_del_código"
python -m bot
```

No se usa un archivo `.env` automáticamente para evitar que un token termine
siendo leído o subido por accidente.

## Discord Developer Portal

Al crear el enlace de instalación, selecciona los scopes:

- `bot`
- `applications.commands`

La base usa intents mínimos y no necesita activar intents privilegiados para
los comandos slash iniciales. Si un comando futuro necesita leer mensajes,
miembros o presencia, se añadirá únicamente el intent necesario y se documentará.

## Render u otro hosting 24/7

`render.yaml` ya define un **Background Worker**. En el hosting:

1. Conecta el repositorio.
2. Agrega `DISCORD_TOKEN` desde la sección de variables/secretos.
3. Usa `requirements.txt` para instalar dependencias.
4. El comando de inicio es `python -m bot`.

El cliente de `discord.py` intenta reconectar automáticamente. Además, el
proceso tiene un bucle de recuperación con espera incremental para volver a
iniciar la sesión si ocurre un fallo inesperado.

## Comprobación inicial

Con el secreto disponible, ejecuta el bot y usa `/ping`. Todas las respuestas
incluidas en esta base están en español.