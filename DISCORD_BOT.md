# Bot de Discord — Guía del proyecto

Bot de moderación, seguridad y utilidades con `discord.py` (comandos slash).
El token nunca aparece en el código: el proceso solo lee `DISCORD_TOKEN`.

## Estructura

```text
main.py                  # Punto de entrada: delega en bot.main.main()
bot/
├── __main__.py          # Permite ejecutar: python -m bot
├── main.py              # Arranque, apagado (SIGINT/SIGTERM) y reintentos
├── client.py            # DiscordBot: carga de cogs, sync y registro de errores
├── config.py            # Settings del proceso (solo variables de entorno)
├── logging_config.py    # Logs en stdout para Render/Replit
├── storage/             # Persistencia JSON aislada por servidor
│   ├── base.py          # AtomicJsonStore + default_data_dir()
│   ├── guild_config.py  # GuildConfig y GuildConfigStore
│   └── warnings.py      # WarningRecord y WarningsStore
├── cogs/
│   ├── embed.py         # /embed (admin)
│   ├── events.py        # Welcome, Leave, Logs (eventos)
│   ├── health.py        # /ping
│   ├── information.py   # /help dinámico, /botinfo, /serverinfo, /userinfo
│   ├── moderation.py    # warns, kick, ban, mute, clear, timeout, slowmode
│   ├── security.py      # /security: AutoMod, anti-spam, anti-raid
│   ├── server_config.py # /welcome /leave /logs + grupo /config
│   └── setup.py         # /setup: estado real del servidor
└── utils/
    ├── embeds.py        # Construcción centralizada de embeds
    ├── logging.py       # send_log, is_staff, notify_user
    └── safe.py          # safe_listener para eventos
tests/                   # Suite pytest (32 tests)
```

Cada bloque de comandos vive en un archivo dentro de `bot/cogs/` y se carga
automáticamente sin tocar el núcleo.

## Configuración por servidor

Todo lo que depende de cada servidor vive en `GuildConfig` (persistido en JSON),
no en variables globales. Esto garantiza aislamiento total entre guilds:

- Canales de `welcome`, `leave` y `logs` (activables/desactivables).
- Rol de mute (`mute_role_id`).
- AutoMod: palabras prohibidas, límites de spam, menciones y enlaces.
- Anti-raid: umbral de entradas, ventana y acción (`none`/`kick`/`timeout`).

Para configurarlo en Discord: `/setup` (estado) y `/config` (grupo).

## Persistencia

Los datos se guardan en `BOT_DATA_DIR` si está definido; si no, en
`bot/data/` (ignorado por git). Cada archivo JSON usa escritura atómica
(`os.replace`) y bloqueo por proceso, por lo que es seguro reiniciar el bot.

> Nota para hosting efímero (Render free, Replit): el disco no es persistente.
> Para datos duraderos, monta un volumen o apunta `BOT_DATA_DIR` a almacenamiento
> persistente.

## Comandos

| Comando | Descripción |
| --- | --- |
| `/ping` | Latencia del bot |
| `/help` | Ayuda dinámica con menú de categorías |
| `/botinfo` `/serverinfo` `/userinfo` | Información |
| `/embed` | Enviar un embed personalizado (admin) |
| `/setup` | Estado real de la configuración del servidor |
| `/welcome` `/leave` `/logs` | Canales y activación de cada sistema |
| `/config` | Grupo: `system`, `mute_role`, `welcome_message`, `leave_message`, `clear_channel` |
| `/warn` `/warnings` `/clearwarnings` | Warns persistentes |
| `/kick` `/ban` `/unban` `/mute` `/unmute` `/clear` | Moderación |
| `/timeout` `/untimeout` `/slowmode` | Moderación temporal |
| `/security` | Grupo: `status`, `automod`, `words`, `spam`, `mentions`, `links`, `anti_raid` |

## Variables de entorno

| Variable | Obligatoria | Descripción |
| --- | --- | --- |
| `DISCORD_TOKEN` | Sí | Token del bot (nunca commitear) |
| `DISCORD_GUILD_ID` | No | Sync instantánea de comandos en ese servidor |
| `LOG_LEVEL` | No | `DEBUG`, `INFO`, `WARNING`, `ERROR` (default `INFO`) |
| `BOT_DATA_DIR` | No | Ruta de persistencia (default `bot/data/`) |
| `RECONNECT_INITIAL_DELAY` | No | Espera inicial entre reintentos (default `5.0`) |
| `RECONNECT_MAX_DELAY` | No | Espera máxima (default `60.0`) |

## Intents

El bot necesita en Discord Developer Portal:

- **Server Members Intent** (welcome/leave).
- **Message Content Intent** (AutoMod sobre contenido).
- **View Audit Log** (identificar kicks y moderadores).

## Ejecución local

```bash
export DISCORD_TOKEN="tu_token_fuera_del_código"
python -m bot
```

No se lee `.env` automáticamente para evitar filtrar el token.

## Pruebas

```bash
python -m pip install -e ".[dev]"
python -m pytest tests/
```

Los tests cubren almacenamiento aislado, persistencia, AutoMod, anti-spam,
anti-raid, carga de cogs y comandos registrados. No requieren conexión real.

## Render u otro hosting 24/7

`render.yaml` define un **Background Worker** con `python -m bot`. En el hosting:

1. Conecta el repositorio.
2. Define `DISCORD_TOKEN` como secreto.
3. Instala dependencias con `requirements.txt`.
4. Comando de inicio: `python -m bot`.

El cliente reconecta automáticamente; además `bot/main.py` reintenta la sesión
con espera incremental y cierra de forma limpia ante `SIGINT`/`SIGTERM`.