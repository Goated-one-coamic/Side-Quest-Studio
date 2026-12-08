import asyncio
import contextlib
import json
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Literal

import discord
from discord.ext import commands

from core.access import gated, require
from core.ui import card, confirmation, confirmed, listing, reply

DELETE_PROMPT = "Export the transcript and permanently delete this closed ticket channel?"


def private_access(guild, member, role):
    require(role is not None and not role.is_default(), "Choose a private staff role.")
    return {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        member: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True
        ),
        role: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True
        ),
        guild.me: discord.PermissionOverwrite(
            view_channel=True,
            send_messages=True,
            manage_channels=True,
            manage_roles=True,
            read_message_history=True,
        ),
    }


def staff(row, member):
    return member.guild_permissions.administrator or any(r.id == row["staff"] for r in member.roles)


# Category names and optional button fields share a text option in prefix and slash commands.
# Escape the two separators when inserting a saved name into that option.
PANEL_TOKENS = re.compile(r"\\([\\|~])|([|~])")


def escape_field(value):
    return re.sub(r"([\\|~])", r"\\\1", value)


def panel_fields(value):
    entries = []
    fields = []
    start = 0
    text = ""
    for match in PANEL_TOKENS.finditer(value):
        text += value[start : match.start()]
        start = match.end()
        escaped, separator = match.groups()
        if escaped:
            text += escaped
            continue
        fields.append(text.strip())
        text = ""
        if separator == "|":
            entries.append(fields)
            fields = []
    fields.append((text + value[start:]).strip())
    entries.append(fields)
    return entries


def resolve_category(entered, names):
    if entered in names:
        return entered
    matches = [name for name in names if name.strip().casefold() == entered.strip().casefold()]
    if not matches:
        parent_id = entered.removeprefix("<#").removesuffix(">")
        if parent_id.isascii() and parent_id.isdecimal() and len(parent_id) <= 20:
            matches = [name for name, parent in names.items() if parent == int(parent_id)]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise commands.BadArgument(
            "Several saved categories match. Choose the exact name from the ticket category suggestions."
        )
    raise commands.BadArgument(
        f"Unknown ticket category `{entered[:70]}`. Choose a saved name with /ticket categories or create one with /ticket setup."
    )


class TicketView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    async def on_error(self, i, error, item):
        if isinstance(error, (commands.CheckFailure, ValueError)):
            msg = str(error)
        elif isinstance(error, discord.HTTPException):
            msg = f"Discord rejected this ticket operation (code {error.code})."
        else:
            await super().on_error(i, error, item)
            msg = "Ticket operation failed. Check the bot log."
        await (i.followup.send if i.response.is_done() else i.response.send_message)(
            msg, ephemeral=True
        )


class Panel(TicketView):
    def __init__(self, cog, categories, style):
        super().__init__(cog)
        if style == "select":
            select = discord.ui.Select(
                custom_id="ticket:open:select",
                placeholder="Choose a ticket category",
                options=[
                    discord.SelectOption(label=x["label"], value=x["name"], emoji=x.get("emoji"))
                    for x in categories
                ],
            )

            async def select_category(i):
                await self.cog.open(i, select.values[0])

            select.callback = select_category
            self.add_item(select)
        else:
            for index, item in enumerate(categories):
                button = discord.ui.Button(
                    label=item["label"],
                    emoji=item.get("emoji"),
                    style=getattr(discord.ButtonStyle, item.get("style", "primary")),
                    custom_id=f"ticket:open:{index}",
                )

                async def click(i, name=item["name"]):
                    await self.cog.open(i, name)

                button.callback = click
                self.add_item(button)


class Input(discord.ui.Modal):
    def __init__(self, cog, action):
        super().__init__(title=action.title() + " ticket")
        self.cog, self.action = cog, action
        self.value_field = discord.ui.TextInput(
            label={
                "add": "Member ID",
                "remove": "Member ID",
                "rename": "Channel name",
                "close": "Closure reason",
            }[action],
            max_length=100,
        )
        self.add_item(self.value_field)

    async def on_submit(self, i):
        await self.cog.interact(i, self.action, self.value_field.value)


