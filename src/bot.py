import asyncio
import logging

from io import BytesIO
from time import time
from typing import Optional
from weakref import WeakValueDictionary

import discord
from discord import app_commands
from discord.utils import DEFAULT_FILE_SIZE_LIMIT_BYTES

from config import Config
from cache import Cache
from ffmpeg import FFmpeg

logger = logging.getLogger(__name__)

# Time to wait between running cache cleans
WAIT_BETWEEN_CLEANS = 300


class GooseKicker9000(discord.Client):
    def __init__(self, config: Config):
        super().__init__(intents=discord.Intents.default())
        self.config = config
        self.tree = app_commands.CommandTree(
            self,
            allowed_installs=app_commands.AppInstallationType(guild=True, user=True),
            allowed_contexts=app_commands.AppCommandContext(guild=True, dm_channel=True, private_channel=True),
        )

        self.cache = Cache(config.bot.cache_dir, self.config.bot.cache_size)
        self.ffmpeg = FFmpeg(config.encoding, config.bot.asset_dir, config.bot.render_dir)

        # Locks to prevent multiple concurrent requests for the same user/avatar hash
        self.render_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        # Semaphore to prevent too many concurrent renders
        self.render_semaphore = asyncio.Semaphore(config.bot.concurrency_limit)

        self.last_cache_clean = None

        self._register_commands()

    def _register_commands(self):
        asset_choices = [app_commands.Choice(name=asset.name, value=k) for k, asset in self.config.assets.items()]

        # Cooldown is shared between slash and context commands
        cooldown = app_commands.checks.cooldown(1, 15.0)

        @self.tree.command(
            name="goosekick",
            description="Composite a user's Discord avatar into the animated scene (AVIF).",
        )
        @app_commands.choices(scene=asset_choices)
        @cooldown
        async def kick_slash_command(
            interaction: discord.Interaction, user: discord.User | discord.Member, scene: Optional[str] = None
        ) -> None:
            await self.handle_kick(interaction, user, scene)

        # Context menu only exists for the default option
        scene, asset = next((key, asset) for key, asset in self.config.assets.items() if asset.default)

        @self.tree.context_menu(name=asset.name)
        @cooldown
        async def kick_context(interaction: discord.Interaction, user: discord.User | discord.Member) -> None:
            await self.handle_kick(interaction, user, scene)

        @self.tree.error
        async def on_tree_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
            if isinstance(error, app_commands.CommandOnCooldown):
                await interaction.response.send_message(f'You are on cooldown. Try again later.', ephemeral=True)
                return

    async def setup_hook(self):
        await self.cache.cleanup()
        self.last_cache_clean = time()

        if self.config.bot.guild:
            guild = discord.Object(id=self.config.bot.guild)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            logger.info(f'Synced {len(synced)} application commands to guild {self.config.bot.guild}')
        else:
            synced = await self.tree.sync()
            logger.info(f'Synced {len(synced)} global application commands')

    async def on_ready(self):
        logger.info(f'Logged in as {self.user} (ID: {self.user.id})')

    async def handle_kick(
        self, interaction: discord.Interaction, target: discord.User | discord.Member, scene: Optional[str] = None
    ) -> None:
        await interaction.response.defer(thinking=True)
        # Fall back to default asset if invalid
        if not scene or scene not in self.config.assets:
            scene, asset = next((key, asset) for key, asset in self.config.assets.items() if asset.default)
        else:
            asset = self.config.assets[scene]

        avatar_key = f'{scene}_{target.display_avatar.key}'

        lock = self.render_locks.get(avatar_key)
        if lock is None:
            lock = asyncio.Lock()
            self.render_locks[avatar_key] = lock

        async with lock:
            cache = await self.cache.get(avatar_key)
            if cache:
                logger.info(f'Returning cached animation for {target.id}:{avatar_key}')
                try:
                    animation_reader = BytesIO(cache)
                    discord_file = discord.File(
                        fp=animation_reader,
                        filename=f"{avatar_key}.avif",
                    )
                    await interaction.followup.send(file=discord_file)
                except Exception as e:
                    logger.error(f'Error sending cached animation for {target.id}:{avatar_key}: {e!r}')
                    await interaction.followup.send(
                        'Something went wrong.',
                        ephemeral=True,
                    )
            else:
                # First, let's see if we can download the avatar at all
                try:
                    logger.info(f'Downloading avatar for {target.id}...')
                    avatar_asset = target.display_avatar.with_static_format('png').with_size(1024)
                    avatar_bytes = await avatar_asset.read()
                except Exception as e:
                    logger.warning(f'Failed to download avatar: {e!r}')
                    await interaction.followup.send(
                        'Something went wrong.',
                        ephemeral=True,
                    )
                    return

                logger.info(f'Rendering animation for {target.id}:{avatar_key}')
                try:
                    async with self.render_semaphore:
                        result = await self.ffmpeg.render(
                            avatar_key,
                            avatar_bytes,
                            asset,
                        )

                    file_size = result.stat().st_size
                    if file_size > DEFAULT_FILE_SIZE_LIMIT_BYTES:
                        logger.error(f'Animation for {target.id}:{avatar_key} is too large, skipping')
                        result.unlink(missing_ok=True)
                        await interaction.followup.send(
                            'Generated file exceeded file size limit, sorry about that.', ephemeral=True
                        )
                    else:
                        # move tmp file to cache
                        cache_path = await self.cache.put(result)
                        discord_file = discord.File(
                            fp=cache_path,
                            filename=f"{avatar_key}.avif",
                        )
                        await interaction.followup.send(file=discord_file)
                except Exception as e:
                    logger.error(f'Error rendering animation for {target.id}:{avatar_key}: {e!r}')
                    await interaction.followup.send(
                        'Something went wrong.',
                        ephemeral=True,
                    )

        # Fire off a cache clean if it's been a while
        if time() - self.last_cache_clean > WAIT_BETWEEN_CLEANS:
            self.last_cache_clean = time()
            await self.cache.cleanup()
