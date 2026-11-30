# Discord design pilot

In the pilot channel, ask a general interior design question or type **link Town**. Follow the link in the private design thread, sign in to Town, and enter the confirmation there within 15 minutes. Leave the project ID empty to create a project or enter an existing project you own.

In the linked thread, upload one room photo at a time and supply measurements. Photos are stored as private references. Try **propose quiet study** for a furnished draft or send a free-form whole-home brief for the Town design team. Review the floor plan and type **approve** to save. The preview includes a walkthrough link and, from the second revision, matching overhead views. An approved home with a formal salon supports **Seat six at one table in the salon**. Request **render hd** for a Blender render and client book.

## Deployment and verification

Build from the repository root with the service Dockerfile. The image runs one native OpenClaw Discord gateway with a loopback event hook and an HTTP service on port 8914. Use a single always-on Linux instance with persistent PostgreSQL shared with Town. A Town worker must consume the live design queue. Provide DISCORD_BOT_TOKEN, DATABASE_URL and OPENAI_API_KEY through the hosting secret manager. Configure DISCORD_ALLOWED_GUILD_IDS and DISCORD_ALLOWED_CHANNEL_IDS with one server and one parent channel, ARCHIMIND_LINK_ORIGIN with the HTTPS linking service, TOWN_ORIGIN with the walkthrough frontend, and SUPABASE_URL and SUPABASE_ANON_KEY with the Town authentication settings. Grant the bot permission to read and send messages, create and send to private threads, and attach files in the pilot channel. Enable the Discord message content intent.

Run the local isolation and delivery check from the repository root:

```sh
PYTHONPATH=.:src python -m pytest -q tests/test_discord_pilot.py
```

For live acceptance, use two Discord users and two Town accounts. Request separate threads, upload distinct test photos, propose and approve edits, then request a render. Restart the gateway during delivery. Verify both walkthroughs reopen and each private thread receives its own files exactly once. HTTP health reports bridge availability. A reply to a new Discord message verifies the gateway connection.
