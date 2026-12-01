"""Snapshot the selected overwrite bits and preserve unrelated channel settings."""

from core.access import require


async def restrict(db, channel, subject, permissions, reason, section="overwrites"):
    bits = (permissions,) if isinstance(permissions, str) else permissions
    async with db.lock:
        fresh = await channel.guild.fetch_channel(channel.id)
        overwrite = fresh.overwrites_for(subject)
        for bit in bits:
            key = f"{channel.id}/{subject.id}/{bit}"
            if await db.get(channel.guild.id, section, key) is None:
                await db.put(channel.guild.id, section, key, {"old": getattr(overwrite, bit)})
            setattr(overwrite, bit, False)
        await fresh.set_permissions(subject, overwrite=overwrite, reason=reason)


async def restore(db, channel, subject, permissions, reason, section="overwrites"):
    bits = (permissions,) if isinstance(permissions, str) else permissions
    async with db.lock:
        fresh = await channel.guild.fetch_channel(channel.id)
        overwrite = fresh.overwrites_for(subject)
        restored = []
        for bit in bits:
            key = f"{channel.id}/{subject.id}/{bit}"
            saved = await db.get(channel.guild.id, section, key)
            if saved is None:
                continue
            require(
                getattr(overwrite, bit) in (False, saved["old"]),
                "A moderator changed this permission since the snapshot.",
            )
            setattr(overwrite, bit, saved["old"])
            restored.append(key)
        if not restored:
            return False
        await fresh.set_permissions(
            subject, overwrite=None if overwrite.is_empty() else overwrite, reason=reason
        )
        for key in restored:
            await db.drop(channel.guild.id, section, key)
        return True
