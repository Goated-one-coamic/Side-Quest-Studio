import discord
from discord.ext import commands

from core.access import gated
from core.ui import Pages, pages, reply


def category(cmd):
    explicit = cmd.extras.get("category") or (cmd.root_parent or cmd).extras.get("category")
    if explicit:
        return explicit
    cog = cmd.cog.qualified_name
    return "Moderation" if cog == "Staff Operations" else cog


def details(cmd, prefix):
    perms = [x.extras["permission"] for x in [cmd, *cmd.parents] if "permission" in x.extras]
    authority = cmd.extras.get("authority")
    if authority:
        perms.append(authority)
    if (
        cmd.parent
        and cmd.root_parent.name == "ticket"
        and cmd.name not in {"categories", "panel", "setup", "stats"}
    ):
        perms.append("ticket opener or staff" if cmd.name == "close" else "ticket staff")
    usage = f"{prefix}{cmd.qualified_name} {cmd.signature}".strip()
    args = []
    for param in cmd.clean_params.values():
        if param.required:
            args.append(
                {
                    "member": "@member",
                    "role": "@role",
                    "channel": "#general",
                    "reason": "Rule violation",
                    "amount": "10",
                    "minutes": "5",
                }.get(param.name, param.name)
            )
    example = " ".join([prefix + cmd.qualified_name, *args])
    slash = "/" + cmd.qualified_name
    if getattr(cmd, "fallback", None):
        slash += " " + cmd.fallback
    return f"**{usage}** · `{slash}`\n{cmd.short_doc or cmd.description}\nPermission: {', '.join(perms) or 'Member'} · Example: `{example}`"


async def visible(ctx):
    result = []
    for cmd in sorted(ctx.bot.walk_commands(), key=lambda c: c.qualified_name):
        if cmd.hidden:
            continue
        try:
            if await commands.Command.can_run(cmd, ctx):
                result.append(cmd)
        except commands.CommandError:
            continue
    return result


class HelpMenu(Pages):
    def __init__(self, ctx, sections):
        self.sections = sections
        all_pages = [p for items in sections.values() for p in items]
        super().__init__(ctx.author.id, all_pages)
        select = discord.ui.Select(
            placeholder="Choose a category",
            options=[discord.SelectOption(label=k) for k in sections],
        )

        async def choose(i):
            self.pages = sections[select.values[0]]
            self.index = 0
            await self.turn(i, 0)

        select.callback = choose
        self.add_item(select)


class General(commands.Cog):
    @commands.hybrid_command(aliases=["commands"])
    async def help(self, ctx, *, search: str = ""):
        """Browse categories or search by command name, alias, or description."""
        prefix = await ctx.bot.db.get(ctx.guild.id, "general", "prefix", ctx.bot.default_prefix)
        sections = {}
        for cmd in await visible(ctx):
            names = [cmd.qualified_name, *cmd.aliases, cmd.short_doc]
            if search.casefold() in " ".join(names).casefold():
                sections.setdefault(category(cmd), []).append(details(cmd, prefix))
        if not sections:
            return await reply(ctx, "No matching commands available to you.")
        menu = HelpMenu(ctx, {k: pages(k, v) for k, v in sections.items()})
        await reply(ctx, embed=menu.pages[0], view=menu)

    @gated("manage_guild")
    @commands.hybrid_command(extras={"category": "Configuration"})
    async def prefix(self, ctx, prefix: commands.Range[str, 1, 10]):
        """Set the server's prefix (1–10 visible characters)."""
        if not prefix.isprintable() or any(c.isspace() for c in prefix):
            raise ValueError("Use visible characters without spaces.")
        await ctx.bot.db.put(ctx.guild.id, "general", "prefix", prefix)
        await reply(ctx, f"Prefix saved: {prefix}")


async def setup(bot):
    await bot.add_cog(General())
