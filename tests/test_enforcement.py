import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock

import discord

from cogs.filters import Filters
from cogs.moderation import Moderation
from cogs.security import Security
from core.storage import Store


class Enforcement(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = await Store(Path(temp.name) / "test.db").open()
        self.addAsyncCleanup(db.close)
        self.bot = NS(db=db, dispatch=MagicMock())
        self.guild = MagicMock(id=10, owner_id=1, me=NS(id=2, top_role=10))

    async def test_attributed_bursts(self):
        cog = Security(self.bot)
        db = self.bot.db
        for key, value in {"enabled": True, "threshold": 2, "punishment": "timeout"}.items():
            await db.put(10, "security", key, value)
        actor = NS(top_role=4, timeout=AsyncMock())
        self.guild.get_member.return_value = actor
        event = NS(
            user_id=7,
            id=500,
            guild=self.guild,
            action=NS(name="ban"),
            created_at=discord.utils.utcnow(),
        )
        await cog.on_audit_log_entry_create(event)
        await cog.on_audit_log_entry_create(event)
        actor.timeout.assert_not_awaited()
        event.id = 501
        await cog.on_audit_log_entry_create(event)
        actor.timeout.assert_awaited_once()

    async def test_filter_threshold_then_delete(self):
        cog = Filters(self.bot)
        await self.bot.db.put(10, "automod", "enabled", True)
        await self.bot.db.put(10, "automod", "action", "delete")
        await self.bot.db.put(10, "badwords", "example", True)
        author = MagicMock(spec=discord.Member)
        author.id = 6
        author.top_role = 1
        author.bot = False
        author.roles = []
        m = NS(
            guild=self.guild,
            author=author,
            webhook_id=None,
            channel=NS(id=9, mention="#nine"),
            attachments=[],
            mentions=[],
            role_mentions=[],
            mention_everyone=False,
            delete=AsyncMock(),
        )
        for n in range(3):
            m.content = f"example {n}"
            await cog.on_message(m)
            self.assertEqual(m.delete.await_count, int(n == 2))
        self.assertIn(
            "word", (await self.bot.db.one("SELECT reason FROM history WHERE action='automod'"))[0]
        )

    async def test_warning_history(self):
        actor = NS(id=8, top_role=3)
        member = NS(id=6, top_role=1, guild=self.guild, mention="<@6>")
        ctx = NS(bot=self.bot, guild=self.guild, author=actor, interaction=None, send=AsyncMock())
        cog = Moderation()
        await cog.warn.callback(cog, ctx, member, reason="Repeat spam")
        row = await self.bot.db.one(
            "SELECT actor,reason FROM warnings WHERE guild=? AND member=?", 10, 6
        )
        self.assertEqual(tuple(row), (8, "Repeat spam"))
        self.assertIsNotNone(await self.bot.db.one("SELECT 1 FROM history WHERE action='warn'"))
