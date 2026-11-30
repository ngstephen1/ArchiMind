# Discord design pilot

In the pilot channel, ask a general interior design question or type **link Town**. Follow the link in the private design thread, sign in to Town, and enter the confirmation there within 15 minutes. Leave the project ID empty to create a project or enter an existing project you own.

In the linked thread, upload one room photo at a time and supply measurements. Photos are stored as private references. To send them to OpenAI for a visible furniture inventory, type **review photos 3 x 4 m**, substituting measured room dimensions. A rendering can also be used as a clearly identified test reference. Try **propose quiet study** for a furnished draft or send a free-form whole-home brief for the Town design team. Review the floor plan and type **approve** to save. The preview includes a walkthrough link and, from the second revision, matching overhead views. An approved home with a formal salon supports **Seat six at one table in the salon**. Try **Move the bedroom desk chair 30 cm away from the desk**, review the plan, and approve the change. Ask **Will this bedroom chair fit under the desk?** for the modeled gap and the outstanding field measurements. Request **render hd** for a Blender render and client book.

Type **/archimind** to see the native Discord commands. In a linked private thread, **/archimind photo** takes an image and the measured room width and depth in metres. Submitting it sends that single image to OpenAI for a furniture inventory. Ordinary uploads still use the separate private-reference and review steps.

## Deployment and verification

Build from the repository root with the service Dockerfile. The image runs one native OpenClaw Discord gateway with a loopback event hook and an HTTP service on port 8914. Use a single always-on Linux instance with persistent PostgreSQL shared with Town. Enable ARCHIMIND_ENABLE_OPENAI_STUDIO=1 for live chat and design. Configure TOWN_DAILY_MODEL_CALLS, TOWN_CALL_RESERVE_MICROUSD and TOWN_DAILY_MICROUSD on the bridge and worker. A Town worker must consume the live design queue. Provide DISCORD_BOT_TOKEN, DATABASE_URL and OPENAI_API_KEY through the hosting secret manager. Configure DISCORD_ALLOWED_GUILD_IDS and DISCORD_ALLOWED_CHANNEL_IDS with one server and one parent channel, ARCHIMIND_LINK_ORIGIN with the HTTPS linking service, TOWN_ORIGIN with the walkthrough frontend, and SUPABASE_URL and SUPABASE_ANON_KEY with the Town authentication settings. Grant the bot permission to View Channel, Read Message History and Send Messages, create and send to private threads, and attach files in the pilot channel. Enable the Discord message content intent.

Run the local isolation and delivery check from the repository root:

```sh
PYTHONPATH=.:src python -m pytest -q tests/test_discord_pilot.py
```

For live acceptance, use two Discord users and two Town accounts. Request separate threads, upload distinct test photos, propose and approve edits, then request a render. Restart the gateway during delivery. Verify both walkthroughs reopen and each private thread receives its own files exactly once. HTTP health reports bridge availability. A reply to a new Discord message verifies the gateway connection.

### Always-on hosting

The gateway uses one always-on Cloud Run instance with instance-based billing and CPU allocated between HTTP requests. Set ARCHIMIND_RENDER_JOB to the fully qualified Cloud Run Job resource for the on-demand renderer. Configure that job to execute `python -m services.discord.render_worker` from the same image with the Town database, Discord bot token, channel allowlist, and frontend origin. Grant the gateway service account the Cloud Run Invoker role on that job. The renderer uses the official Blender 5.1.2 Linux build and prints a local, revision-specific book. It can run separately while chat continues.

The pilot limits full-quality requests to twelve per rolling 30 days, three pending simultaneously. Guest chat permits 60 requests per rolling day, and photo interpretation permits three. Live whole-home design uses the existing Town provider allowance. These application limits constrain usage. Cloud billing remains usage-based.
