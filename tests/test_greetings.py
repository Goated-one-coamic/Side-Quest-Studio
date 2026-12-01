import unittest
from datetime import datetime, timezone
from types import SimpleNamespace as NS

from cogs.greetings import output


class GreetingsTests(unittest.TestCase):
    def test_draft_and_fields(self):
        member = NS(
            id=9,
            mention="<@9>",
            display_name="Lea",
            guild=NS(id=4, name="Studio", member_count=10),
            created_at=datetime.now(timezone.utc),
            joined_at=None,
        )
        cfg = {"message": "Bye {username}", "embed": False}
        self.assertEqual(output("goodbye", cfg, member), {"content": "Bye Lea"})
        self.assertEqual(
            output("welcome", cfg, member, "{server}/{user_id}")["content"], "Studio/9"
        )
        self.assertEqual(cfg["message"], "Bye {username}")
        with self.assertRaises(ValueError):
            output("welcome", cfg, member, "{user.__class__}")
