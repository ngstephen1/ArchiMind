"""Guild-scoped application commands. OpenClaw continues to own ordinary chat."""

import asyncio
import logging
import os

import discord as sdk

from . import bridge

HELP = "Use /archimind ask for a design question or brief. Type ‘link Town’ in the pilot channel to connect a project. In your private thread, use /archimind photo with the image and measured room dimensions, /archimind approve to save a displayed plan, or /archimind render for the HD image and book."
COMMAND = {
    "name": "archimind",
    "description": "Work with your ArchiMind interior design assistant",
    "type": 1,
    "options": [
        {
            "type": 1,
            "name": "help",
            "description": "Show the ArchiMind design commands",
        },
        {
            "type": 1,
            "name": "ask",
            "description": "Ask a question or describe your design",
            "options": [
                {
                    "type": 3,
                    "name": "brief",
                    "description": "Question or change you want to propose",
                    "required": True,
                    "max_length": 1800,
                }
            ],
        },
        {
            "type": 1,
            "name": "photo",
            "description": "Send this room image to OpenAI for a furniture inventory",
            "options": [
                {
                    "type": 11,
                    "name": "image",
                    "description": "Room photograph, up to 8 MiB",
                    "required": True,
                },
                *[
                    {
                        "type": 10,
                        "name": dimension,
                        "description": f"Measured room {dimension} in metres",
                        "min_value": 1.5,
                        "max_value": 15,
                        "required": True,
                    }
                    for dimension in ("width", "depth")
                ],
            ],
        },
        {
            "type": 1,
            "name": "approve",
            "description": "Save the latest displayed design proposal",
        },
        {
            "type": 1,
            "name": "render",
            "description": "Request an HD image and client book for this revision",
        },
    ],
}


def execute(guild, channel, actor, interaction_id, data):
    if guild != os.environ["DISCORD_ALLOWED_GUILD_IDS"]:
        return "Open the ArchiMind pilot channel to use this command."
    parent = os.environ["DISCORD_ALLOWED_CHANNEL_IDS"]
    action = data["options"][0]
    name = action["name"]
    options = {o["name"]: o["value"] for o in action.get("options", [])}
    if channel != parent:
        meta = bridge.discord("GET", f"/channels/{channel}")
        if not (
            meta.get("guild_id") == guild
            and meta.get("parent_id") == parent
            and meta.get("type") == 12
            and meta.get("thread_metadata", {}).get("invitable") is False
        ):
            return "Use the pilot channel or your linked private design thread."
        with bridge.town.transaction() as q:
            bridge.store.binding(q, channel, actor)
    if name == "help":
        return HELP
    if channel == parent:
        if name == "ask":
            return bridge.guest(actor, options["brief"])
        return "Type ‘link Town’ here, then use this command in your private design thread."
    attachment = None
    if name == "photo":
        attachment = data["resolved"]["attachments"][str(options["image"])]
        text = f"review photos {options['width']} x {options['depth']} m"
    elif name == "ask":
        text = options["brief"]
    elif name in {"approve", "render"}:
        text = name
    else:
        return HELP
    return bridge.work(
        channel,
        actor,
        {"id": interaction_id, "content": text},
        review_attachment=attachment,
    )


class Commands(sdk.Client):
    async def setup_hook(self):
        guild = os.environ["DISCORD_ALLOWED_GUILD_IDS"]
        # POST upserts only our guild command. Bulk sync deletes other applications' workflows under this bot.
        await asyncio.to_thread(
            bridge.discord,
            "POST",
            f"/applications/{self.application_id}/guilds/{guild}/commands",
            json=COMMAND,
        )

    async def on_interaction(self, interaction):
        data = interaction.data or {}
        if (
            interaction.type != sdk.InteractionType.application_command
            or data.get("name") != COMMAND["name"]
        ):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            text = await asyncio.to_thread(
                execute,
                str(interaction.guild_id),
                str(interaction.channel_id),
                str(interaction.user.id),
                str(interaction.id),
                data,
            )
        except (bridge.town.Problem, ValueError) as exc:
            text = str(exc)[:1500]
        except Exception as exc:
            logging.getLogger(__name__).warning(
                "Slash command failed (%s)", type(exc).__name__
            )
            text = "ArchiMind could not complete that command. Check your project before trying again."
        await interaction.edit_original_response(
            content=text[:2000], allowed_mentions=sdk.AllowedMentions.none()
        )


if __name__ == "__main__":
    Commands(intents=sdk.Intents.none()).run(
        os.environ["DISCORD_BOT_TOKEN"], log_handler=None
    )
