import discord
from discord.ext import commands

DANGEROUS = set(
    "administrator manage_guild manage_roles manage_channels manage_webhooks ban_members kick_members manage_messages mention_everyone moderate_members manage_threads manage_events manage_expressions manage_nicknames mute_members deafen_members move_members view_audit_log manage_guild_expressions manage_guild_events".split()
)


def require(condition, message):
    if not condition:
        raise commands.CheckFailure(message)


def target_ok(actor, target):
    guild = target.guild
    require(target.id not in {actor.id, guild.owner_id, guild.me.id}, "That member is protected.")
    require(
        guild.me.top_role > target.top_role
        and (actor.id == guild.owner_id or actor.top_role > target.top_role),
        "Both you and the bot must rank above the member.",
    )


def role_ok(actor, role):
    guild = role.guild
    require(
        not role.managed and not role.is_default(), "Choose a regular role other than @everyone."
    )
    require(guild.me.guild_permissions.manage_roles, "I need the Manage Roles permission.")
    require(
        guild.me.top_role > role,
        "Move my highest role above the role you want to manage.",
    )
    require(
        actor.id == guild.owner_id or actor.top_role > role,
        "Your highest role must be above this role.",
    )
    require(role.permissions <= actor.guild_permissions, "The role contains permissions you lack.")
    if actor.id != guild.owner_id:
        for channel in guild.channels:
            allow, _ = channel.overwrites_for(role).pair()
            require(
                allow <= channel.permissions_for(actor),
                "This role grants channel permissions you lack.",
            )


def self_role_ok(role):
    require(
        role is not None and role.is_assignable(), "Choose a regular role below my highest role."
    )
    require(role.guild.me.guild_permissions.manage_roles, "I need the Manage Roles permission.")
    require(
        not any(getattr(role.permissions, p, False) for p in DANGEROUS),
        "Self-service roles must have ordinary member permissions.",
    )
    for channel in role.guild.channels:
        allow, _ = channel.overwrites_for(role).pair()
        require(
            not any(getattr(allow, p, False) for p in DANGEROUS),
            "A channel grants this role elevated permissions.",
        )


def dangerous(permission):
    flag = discord.Permissions.VALID_FLAGS[permission]
    return any(discord.Permissions.VALID_FLAGS.get(name) == flag for name in DANGEROUS)


def gated(permission):
    def decorator(cmd):
        cmd = commands.has_guild_permissions(**{permission: True})(cmd)
        cmd.extras["permission"] = permission
        return cmd

    return decorator