class Controls(TicketView):
    def __init__(self, cog):
        super().__init__(cog)
        for action in (
            "claim",
            "close",
            "lock",
            "unlock",
            "add",
            "remove",
            "rename",
            "transcript",
            "reopen",
            "delete",
        ):
            label = {"add": "Add member", "remove": "Remove member"}.get(action, action.title())
            button = discord.ui.Button(
                label=label,
                custom_id="ticket:control:" + action,
                style=discord.ButtonStyle.danger
                if action == "delete"
                else discord.ButtonStyle.secondary,
            )

            async def click(i, op=action):
                if op in {"add", "remove", "rename", "close"}:
                    await i.response.send_modal(Input(cog, op))
                else:
                    await cog.interact(i, op, "")

            button.callback = click
            self.add_item(button)


class Tickets(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.lock = asyncio.Lock()

    async def cog_load(self):
        self.bot.add_view(Controls(self))
        for row in await self.bot.db.rows("SELECT * FROM ticket_panels"):
            self.bot.add_view(
                Panel(self, json.loads(row["categories"]), row["style"]), message_id=row["message"]
            )

    @commands.Cog.listener()
    async def on_ready(self):
        # Reconcile Discord-side creation/deletion if the process stopped between
        # the HTTP request and the corresponding database update.
        async with self.lock:
            for guild in self.bot.guilds:
                if guild.unavailable:
                    continue
                rows = await self.bot.db.rows(
                    "SELECT * FROM tickets WHERE guild=? AND status IN ('creating','open','locked','closed')",
                    guild.id,
                )
                for row in rows:
                    if row["status"] == "creating":
                        topic = f"Cosmic ticket {row['id']} | opener {row['creator']}"
                        room = next(
                            (
                                c
                                for c in guild.text_channels
                                if c.topic == topic
                                and c.overwrites_for(guild.default_role).view_channel is False
                            ),
                            None,
                        )
                        await self.bot.db.execute(
                            "UPDATE tickets SET channel=?,status=? WHERE id=?",
                            room and room.id,
                            "open" if room else "failed",
                            row["id"],
                        )
                    elif not guild.get_channel(row["channel"]):
                        await self.bot.db.execute(
                            "UPDATE tickets SET status='deleted' WHERE id=?", row["id"]
                        )

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        await self.bot.db.execute(
            "UPDATE tickets SET status='deleted' WHERE guild=? AND channel=?",
            channel.guild.id,
            channel.id,
        )

    @commands.hybrid_group(invoke_without_command=True, fallback="status")
    async def ticket(self, ctx):
        """Show the current ticket's number, state and claim."""
        row = await self.find(ctx.guild.id, ctx.channel.id)
        await reply(
            ctx,
            f"Ticket #{row['id']} · {row['category']} · {row['status']} · claim: {row['claimed'] or 'available'}",
        )

    async def find(self, gid, cid):
        row = await self.bot.db.one("SELECT * FROM tickets WHERE guild=? AND channel=?", gid, cid)
        require(row is not None, "Use this inside a tracked ticket channel.")
        return row

    @gated("administrator")
    @ticket.command(name="setup")
    async def setup_category(
        self,
        ctx,
        name: commands.Range[str, 1, 70],
        staff_role: discord.Role,
        parent: discord.CategoryChannel,
        one_open: bool = True,
        *,
        welcome: str = "Describe how the team can help.",
    ):
        """Save a ticket category, private staff role, channel category and greeting."""
        require(not staff_role.is_default(), "Choose a private staff role.")
        name = name.strip()
        require(bool(name), "Enter a ticket category name.")
        await ctx.bot.db.execute(
            """INSERT INTO ticket_categories VALUES(?,?,?,?,?,?) ON CONFLICT(guild,name)
            DO UPDATE SET staff=excluded.staff,parent=excluded.parent,welcome=excluded.welcome,one_open=excluded.one_open""",
            ctx.guild.id,
            name,
            staff_role.id,
            parent.id,
            welcome[:3500],
            one_open,
        )
        await reply(ctx, f"Category {name} saved. Use ticket panel to publish it.")

    async def saved_categories(self, guild_id):
        rows = await self.bot.db.rows(
            "SELECT name,parent FROM ticket_categories WHERE guild=? ORDER BY name COLLATE NOCASE, name",
            guild_id,
        )
        return {row["name"]: row["parent"] for row in rows}

    @gated("administrator")
    @ticket.command(name="categories")
    async def categories(self, ctx):
        """List the saved ticket category names and their destination categories."""
        saved = await self.saved_categories(ctx.guild.id)
        await listing(
            ctx,
            "Ticket categories",
            [f"`{name}` · <#{parent}>" for name, parent in saved.items()]
            or ["Run `/ticket setup` to create a category."],
        )

    @gated("administrator")
    @ticket.command(name="panel")
    @discord.app_commands.describe(
        categories="Choose a name saved with /ticket setup. Separate multiple categories with |."
    )
    async def panel(
        self,
        ctx,
        channel: discord.TextChannel,
        title: str,
        description: str,
        categories: str = "",
        layout: Literal["buttons", "select"] = "buttons",
        color: discord.Color = discord.Color.purple(),
        thumbnail: str = "",
        image: str = "",
        footer: str = "Cosmic ki baddie",
    ):
        """Publish a panel. Separate categories with | and optional label, emoji, style with ~."""
        names = await self.saved_categories(ctx.guild.id)
        if not names:
            raise commands.BadArgument(
                "This server has no ticket categories. Run /ticket setup first, then publish the panel."
            )
        if not categories.strip():
            if len(names) != 1:
                raise commands.BadArgument(
                    "Choose a saved category in the categories field, or enter several separated by |."
                )
            entries = [[next(iter(names))]]
        else:
            entries = panel_fields(categories)
        items = []
        for fields in entries:
            name = resolve_category(fields[0], names)
            label = fields[1] if len(fields) > 1 and fields[1] else name
            emoji = fields[2] if len(fields) > 2 and fields[2] else None
            style = fields[3] if len(fields) > 3 else "primary"
            require(
                style in {"primary", "secondary", "success", "danger"}
                and len(label) <= 80
                and len(fields) <= 4,
                "Invalid label or button style.",
            )
            items.append(dict(name=name, label=label, emoji=emoji, style=style))
        require(
            1 <= len(items) <= 25 and len({x["name"] for x in items}) == len(items),
            "Choose 1–25 distinct categories.",
        )
        embed = card(title, description)
        embed.color = color
        embed.set_footer(text=footer[:2048])
        if image:
            embed.set_image(url=image)
        if thumbnail:
            embed.set_thumbnail(url=thumbnail)
        try:
            panel = await channel.send(embed=embed, view=Panel(self, items, layout))
        except discord.Forbidden as exc:
            raise commands.CheckFailure(
                f"I couldn't post the ticket panel in {channel.mention}. Check my View Channel, Send Messages, and Embed Links permissions there."
            ) from exc
        await ctx.bot.db.execute(
            "INSERT INTO ticket_panels VALUES(?,?,?,?)",
            panel.id,
            ctx.guild.id,
            json.dumps(items),
            layout,
        )
        await reply(ctx, f"Published {panel.jump_url}")

    @panel.autocomplete("categories")
    async def panel_categories(self, interaction: discord.Interaction, current: str):
        if not interaction.guild:
            return []
        # Autocomplete runs outside the normal hybrid command checks.
        try:
            await self.bot.access(
                SimpleNamespace(
                    guild=interaction.guild,
                    author=interaction.user,
                    channel=interaction.channel,
                    command=self.panel,
                )
            )
        except commands.CheckFailure:
            return []
        names = await self.saved_categories(interaction.guild_id)
        entries = panel_fields(current)
        partial = entries.pop()
        if len(partial) > 1 or len(entries) >= 25:
            return []
        prefix = "".join(
            "~".join(escape_field(field) for field in entry) + "|" for entry in entries
        )
        try:
            selected = {resolve_category(entry[0], names) for entry in entries}
        except commands.BadArgument:
            return []
        choices = []
        for name in names:
            value = prefix + escape_field(name)
            if (
                name not in selected
                and (partial[0].casefold() in name.casefold() or partial[0] == str(names[name]))
                and len(value) <= 100
            ):
                choices.append(discord.app_commands.Choice(name=name, value=value))
                if len(choices) == 25:
                    break
        return choices

    async def open(self, i, name):
        await i.response.defer(ephemeral=True, thinking=True)
        db = self.bot.db
        require(
            not await db.get(i.guild_id, "security", "emergency", False),
            "Ticket creation is paused during emergency mode.",
        )
        async with self.lock:
            panel = await db.one(
                "SELECT * FROM ticket_panels WHERE message=? AND guild=?", i.message.id, i.guild_id
            )
            require(
                panel and any(x["name"] == name for x in json.loads(panel["categories"])),
                "This panel is no longer active.",
            )
            cfg = await db.one(
                "SELECT * FROM ticket_categories WHERE guild=? AND name=?", i.guild_id, name
            )
            require(cfg is not None, "This category is unavailable.")
            row = await db.one(
                "SELECT channel FROM tickets WHERE guild=? AND creator=? AND status IN ('open','locked','creating') LIMIT 1",
                i.guild_id,
                i.user.id,
            )
            require(not cfg["one_open"] or not row, "You already have an active ticket.")
            parent = i.guild.get_channel(cfg["parent"])
            role = i.guild.get_role(cfg["staff"])
            require(
                isinstance(parent, discord.CategoryChannel),
                "The ticket channel category is unavailable.",
            )
            access = private_access(i.guild, i.user, role)
            async with db.conn.execute(
                "INSERT INTO tickets(guild,creator,staff,category,status) VALUES(?,?,?,?,'creating')",
                (i.guild_id, i.user.id, role.id, name),
            ) as cur:
                number = cur.lastrowid
            try:
                channel = await i.guild.create_text_channel(
                    f"ticket-{number}",
                    category=parent,
                    overwrites=access,
                    topic=f"Cosmic ticket {number} | opener {i.user.id}",
                    reason=f"Ticket {number} opened",
                )
            except discord.HTTPException:
                await db.execute("UPDATE tickets SET status='failed' WHERE id=?", number)
                raise
            await db.execute(
                "UPDATE tickets SET channel=?,status='open' WHERE id=?", channel.id, number
            )
        await channel.send(
            content=i.user.mention,
            embed=card(f"{name} · #{number}", cfg["welcome"]),
            view=Controls(self),
        )
        await self.log(i.guild, i.user, "open", channel.id, name)
        await i.followup.send(f"Your ticket is ready: {channel.mention}", ephemeral=True)

    async def log(self, guild, user, action, cid, reason):
        await self.bot.db.audit(guild.id, user.id, "ticket " + action, cid, reason)
        self.bot.dispatch(
            "cosmic_log", guild, "tickets", f"{action} · <#{cid}> · by {user.id} · {reason[:500]}"
        )

    async def transcript(self, channel, row):
        folder = self.bot.db.path.parent / "transcripts"
        folder.mkdir(exist_ok=True)
        path = folder / f"{row['guild']}-{row['id']}.txt"
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=folder, delete=False) as out:
            tmp = Path(out.name)
            try:
                async for m in channel.history(limit=None, oldest_first=True):
                    out.write(
                        f"[{m.created_at.isoformat()}] {m.author} ({m.author.id}): {m.clean_content}\n"
                    )
                    for a in m.attachments:
                        out.write(f"  Attachment: {a.filename}\n")
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise
        tmp.replace(path)
        await self.bot.db.execute(
            "UPDATE tickets SET transcript=? WHERE id=?", path.name, row["id"]
        )
        await self.bot.db.execute(
            """INSERT INTO ticket_transcripts(ticket,filename) VALUES(?,?)
                ON CONFLICT(ticket) DO UPDATE SET filename=excluded.filename,exported=CURRENT_TIMESTAMP""",
            row["id"],
            path.name,
        )
        return path

    async def act(self, guild, ch, user, action, value=""):
        db = self.bot.db
        async with self.lock:
            row = await self.find(guild.id, ch.id)
            is_staff = staff(row, user)
            require(
                is_staff or user.id == row["creator"] and action == "close",
                "Ticket staff access required.",
            )
            require(
                not await db.get(guild.id, "security", "emergency", False),
                "Ticket changes paused during emergency mode.",
            )
            if action == "claim":
                require(
                    row["status"] in {"open", "locked"} and row["claimed"] in (None, user.id),
                    "Ticket is closed or already claimed.",
                )
                await db.execute("UPDATE tickets SET claimed=? WHERE id=?", user.id, row["id"])
            elif action == "transcript":
                path = await self.transcript(ch, row)
                await self.log(guild, user, action, ch.id, "Exported text")
                return path
            elif action == "rename":
                require(0 < len(value.strip()) <= 100, "Enter a channel name of 1–100 characters.")
                await ch.edit(name=value, reason=f"Ticket rename by {user.id}")
            elif action in {"add", "remove"}:
                member = guild.get_member(int(value))
                require(
                    member
                    and member.id not in {row["creator"], guild.me.id}
                    and not staff(row, member),
                    "Choose an ordinary additional member.",
                )
                await ch.set_permissions(
                    member,
                    overwrite=discord.PermissionOverwrite(view_channel=True, send_messages=True)
                    if action == "add"
                    else None,
                    reason=f"Ticket {action} by {user.id}",
                )
            elif action in {"lock", "unlock", "close", "reopen"}:
                allowed = {
                    "close": {"open", "locked"},
                    "lock": {"open"},
                    "unlock": {"locked"},
                    "reopen": {"closed"},
                }
                require(
                    row["status"] in allowed[action],
                    "This action is unavailable in the current ticket state.",
                )
                if action == "reopen":
                    cfg = await db.one(
                        "SELECT one_open FROM ticket_categories WHERE guild=? AND name=?",
                        guild.id,
                        row["category"],
                    )
                    if cfg and cfg[0]:
                        active = await db.one(
                            "SELECT 1 FROM tickets WHERE guild=? AND creator=? AND status IN ('open','locked','creating')",
                            guild.id,
                            row["creator"],
                        )
                        require(not active, "The opener already has another active ticket.")
                opener = guild.get_member(row["creator"])
                if opener:
                    overwrite = ch.overwrites_for(opener)
                    overwrite.send_messages = action in {"unlock", "reopen"}
                    await ch.set_permissions(
                        opener, overwrite=overwrite, reason=f"Ticket {action} by {user.id}"
                    )
                state = {"lock": "locked", "unlock": "open", "close": "closed", "reopen": "open"}[
                    action
                ]
                await db.execute(
                    """UPDATE tickets SET status=?,closed=CASE WHEN ?='closed' THEN CURRENT_TIMESTAMP ELSE NULL END,
                                 reason=? WHERE id=?""",
                    state,
                    state,
                    value[:1000],
                    row["id"],
                )
                if opener and action == "close":
                    with contextlib.suppress(discord.HTTPException):
                        await opener.send(
                            f"Ticket #{row['id']} in {guild.name} was closed. {value[:500]}"
                        )
            elif action == "delete":
                require(row["status"] == "closed", "Close the ticket before deletion.")
                await self.transcript(ch, row)
                await ch.delete(reason=f"Closed ticket deleted by {user.id}")
                await db.execute("UPDATE tickets SET status='deleted' WHERE id=?", row["id"])
            await self.log(guild, user, action, ch.id, value)
            return f"Ticket #{row['id']} · {action} completed."

    async def interact(self, i, action, value):
        await i.response.defer(ephemeral=True, thinking=True)
        try:
            cmd = self.bot.get_command("ticket " + action)
            await self.bot.access(
                SimpleNamespace(guild=i.guild, author=i.user, channel=i.channel, command=cmd)
            )
            if action == "delete":
                await self.check_delete(i.guild, i.channel, i.user)

                async def send(prompt, **kwargs):
                    return await i.followup.send(prompt, ephemeral=True, wait=True, **kwargs)

                accepted = await confirmation(i.user.id, send, DELETE_PROMPT)
                await self.bot.access(
                    SimpleNamespace(
                        guild=accepted.guild,
                        author=accepted.user,
                        channel=accepted.channel,
                        command=cmd,
                    )
                )
                result = await self.act(accepted.guild, accepted.channel, accepted.user, "delete")
                return await accepted.followup.send(result, ephemeral=True)
            result = await self.act(i.guild, i.channel, i.user, action, value)
            if isinstance(result, Path):
                await i.followup.send(file=discord.File(result), ephemeral=True)
            else:
                await i.followup.send(result, ephemeral=True)
        except (
            ValueError,
            commands.UserInputError,
            commands.CheckFailure,
            discord.HTTPException,
        ) as exc:
            await i.followup.send(str(exc)[:1000], ephemeral=True)

    @ticket.command(name="claim")
    async def ticket_claim(self, ctx):
        """Claim the current ticket."""
        result = await self.act(ctx.guild, ctx.channel, ctx.author, "claim")
        await reply(ctx, result)

    @ticket.command(name="lock")
    async def ticket_lock(self, ctx):
        """Lock the current ticket to prevent opener replies."""
        result = await self.act(ctx.guild, ctx.channel, ctx.author, "lock")
        await reply(ctx, result)

    @ticket.command(name="unlock")
    async def ticket_unlock(self, ctx):
        """Unlock the current ticket."""
        result = await self.act(ctx.guild, ctx.channel, ctx.author, "unlock")
        await reply(ctx, result)

    @ticket.command(name="reopen")
    async def ticket_reopen(self, ctx):
        """Reopen the current ticket."""
        result = await self.act(ctx.guild, ctx.channel, ctx.author, "reopen")
        await reply(ctx, result)

    @ticket.command(name="close")
    async def ticket_close(self, ctx, *, value: str):
        """Close the current ticket."""
        result = await self.act(ctx.guild, ctx.channel, ctx.author, "close", value)
        await reply(ctx, result)

    @ticket.command(name="rename")
    async def ticket_rename(self, ctx, *, value: str):
        """Rename the current ticket."""
        result = await self.act(ctx.guild, ctx.channel, ctx.author, "rename", value)
        await reply(ctx, result)

    @ticket.command(name="add")
    async def ticket_add(self, ctx, member: discord.Member):
        """Add the current ticket."""
        result = await self.act(ctx.guild, ctx.channel, ctx.author, "add", str(member.id))
        await reply(ctx, result)

    @ticket.command(name="remove")
    async def ticket_remove(self, ctx, member: discord.Member):
        """Remove the current ticket."""
        result = await self.act(ctx.guild, ctx.channel, ctx.author, "remove", str(member.id))
        await reply(ctx, result)

    @ticket.command(name="transcript")
    async def ticket_transcript(self, ctx):
        """Transcript the current ticket."""
        result = await self.act(ctx.guild, ctx.channel, ctx.author, "transcript")
        if ctx.interaction:
            await reply(ctx, file=discord.File(result))
        else:
            await ctx.author.send(file=discord.File(result))
            await reply(ctx, "Transcript delivered by DM.")

    async def check_delete(self, guild, channel, user):
        row = await self.find(guild.id, channel.id)
        require(staff(row, user), "Ticket staff access required.")
        require(row["status"] == "closed", "Close the ticket before deletion.")

    @ticket.command(name="delete")
    async def ticket_delete(self, ctx):
        """Delete the current ticket."""
        await self.check_delete(ctx.guild, ctx.channel, ctx.author)
        await confirmed(ctx, DELETE_PROMPT)
        result = await self.act(ctx.guild, ctx.channel, ctx.author, "delete")
        if ctx.interaction:
            await reply(ctx, result)

    @ticket.command(name="controls")
    async def controls(self, ctx):
        """Repost persistent controls in an existing ticket channel."""
        row = await self.find(ctx.guild.id, ctx.channel.id)
        require(staff(row, ctx.author), "Ticket staff access required.")
        await ctx.channel.send(
            embed=card(f"Ticket #{row['id']}", "Choose a ticket action."), view=Controls(self)
        )
        await reply(ctx, "Controls posted.")

    @gated("manage_guild")
    @ticket.command(name="stats")
    async def stats(self, ctx):
        """View server ticket counts by status."""
        rows = await ctx.bot.db.rows(
            "SELECT status,COUNT(*) AS n FROM tickets WHERE guild=? GROUP BY status", ctx.guild.id
        )
        await listing(ctx, "Ticket statistics", [f"{r['status']}: {r['n']}" for r in rows])


async def setup(bot):
    await bot.add_cog(Tickets(bot))
