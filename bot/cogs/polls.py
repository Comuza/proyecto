"""Sistema de encuestas persistentes con botones de votación."""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.storage.polls import PollOption, PollRecord, PollStore
from bot.utils.embeds import build_embed, error_embed, success_embed, warning_embed
from bot.utils.logging import send_log

logger = logging.getLogger("discord_bot.cogs.poll")

OPTION_EMOJIS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]


def _build_poll_embed(record: PollRecord, closed: bool = False) -> discord.Embed:
    lines = []
    total = sum(len(o.voter_ids) for o in record.options)
    for i, option in enumerate(record.options):
        count = len(option.voter_ids)
        pct = f"{count / total * 100:.0f}%" if total else "0%"
        bar_len = round(count / total * 20) if total else 0
        bar = "█" * bar_len + "░" * (20 - bar_len)
        emoji = OPTION_EMOJIS[i] if i < len(OPTION_EMOJIS) else f"#{i + 1}"
        lines.append(f"{emoji} **{option.label}**\n`{bar}` {count} voto(s) ({pct})")

    status = "🔒 Encuesta cerrada" if closed else f"📊 {total} voto(s) totales"
    embed = build_embed(
        f"📊 {record.question}",
        description="\n\n".join(lines) + f"\n\n{status}",
        color=discord.Colour.blurple(),
    )
    embed.set_footer(text=f"Creada por <@{record.created_by}>")
    return embed


class PollView(discord.ui.View):
    def __init__(self, bot: commands.Bot, record: PollRecord) -> None:
        super().__init__(timeout=None)
        self.bot = bot
        self.message_id = record.message_id
        self.creator_id = record.created_by
        for i, option in enumerate(record.options):
            self.add_item(self._make_vote_button(i, option.label))
        self.add_item(self._make_close_button())

    def _make_vote_button(self, index: int, label: str) -> discord.ui.Button:
        btn = discord.ui.Button(
            emoji=OPTION_EMOJIS[index] if index < len(OPTION_EMOJIS) else None,
            label=label,
            custom_id=f"poll_vote_{self.message_id}_{index}",
            style=discord.ButtonStyle.secondary,
        )

        async def _vote_callback(interaction: discord.Interaction) -> None:
            member = interaction.user
            if not isinstance(member, discord.Member):
                await interaction.response.send_message(
                    embed=error_embed("Solo puedes votar dentro de un servidor."),
                    ephemeral=True,
                )
                return
            store: PollStore = self.bot.polls
            record = await store.toggle_vote(
                member.guild.id, self.message_id, member.id, index
            )
            if record is None:
                await interaction.response.send_message(
                    embed=error_embed("Esta encuesta ya no está activa."),
                    ephemeral=True,
                )
                return
            embed = _build_poll_embed(record)
            await interaction.response.edit_message(embed=embed)

        btn.callback = _vote_callback  # type: ignore[method-assign]
        return btn

    def _make_close_button(self) -> discord.ui.Button:
        btn = discord.ui.Button(
            label="Cerrar encuesta",
            custom_id=f"poll_close_{self.message_id}",
            style=discord.ButtonStyle.danger,
        )

        async def _close_callback(interaction: discord.Interaction) -> None:
            if interaction.user.id != self.creator_id:
                await interaction.response.send_message(
                    embed=error_embed("Solo el creador puede cerrar la encuesta."),
                    ephemeral=True,
                )
                return
            store: PollStore = self.bot.polls
            closed = await store.close(interaction.guild_id or 0, self.message_id)
            if closed is None:
                await interaction.response.send_message(
                    embed=error_embed("No se pudo cerrar la encuesta."),
                    ephemeral=True,
                )
                return
            embed = _build_poll_embed(closed, closed=True)
            await interaction.response.edit_message(embed=embed, view=None)

        btn.callback = _close_callback  # type: ignore[method-assign]
        return btn


