"""Persistencia de encuestas activas por servidor."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass

from bot.storage.base import AtomicJsonStore

logger = logging.getLogger("discord_bot.storage.polls")


@dataclass(frozen=True, slots=True)
class PollOption:
    label: str
    voter_ids: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class PollRecord:
    message_id: int
    channel_id: int
    guild_id: int
    created_by: int
    question: str
    options: tuple[PollOption, ...] = ()
    closed: bool = False


class PollStore(AtomicJsonStore):
    """Almacena encuestas activas por servidor."""

    def __init__(self) -> None:
        super().__init__("polls.json")
        self._polls: dict[str, list[PollRecord]] = {}
        self._message_map: dict[int, PollRecord] = {}
        self._hydrate()

    def _hydrate(self) -> None:
        for guild_id, polls in self._data.items():
            if not isinstance(polls, list):
                continue
            parsed = []
            for raw in polls:
                if not isinstance(raw, dict):
                    continue
                options = tuple(
                    PollOption(
                        label=o.get("label", ""),
                        voter_ids=tuple(o.get("voter_ids", [])),
                    )
                    for o in raw.get("options", [])
                    if isinstance(o, dict)
                )
                record = PollRecord(
                    message_id=raw.get("message_id", 0),
                    channel_id=raw.get("channel_id", 0),
                    guild_id=raw.get("guild_id", 0),
                    created_by=raw.get("created_by", 0),
                    question=raw.get("question", ""),
                    options=options,
                    closed=raw.get("closed", False),
                )
                parsed.append(record)
            self._polls[guild_id] = parsed
            for record in parsed:
                if record.message_id:
                    self._message_map[record.message_id] = record

    def get_for_message(self, message_id: int) -> PollRecord | None:
        return self._message_map.get(message_id)

    def get_active(self, guild_id: int) -> list[PollRecord]:
        return [p for p in self._polls.get(str(guild_id), []) if not p.closed]

    def get_all(self, guild_id: int) -> list[PollRecord]:
        return list(self._polls.get(str(guild_id), []))

    async def add(
        self,
        guild_id: int,
        message_id: int,
        channel_id: int,
        created_by: int,
        question: str,
        option_labels: list[str],
    ) -> PollRecord:
        async with self._lock:
            key = str(guild_id)
            options = tuple(PollOption(label=label) for label in option_labels)
            record = PollRecord(
                message_id=message_id,
                channel_id=channel_id,
                guild_id=guild_id,
                created_by=created_by,
                question=question,
                options=options,
            )
            self._polls.setdefault(key, []).append(record)
            self._message_map[message_id] = record
            self._data[key] = [asdict(p) for p in self._polls[key]]
            await self._save()
            return record

    async def toggle_vote(
        self, guild_id: int, message_id: int, user_id: int, option_index: int
    ) -> PollRecord | None:
        async with self._lock:
            record = self._message_map.get(message_id)
            if record is None or record.closed:
                return record
            if option_index < 0 or option_index >= len(record.options):
                return record

            options = list(record.options)
            target = options[option_index]
            voters = list(target.voter_ids)

            if user_id in voters:
                voters.remove(user_id)
            else:
                voters.append(user_id)

            options[option_index] = PollOption(label=target.label, voter_ids=tuple(voters))
            updated = PollRecord(
                message_id=record.message_id,
                channel_id=record.channel_id,
                guild_id=record.guild_id,
                created_by=record.created_by,
                question=record.question,
                options=tuple(options),
                closed=record.closed,
            )

            key = str(guild_id)
            self._message_map[message_id] = updated
            polls = self._polls.get(key, [])
            for i, p in enumerate(polls):
                if p.message_id == message_id:
                    polls[i] = updated
                    break
            self._data[key] = [asdict(p) for p in polls]
            await self._save()
            return updated

    async def close(self, guild_id: int, message_id: int) -> PollRecord | None:
        async with self._lock:
            record = self._message_map.get(message_id)
            if record is None or record.closed:
                return record
            updated = PollRecord(
                message_id=record.message_id,
                channel_id=record.channel_id,
                guild_id=record.guild_id,
                created_by=record.created_by,
                question=record.question,
                options=record.options,
                closed=True,
            )
            key = str(guild_id)
            self._message_map[message_id] = updated
            polls = self._polls.get(key, [])
            for i, p in enumerate(polls):
                if p.message_id == message_id:
                    polls[i] = updated
                    break
            self._data[key] = [asdict(p) for p in polls]
            await self._save()
            return updated

    def rebuild_message_map(self) -> None:
        self._message_map.clear()
        for polls in self._polls.values():
            for record in polls:
                if record.message_id:
                    self._message_map[record.message_id] = record