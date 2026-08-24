# Bot de Discord — Guía del proyecto

Bot de moderación, seguridad, música y utilidades con `discord.py` (comandos slash).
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
│   ├── guild_config.py  # GuildConfig y GuildConfigStore (config por guild)
│   ├── warnings.py      # WarningRecord y WarningsStore
│   ├── reaction_roles.py # ReactionRoleStore (roles por reacción/botón)
│   └── polls.py         # PollStore (encuestas activas)
├── cogs/
│   ├── autorole.py      # /autorole: rol automático al entrar
│   ├── embed.py         # /embed (admin)
│   ├── events.py        # Welcome, Leave, Logs (eventos)
│   ├── health.py        # /ping
│   ├── information.py   # /help dinámico, /botinfo, /serverinfo, /userinfo
│   ├── moderation.py    # warns, kick, ban, mute, clear, timeout, slowmode
│   ├── music.py         # /play, /pause, /resume, /skip, /stop, /queue, etc.
│   ├── polls.py         # /poll, /poll_close, /poll_results
│   ├── reaction_roles.py # /roles, /roles_remove, /roles_list (botones)
│   ├── security.py      # /security: AutoMod, anti-spam, anti-raid, invites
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
- Autoroles: rol automático y activación por guild.
- Protección de invitaciones: modo (`log`/`block`/`whitelist`) y lista blanca.

Para configurarlo en Discord: `/setup` (estado) y `/config` (grupo).

## Persistencia

Los datos se guardan en `BOT_DATA_DIR` si está definido; si no, en
`bot/data/` (ignorado por git). Cada archivo JSON usa escritura atómica
(`os.replace`) y bloqueo por proceso, por lo que es seguro reiniciar el bot.

Archivos de persistencia:
- `guild_config.json` — Configuración por servidor (canales, roles, automod, etc.)
- `warnings.json` — Advertencias por usuario/servidor
- `reaction_roles.json` — Configuración de mensajes con roles por botón
- `polls.json` — Encuestas activas con votos

> Nota para hosting efímero (Render free, Replit): el disco no es persistente.
> Para datos duraderos, monta un volumen o apunta `BOT_DATA_DIR` a almacenamiento
> persistente.

## Comandos

### Información
| Comando | Descripción |
| --- | --- |
| `/ping` | Latencia del bot |
| `/help` | Ayuda dinámica con menú de categorías |
| `/botinfo` `/serverinfo` `/userinfo` | Información del bot, servidor y usuarios |

### Administración
| Comando | Descripción |
| --- | --- |
| `/embed` | Enviar un embed personalizado (admin) |
| `/setup` | Estado real de la configuración del servidor |
| `/welcome` `/leave` `/logs` | Canales y activación de cada sistema |
| `/config` | Grupo: `system`, `mute_role`, `welcome_message`, `leave_message`, `clear_channel` |

### Moderación
| Comando | Descripción |
| --- | --- |
| `/warn` `/warnings` `/clearwarnings` | Warns persistentes por usuario |
| `/kick` `/ban` `/unban` | Expulsar, banear, desbanear |
| `/mute` `/unmute` | Silenciar con rol configurado |
| `/clear` | Borrar mensajes del canal |
| `/timeout` `/untimeout` | Silencio temporal de Discord |
| `/slowmode` | Modo lento del canal |

### Seguridad
| Comando | Descripción |
| --- | --- |
| `/security status` | Estado de seguridad del servidor |
| `/security automod` | Activar/desactivar AutoMod |
| `/security words` | Palabras prohibidas |
| `/security spam` | Límite de spam |
| `/security mentions` | Límite de menciones |
| `/security links` | Bloquear/enlace enlaces |
| `/security anti_raid` | Detección de entradas masivas |
| `/security invites enable/disable` | Protección de invitaciones |
| `/security invites mode` | Modo: `log`, `block`, `whitelist` |
| `/security invites whitelist` | Gestionar códigos permitidos |
| `/security invites logs` | Ver invitaciones activas |

### Autoroles
| Comando | Descripción |
| --- | --- |
| `/autorole set <rol>` | Asignar rol automáticamente a nuevos miembros |
| `/autorole remove` | Desactivar el autorol |
| `/autorole info` | Ver configuración actual |

### Reaction Roles (botones)
| Comando | Descripción |
| --- | --- |
| `/roles` | Crear mensaje con botones para asignar roles |
| `/roles_remove` | Eliminar un mensaje de reaction roles |
| `/roles_list` | Ver todos los reaction roles configurados |

### Música
| Comando | Descripción |
| --- | --- |
| `/play` | Reproducir canción o buscar en YouTube |
| `/pause` `/resume` | Pausar/reanudar reproducción |
| `/skip` | Saltar a la siguiente canción |
| `/stop` | Detener y limpiar cola |
| `/queue` | Ver la cola de reproducción |
| `/nowplaying` | Ver la canción actual |
| `/volume` | Ajustar volumen (0-100) |
| `/loop` | Activar/desactivar loop |
| `/shuffle` | Activar/desactivar shuffle |
| `/remove` | Eliminar canción de la cola |
| `/clearqueue` | Limpiar toda la cola |

### Encuestas
| Comando | Descripción |
| --- | --- |
| `/poll` | Crear encuesta con botones de votación |
| `/poll_close` | Cerrar una encuesta activa |
| `/poll_results` | Ver resultados de una encuesta |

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

- **Server Members Intent** (welcome/leave/autoroles).
- **Message Content Intent** (AutoMod sobre contenido).
- **View Audit Log** (identificar kicks y moderadores).

## Dependencias

- `discord.py==2.7.1` — Framework principal
- `yt-dlp>=2024.1.0` — Extracción de audio para música
- `PyNaCl>=1.5.0` — Encriptación de voz (requerido por discord.py)
- `audioop-lts>=1.0.0` — Compatibilidad de audio en Python 3.13+

Para música se requiere **FFmpeg** instalado en el sistema.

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
5. Para música: instala FFmpeg en el comando de build.

El cliente reconecta automáticamente; además `bot/main.py` reintenta la sesión
con espera incremental y cierra de forma limpia ante `SIGINT`/`SIGTERM`.