class Polls(commands.Cog):
    """Encuestas persistentes con votación por botones."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store: PollStore = bot.polls

    async def cog_load(self) -> None:
        self.store.rebuild_message_map()

    @app_commands.command(
        name="poll",
        description="Crea una encuesta con botones de votación.",
    )
    @app_commands.describe(
        question="La pregunta de la encuesta.",
        options="Opciones separadas por coma (mínimo 2, máximo 10).",
    )
    @app_commands.guild_only()
    async def poll_command(
        self,
        interaction: discord.Interaction,
        question: str,
        options: str,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            return

        option_list = [o.strip() for o in options.split(",") if o.strip()]
        if len(option_list) < 2:
            await interaction.response.send_message(
                embed=warning_embed("Debes proporcionar al menos 2 opciones separadas por coma."),
                ephemeral=True,
            )
            return
        if len(option_list) > 10:
            await interaction.response.send_message(
                embed=warning_embed("Máximo 10 opciones permitidas."),
                ephemeral=True,
            )
            return

        placeholder = PollRecord(
            message_id=0,
            channel_id=interaction.channel_id,
            guild_id=guild.id,
            created_by=interaction.user.id,
            question=question,
            options=tuple(PollOption(label=lbl) for lbl in option_list),
        )
        embed = _build_poll_embed(placeholder)
        await interaction.response.send_message(embed=embed)
        msg = await interaction.original_response()

        record = await self.store.add(
            guild_id=guild.id,
            message_id=msg.id,
            channel_id=interaction.channel_id,
            created_by=interaction.user.id,
            question=question,
            option_labels=option_list,
        )

        view = PollView(self.bot, record)
        await msg.edit(view=view)
        await send_log(
            self.bot,
            guild,
            "Encuesta creada",
            description=f"**{question}**\nOpciones: {', '.join(option_list)}",
        )

    @app_commands.command(
        name="poll_close",
        description="Cierra una encuesta activa.",
    )
    @app_commands.describe(message_id="ID del mensaje de la encuesta.")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.checks.has_permissions(manage_messages=True)
    async def poll_close_command(
        self,
        interaction: discord.Interaction,
        message_id: str,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            return
        try:
            mid = int(message_id)
        except ValueError:
            await interaction.response.send_message(
                embed=error_embed("El ID debe ser un número."),
                ephemeral=True,
            )
            return

        record = self.store.get_for_message(mid)
        if record is None or record.guild_id != guild.id:
            await interaction.response.send_message(
                embed=warning_embed("No se encontró esa encuesta."),
                ephemeral=True,
            )
            return
        if record.closed:
            await interaction.response.send_message(
                embed=warning_embed("La encuesta ya está cerrada."),
                ephemeral=True,
            )
            return

        closed = await self.store.close(guild.id, mid)
        if closed:
            embed = _build_poll_embed(closed, closed=True)
            try:
                channel = guild.get_channel(record.channel_id)
                if isinstance(channel, discord.TextChannel):
                    msg = await channel.fetch_message(mid)
                    await msg.edit(embed=embed, view=None)
            except discord.HTTPException:
                pass
            await interaction.response.send_message(
                embed=success_embed("Encuesta cerrada."),
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                embed=error_embed("No se pudo cerrar la encuesta."),
                ephemeral=True,
            )

    @app_commands.command(
        name="poll_results",
        description="Muestra los resultados de una encuesta.",
    )
    @app_commands.describe(message_id="ID del mensaje de la encuesta.")
    @app_commands.guild_only()
    async def poll_results_command(
        self,
        interaction: discord.Interaction,
        message_id: str,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            return
        try:
            mid = int(message_id)
        except ValueError:
            await interaction.response.send_message(
                embed=error_embed("El ID debe ser un número."),
                ephemeral=True,
            )
            return

        record = self.store.get_for_message(mid)
        if record is None or record.guild_id != guild.id:
            await interaction.response.send_message(
                embed=warning_embed("No se encontró esa encuesta."),
                ephemeral=True,
            )
            return

        embed = _build_poll_embed(record, closed=record.closed)
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Polls(bot))