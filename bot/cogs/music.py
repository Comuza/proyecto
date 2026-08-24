"""Sistema de música con cola de reproducción por servidor."""

from __future__ import annotations

import asyncio
import logging
import random
import re
from dataclasses import dataclass, field
from typing import Any

import discord
import yt_dlp
from discord import app_commands
from discord.ext import commands

from bot.utils.embeds import build_embed, error_embed, success_embed, warning_embed
from bot.utils.safe import safe_listener

logger = logging.getLogger("discord_bot.cogs.music")

_YDL_OPTS = {
    "format": "bestaudio/best",
    "noplaylist": True,
    "quiet": True,
    "no_warnings": True,
    "default_search": "ytsearch",
    "source_address": "0.0.0.0",
}

_FFMPEG_OPTIONS = {
    "before_options": "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
    "options": "-vn",
}

SEARCH_QUERY = re.compile(r"^(https?://|www\.)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Track:
    url: str
    title: str
    duration: int
    requester_id: int
    requester_name: str
    webpage_url: str = ""


@dataclass
class GuildPlayer:
    guild_id: int
    queue: list[Track] = field(default_factory=list)
    current: Track | None = None
    volume: float = 0.5
    loop: bool = False
    shuffle: bool = False
    vc: discord.VoiceClient | None = None
    _disconnect_task: asyncio.Task[None] | None = None

    def clear(self) -> None:
        self.queue.clear()
        self.current = None
        self.loop = False
        self.shuffle = False


class Music(commands.Cog):
    """Comandos de música con cola por servidor."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._players: dict[int, GuildPlayer] = {}

    def _get_player(self, guild_id: int) -> GuildPlayer:
        if guild_id not in self._players:
            self._players[guild_id] = GuildPlayer(guild_id=guild_id)
        return self._players[guild_id]

    def _format_duration(self, seconds: int) -> str:
        if seconds <= 0:
            return "0:00"
        mins, secs = divmod(seconds, 60)
        hours, mins = divmod(mins, 60)
        if hours:
            return f"{hours}:{mins:02d}:{secs:02d}"
        return f"{mins}:{secs:02d}"

    async def _extract_info(self, query: str) -> dict[str, Any] | None:
        loop = asyncio.get_running_loop()

        def _extract() -> dict[str, Any] | None:
            try:
                with yt_dlp.YoutubeDL(_YDL_OPTS) as ydl:
                    info = ydl.extract_info(query, download=False)
                    if info is None:
                        return None
                    if "entries" in info:
                        info = info["entries"][0]
                    return info
            except yt_dlp.utils.DownloadError:
                return None
            except Exception:
                logger.exception("Error al extraer info de audio.")
                return None

        return await loop.run_in_executor(None, _extract)

    async def _get_audio_url(self, url: str) -> str | None:
        loop = asyncio.get_running_loop()

        def _extract() -> str | None:
            try:
                with yt_dlp.YoutubeDL(_YDL_OPTS) as ydl:
                    info = ydl.extract_info(url, download=False)
                    if info is None:
                        return None
                    return info.get("url") or info.get("webpage_url")
            except (yt_dlp.utils.DownloadError, OSError):
                return None

        return await loop.run_in_executor(None, _extract)

    def _play_next(self, player: GuildPlayer) -> None:
        if player.loop and player.current:
            track = player.current
        elif player.shuffle and player.queue:
            idx = random.randrange(len(player.queue))
            track = player.queue.pop(idx)
        elif player.queue:
            track = player.queue.pop(0)
        else:
            player.current = None
            self._schedule_disconnect(player)
            return

        player.current = track
        self._play_track(player, track)

    def _play_track(self, player: GuildPlayer, track: Track) -> None:
        vc = player.vc
        if vc is None or not vc.is_connected():
            return

        source = discord.PCMVolumeTransformer(
            discord.FFmpegPCMAudio(track.url, **_FFMPEG_OPTIONS),
            volume=player.volume,
        )

        def after_playback(error: Any) -> None:
            if error:
                logger.error("Error de reproducción en %s: %s", player.guild_id, error)
            source.cleanup()
            loop = asyncio.get_event_loop()
            loop.call_soon_threadsafe(self._play_next, player)

        vc.play(source, after=after_playback)

    def _schedule_disconnect(self, player: GuildPlayer) -> None:
        if player._disconnect_task and not player._disconnect_task.done():
            player._disconnect_task.cancel()

        async def _disconnect_after() -> None:
            await asyncio.sleep(120)
            vc = player.vc
            if vc and vc.is_connected() and not vc.is_playing():
                await vc.disconnect()
                player.vc = None

        player._disconnect_task = asyncio.create_task(_disconnect_after())

    # ------------------------------------------------------------------
    # Conexión a canal de voz
    # ------------------------------------------------------------------

    async def _ensure_voice(
        self, interaction: discord.Interaction
    ) -> discord.VoiceClient | None:
        member = interaction.user
        if not isinstance(member, discord.Member):
            await interaction.response.send_message(
                embed=error_embed("Debes estar en un canal de voz."), ephemeral=True
            )
            return None

        if member.voice is None or member.voice.channel is None:
            await interaction.response.send_message(
                embed=error_embed("Debes estar en un canal de voz."), ephemeral=True
            )
            return None

        channel = member.voice.channel
        player = self._get_player(interaction.guild_id or 0)

        if player.vc and player.vc.is_connected():
            if player.vc.channel.id != channel.id:
                await player.vc.move_to(channel)
            return player.vc

        try:
            vc = await channel.connect(self_deaf=True)
            player.vc = vc
            return vc
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=error_embed("No tengo permisos para conectarme a ese canal."),
                ephemeral=True,
            )
        except discord.HTTPException as exc:
            await interaction.response.send_message(
                embed=error_embed(f"Error al conectar: {exc}"), ephemeral=True
            )
        return None

    # ------------------------------------------------------------------
    # Comandos
    # ------------------------------------------------------------------

    @app_commands.command(name="play", description="Reproduce una canción o busca en YouTube.")
    @app_commands.describe(query="URL o término de búsqueda.")
    @app_commands.guild_only()
    async def play_command(self, interaction: discord.Interaction, query: str) -> None:
        vc = await self._ensure_voice(interaction)
        if vc is None:
            return

        await interaction.response.defer()

        is_url = bool(SEARCH_QUERY.match(query))
        info = await self._extract_info(query if is_url else f"ytsearch:{query}")
        if info is None:
            await interaction.followup.send(
                embed=error_embed("No se encontró audio para esa consulta.")
            )
            return

        url = info.get("url")
        if not url:
            webpage = info.get("webpage_url")
            if webpage:
                resolved = await self._get_audio_url(webpage)
                if resolved:
                    url = resolved
            if not url:
                await interaction.followup.send(
                    embed=error_embed("No se pudo obtener el audio.")
                )
                return

        track = Track(
            url=url,
            title=info.get("title", "Sin título"),
            duration=int(info.get("duration", 0)),
            requester_id=interaction.user.id,
            requester_name=interaction.user.display_name,
            webpage_url=info.get("webpage_url", info.get("url", "")),
        )

        player = self._get_player(interaction.guild_id or 0)

        if player.current is None and not player.loop:
            player.current = track
            self._play_track(player, track)
            embed = build_embed(
                "Reproduciendo ahora",
                description=f"**{track.title}**\n{self._format_duration(track.duration)}",
                color=discord.Colour.blurple(),
            )
        else:
            player.queue.append(track)
            embed = build_embed(
                "Agregado a la cola",
                description=(
                    f"**{track.title}**\n"
                    f"Posición en cola: {len(player.queue)}\n"
                    f"Duración: {self._format_duration(track.duration)}"
                ),
                color=discord.Colour.blurple(),
            )
        embed.set_footer(text=f"Pedido por {track.requester_name}")
        await interaction.followup.send(embed=embed)

    @app_commands.command(name="pause", description="Pausa la reproducción actual.")
    @app_commands.guild_only()
    async def pause_command(self, interaction: discord.Interaction) -> None:
        player = self._get_player(interaction.guild_id or 0)
        if player.vc and player.vc.is_playing():
            player.vc.pause()
            await interaction.response.send_message(
                embed=success_embed("Reproducción pausada."), ephemeral=True
            )
        else:
            await interaction.response.send_message(
                embed=warning_embed("No hay nada reproduciéndose."), ephemeral=True
            )

    @app_commands.command(name="resume", description="Reanuda la reproducción pausada.")
    @app_commands.guild_only()
    async def resume_command(self, interaction: discord.Interaction) -> None:
        player = self._get_player(interaction.guild_id or 0)
        if player.vc and player.vc.is_paused():
            player.vc.resume()
            await interaction.response.send_message(
                embed=success_embed("Reproducción reanudada."), ephemeral=True
            )
        else:
            await interaction.response.send_message(
                embed=warning_embed("No hay nada pausado."), ephemeral=True
            )

    @app_commands.command(name="skip", description="Salta a la siguiente canción.")
    @app_commands.guild_only()
    async def skip_command(self, interaction: discord.Interaction) -> None:
        player = self._get_player(interaction.guild_id or 0)
        if player.vc and player.vc.is_playing():
            player.vc.stop()
            await interaction.response.send_message(
                embed=success_embed("Saltando a la siguiente canción."), ephemeral=True
            )
        else:
            await interaction.response.send_message(
                embed=warning_embed("No hay nada reproduciéndose."), ephemeral=True
            )

    @app_commands.command(name="stop", description="Detiene la música y limpia la cola.")
    @app_commands.guild_only()
    async def stop_command(self, interaction: discord.Interaction) -> None:
        player = self._get_player(interaction.guild_id or 0)
        player.clear()
        if player.vc:
            if player.vc.is_playing() or player.vc.is_paused():
                player.vc.stop()
            await player.vc.disconnect()
            player.vc = None
        await interaction.response.send_message(
            embed=success_embed("Música detenida y cola limpiada."), ephemeral=True
        )

    @app_commands.command(name="queue", description="Muestra la cola de reproducción.")
    @app_commands.guild_only()
    async def queue_command(self, interaction: discord.Interaction) -> None:
        player = self._get_player(interaction.guild_id or 0)
        if not player.current and not player.queue:
            await interaction.response.send_message(
                embed=warning_embed("La cola está vacía."), ephemeral=True
            )
            return

        lines = []
        if player.current:
            lines.append(
                f"🎵 **Ahora:** {player.current.title} "
                f"({self._format_duration(player.current.duration)})"
            )
        for i, track in enumerate(player.queue[:15], start=1):
            lines.append(
                f"**{i}.** {track.title} "
                f"({self._format_duration(track.duration)})"
            )
        if len(player.queue) > 15:
            lines.append(f"... y {len(player.queue) - 15} más")

        embed = build_embed(
            "Cola de reproducción",
            description="\n".join(lines),
            color=discord.Colour.blurple(),
        )
        total = sum(t.duration for t in player.queue)
        if player.current:
            total += player.current.duration
        embed.set_footer(text=f"Total: {self._format_duration(total)}")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="nowplaying", description="Muestra la canción actual.")
    @app_commands.guild_only()
    async def nowplaying_command(self, interaction: discord.Interaction) -> None:
        player = self._get_player(interaction.guild_id or 0)
        if not player.current:
            await interaction.response.send_message(
                embed=warning_embed("No hay nada reproduciéndose."), ephemeral=True
            )
            return
        t = player.current
        embed = build_embed(
            "Reproduciendo ahora",
            description=(
                f"**{t.title}**\n"
                f"Duración: {self._format_duration(t.duration)}\n"
                f"Pedido por: {t.requester_name}"
            ),
            color=discord.Colour.blurple(),
        )
        if t.webpage_url:
            embed.url = t.webpage_url
        embed.add_field(
            name="Volumen",
            value=f"{int(player.volume * 100)}%",
            inline=True,
        )
        embed.add_field(
            name="Loop",
            value="Activado" if player.loop else "Desactivado",
            inline=True,
        )
        embed.add_field(
            name="Shuffle",
            value="Activado" if player.shuffle else "Desactivado",
            inline=True,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="volume", description="Ajusta el volumen (0-100).")
    @app_commands.describe(level="Nivel de volumen (0 a 100).")
    @app_commands.guild_only()
    async def volume_command(
        self,
        interaction: discord.Interaction,
        level: app_commands.Range[int, 0, 100],
    ) -> None:
        player = self._get_player(interaction.guild_id or 0)
        player.volume = level / 100.0
        if player.vc and player.vc.source:
            player.vc.source.volume = player.volume
        await interaction.response.send_message(
            embed=success_embed(f"Volumen ajustado a {level}%."), ephemeral=True
        )

    @app_commands.command(name="loop", description="Activa/desactiva el loop de la canción actual.")
    @app_commands.guild_only()
    async def loop_command(self, interaction: discord.Interaction) -> None:
        player = self._get_player(interaction.guild_id or 0)
        player.loop = not player.loop
        state = "activado" if player.loop else "desactivado"
        await interaction.response.send_message(
            embed=success_embed(f"Loop {state}."), ephemeral=True
        )

    @app_commands.command(name="shuffle", description="Activa/desactiva el shuffle de la cola.")
    @app_commands.guild_only()
    async def shuffle_command(self, interaction: discord.Interaction) -> None:
        player = self._get_player(interaction.guild_id or 0)
        player.shuffle = not player.shuffle
        state = "activado" if player.shuffle else "desactivado"
        await interaction.response.send_message(
            embed=success_embed(f"Shuffle {state}."), ephemeral=True
        )

    @app_commands.command(name="remove", description="Elimina una canción de la cola por posición.")
    @app_commands.describe(position="Posición de la canción en la cola (1 = primera).")
    @app_commands.guild_only()
    async def remove_command(
        self,
        interaction: discord.Interaction,
        position: app_commands.Range[int, 1, 50],
    ) -> None:
        player = self._get_player(interaction.guild_id or 0)
        idx = position - 1
        if idx >= len(player.queue):
            await interaction.response.send_message(
                embed=warning_embed("Posición fuera de rango."), ephemeral=True
            )
            return
        removed = player.queue.pop(idx)
        await interaction.response.send_message(
            embed=success_embed(f"Eliminada: **{removed.title}**"), ephemeral=True
        )

    @app_commands.command(name="clearqueue", description="Limpia toda la cola de reproducción.")
    @app_commands.guild_only()
    async def clear_command(self, interaction: discord.Interaction) -> None:
        player = self._get_player(interaction.guild_id or 0)
        count = len(player.queue)
        player.queue.clear()
        await interaction.response.send_message(
            embed=success_embed(f"Cola limpiada ({count} canciones eliminadas)."),
            ephemeral=True,
        )

    # ------------------------------------------------------------------
    # Desconexión automática por canal vacío
    # ------------------------------------------------------------------

    @commands.Cog.listener()
    @safe_listener
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if member.bot:
            return
        player = self._get_player(member.guild.id)
        vc = player.vc
        if vc is None or not vc.is_connected():
            return

        channel = vc.channel
        was_in_channel = before.channel is not None and before.channel.id == channel.id
        is_in_channel = after.channel is not None and after.channel.id == channel.id

        if not was_in_channel and not is_in_channel:
            return

        voice_members = [m for m in channel.members if not m.bot]
        if len(voice_members) == 0:
            self._schedule_disconnect(player)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Music(bot))