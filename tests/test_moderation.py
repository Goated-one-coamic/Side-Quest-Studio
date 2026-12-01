import unittest
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import discord
from discord.ext import commands

from cogs.moderation import recent
from core.access import target_ok


class ModerationTests(unittest.IsolatedAsyncioTestCase):
    def test_equal_rank_denied(self):
        guild = NS(owner_id=1, me=NS(id=2, top_role=8))
        with self.assertRaises(commands.CheckFailure):
            target_ok(NS(id=3, top_role=4), NS(id=5, top_role=4, guild=guild))

    async def test_purge_bounds(self):
        ch = MagicMock()

        async def history(**params):
            age = discord.utils.utcnow() - params["after"]
            self.assertLess(age, timedelta(days=14))
            self.assertGreater(age, timedelta(days=13))
            self.assertEqual(params["limit"], 20)
            for value in (1, 2, 3):
                yield value

        ch.history = history
        self.assertEqual(await recent(ch, 20, lambda v: v % 2), [1, 3])
