import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock

import discord

from core.overwrites import restore, restrict
from main import Cosmic


class Recovery(unittest.IsolatedAsyncioTestCase):
    async def test_restart_and_overwrite_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.db"
            async with Cosmic(path) as bot:
                await bot.load_project()
                await bot.db.execute(
                    """INSERT INTO ticket_panels VALUES(4,9,'[{"name":"Help","label":"Help"}]','buttons')"""
                )
                role = NS(id=9)
                ch = MagicMock(id=2, guild=NS(id=9))
                ow = discord.PermissionOverwrite(send_messages=True, add_reactions=False)
                ch.overwrites_for.return_value = ow
                ch.set_permissions = AsyncMock()
                ch.guild.fetch_channel = AsyncMock(return_value=ch)
                await restrict(
                    bot.db, ch, role, "send_messages", "Emergency", section="emergency_snapshots"
                )
                self.assertFalse(ow.send_messages)
            async with Cosmic(path) as bot:
                await bot.load_project()
                ids = {c.custom_id for v in bot.persistent_views for c in v.children}
                self.assertIn("ticket:open:0", ids)
                self.assertIn("ticket:control:claim", ids)
                self.assertTrue(
                    await restore(
                        bot.db,
                        ch,
                        role,
                        "send_messages",
                        "Recovered",
                        section="emergency_snapshots",
                    )
                )
                self.assertTrue(ow.send_messages)
                self.assertFalse(ow.add_reactions)
