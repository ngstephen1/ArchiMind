# ArchiMind

ArchiMind turns a household brief into furnished floor plans you can compare, walk through and revise. Ask why a piece was placed, inspect the measurements behind the answer, then export a client book from the saved design.

[Open the design studio](https://archimind-town-walkthrough.vercel.app/) · [Open Town](https://archimind-town-walkthrough.vercel.app/?town=1) · [Watch the four-minute design story](https://youtu.be/936WIATbUJc) · [Watch the 68-second live demo](https://github.com/ngstephen1/ArchiMind/releases/download/town-photo-studio-demo-2026-11-28/ArchiMind-One-Home-Live-Design.mp4) · [Try the Discord pilot](services/discord/README.md)

![Cutaway of the six-room furnished Town home](docs/images/town-furnished-overview.jpg)

[Explore the furnished example locally](http://127.0.0.1:8790/?showcase=furnished&setting=meadow)

## Try a design

- **Try a brief without signing in.** Design a furnished room, apartment or multi-storey house. Walk it, make follow-up edits, and download the Blender render and PDF for each version. Glass Hall House and Split-Level Screen House have playable examples. [Guest studio guide](docs/developer/TOWN.md#guest-design-studio)
- **Compare two homes.** In local Town, or after signing in to hosted Town, choose **Design a home**. Describe the household, rooms and priorities. Inspect the agent results and measured trade-offs, then apply a layout.
- **Change a saved home.** Select the bedroom chair and ask to move it 30 cm away from the desk. Preview the move, save it and compare both revisions from the same camera. Catalog furnishing checks placement and flags required items without a verified fit. [House editor](docs/data/milestone7/README.md) · [Catalog furnishing](docs/developer/TOWN_FURNISHING.md)
- **Work from a photo.** In a linked private Discord thread, use `/archimind photo` with measured room dimensions to identify visible furniture. Review a proposed edit, approve it and request a render. [Discord commands and account linking](services/discord/README.md)
- **Present the result.** Open the six-room Studio House for room views, the material and furniture schedules, and a revision-specific client book. Field measurements are still needed to confirm physical fit. [Studio House guide](docs/developer/STUDIO_HOME.md)

## From room study to finished design

<p>
  <img src="docs/images/town-photo-layout.jpg" alt="Town Photo Studio shows an editable furniture layout from a room photo" width="48%">
  <img src="docs/data/nov24-fresh-book/r2-salon-doorway.jpg" alt="Daylit Studio House salon rendered in Blender Cycles" width="48%">
</p>

Photo Studio furniture study in Town and the rendered Studio House salon.

![Same camera across two saved bedroom revisions, with the writing chair moved away from the desk](docs/data/nov24-fresh-book/bedroom-desk-paired.jpg)

A 30 cm chair move shown from the same camera across two saved revisions.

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

![Town design workflow from a client brief through five parallel tasks to a saved revision, walkthrough and client book](docs/images/town-design-flow.svg)

## Project status

Hosted Town passed a two-account test for sign-in, saved edits and project isolation. The conference preview is public. The final designer handoff awaits owner rehearsal and release sign-off. The surveyed-bedroom study separately awaits current field measurements. [Hosted acceptance](https://github.com/ngstephen1/ArchiMind/issues/66) · [Release tracker](https://github.com/ngstephen1/ArchiMind/issues/54) · [Residential milestone](https://github.com/ngstephen1/ArchiMind/milestone/6)

## Credits

- **Project team:** [Nguyen Phan Nguyen](https://github.com/ngstephen1) and [Hieu Quang Ngo](https://github.com/hieungovt) built ArchiMind for ADS 5984, Agentic AI in Practice, at Virginia Tech.
- **Course guidance:** Thank you to [Professor Scott Mutchler (@smutchle)](https://github.com/smutchle) for teaching the course and guiding the project.
- **Furniture and materials:** Amazon.com and the [Amazon Berkeley Objects team](src/archimind/_viewer_assets/furniture/ABO_SOURCE_README.md) for catalog data and furniture models, including the Belaya desk. Eric Chadwick and Wayfair for the [Sheen Chair model](src/archimind/_viewer_assets/furniture/README.md). Poly Haven and ambientCG artists for the [3D models, materials and environment assets](src/archimind/_viewer_assets/packs/THIRD_PARTY_NOTICES.txt).
- **Open source:** Thanks to the communities behind Three.js, Blender, LangGraph, LangChain and OpenClaw, and to [Ran Li](https://github.com/ryannli) for the Spoken World recorder adapted in the viewer. See the [third-party notices](src/archimind/_viewer_assets/THIRD_PARTY_NOTICES.txt) for details.
