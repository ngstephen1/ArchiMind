# ArchiMind

ArchiMind turns a household brief into furnished floor plans you can compare, walk through and revise. Ask why a piece was placed, inspect the measurements behind the answer, then export a client book from the saved design.

[Open Town](https://archimind-town-walkthrough.vercel.app/) · [Watch the four-minute design story](https://youtu.be/936WIATbUJc) · [Watch the 68-second live demo](https://github.com/ngstephen1/ArchiMind/releases/download/town-photo-studio-demo-2026-11-28/ArchiMind-One-Home-Live-Design.mp4) · [Try the Discord pilot](services/discord/README.md)

![Cutaway of the six-room furnished Town home](docs/images/town-furnished-overview.jpg)

[Explore the furnished example locally](http://127.0.0.1:8790/?showcase=furnished&setting=meadow)

## Try a design

- **Compare two homes.** In local Town, or after signing in to hosted Town, choose **Design a home**. Describe the household, rooms and priorities. Inspect the agent results and measured trade-offs, then apply a layout.
- **Change a saved home.** Select the bedroom chair and ask to move it 30 cm away from the desk. Preview the move, save it and compare both revisions from the same camera. Catalog furnishing checks placement and flags required items without a verified fit. [House editor](docs/data/milestone7/README.md) · [Catalog furnishing](docs/developer/TOWN_FURNISHING.md)
- **Work from a photo.** In a linked private Discord thread, use `/archimind photo` with measured room dimensions to identify visible furniture. Review a proposed edit, approve it and request a render. [Discord commands and account linking](services/discord/README.md)
- **Present the result.** Open the six-room Studio House for room views, the material and furniture schedules, and a revision-specific client book. Field measurements are still needed to confirm physical fit. [Studio House guide](docs/developer/STUDIO_HOME.md)

## Quick start

Use Python 3.11 or newer and Node.js 20 or newer. From the repository root, run:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]" -r services/town/requirements.txt
npm ci --prefix frontend/realistic_viewer
```

| Experience | Run from the repository root |
| --- | --- |
| [Town](http://127.0.0.1:8790) and [home editor](http://127.0.0.1:8791) | `.venv/bin/python scripts/run_town.py` |
| [Room planner](http://127.0.0.1:8501) and [offline 3D Studio](http://127.0.0.1:8501/?workspace=studio) | `.venv/bin/python -m streamlit run app.py --server.port 8501` |
| [Bedroom Chat](http://127.0.0.1:8502) | `.venv/bin/python scripts/run_chat.py --port 8502` |
| [Live 3D Studio](http://127.0.0.1:8503/?workspace=studio) | `.venv/bin/python scripts/run_studio.py --port 8503` |

For a first offline run, open 3D Studio and choose **Load example furnishing plan → Build 3D room**. For live interpretation, configure the server-side `OPENAI_API_KEY` in the ignored root `.env` and enable the features described in the [Town guide](docs/developer/TOWN.md). Run the Python suite with `.venv/bin/python -m pytest -q`.

## How it works

Town runs five design tasks in parallel. OpenAI interprets briefs and reviews design evidence. Python, Pydantic and Shapely check room data, placement and routes. Three.js displays the walkable home, and Blender Cycles renders saved revisions. A separate LangGraph workflow coordinates room-level design. [Architecture diagram](docs/images/ArchiMind_Architecture.svg) · [Room workflow](docs/developer/LAYOUT_WORKFLOW.md) · [Furniture retrieval](docs/developer/FURNITURE_RETRIEVAL_ARCHITECTURE.md)

<img src="docs/assets/python.svg" alt="python" height="24"> <img src="docs/assets/streamlit.svg" alt="streamlit" height="24"> <img src="docs/assets/openai.svg" alt="openai" height="24"> <img src="docs/assets/langgraph.svg" alt="langgraph" height="24"> <img src="docs/assets/threejs.svg" alt="threejs" height="24"> <img src="docs/assets/blender.svg" alt="blender" height="24"> <img src="docs/assets/rhino.svg" alt="rhino" height="24"> <img src="docs/assets/supabase.svg" alt="supabase" height="24"> <img src="docs/assets/vercel.svg" alt="vercel" height="24">

## Project status

Hosted Town passed a two-account test for sign-in, saved edits and project isolation. The conference preview is public. The final designer handoff awaits owner rehearsal and release sign-off. The surveyed-bedroom study separately awaits current field measurements. [Hosted acceptance](https://github.com/ngstephen1/ArchiMind/issues/66) · [Release tracker](https://github.com/ngstephen1/ArchiMind/issues/54) · [Residential milestone](https://github.com/ngstephen1/ArchiMind/milestone/6)
