# Furnished Town drafts and Blender proof images

Open **Furnished showcase** in Town to see the six-room house using the detailed furniture profile. This is a separate snapshot of the checked furnished residence. It preserves its floor plan and furniture reservations. The profile pairs the existing released assets with modeled furniture such as cabinets, counters, seating groups, tables and fixtures. Both Town and Blender read the same parts and finish IDs. Town prioritizes interactive performance, and Blender Cycles calculates the light and material response for presentation images.

## Design with the catalog

In **Design a home**, open **Require additional furniture** and select a room and item. Explicit requests such as “I need a chair in the study” also enter the catalog check. Town prefers models from the selected style pack and checks each proposed placement against the room, furniture, windows and modeled passages. Automatic additions can include a living-room chair, bedroom storage or floor lamps where appropriate and space allows.

Under **Layouts**, review the selected model, dimensions and checked passage. Some pieces have alternative releases with the same dimensions. Use the swap menu and preview the result before applying. The server saves the chosen release and SHA-256 with the design. The local database is SQLite and the hosted design service uses its existing Postgres schema. The model files come from the released asset registry bundled with the app.

If a required model is unavailable or cannot fit, Town names the room and item and leaves the draft available for review. Revise the requirement, choose a room with available space, or add a licensed and dimension-checked model to the release registry to resolve the gap. A procedural model in the walkthrough does not establish that a purchasable product fits. Site clearances and product dimensions still require verification.

## Render the same furniture in Blender

Export the saved Town project snapshot containing `project`, `revision` and `home`. Run these commands from the repository root with Node and Blender installed.

```sh
node frontend/realistic_viewer/town/export-home.mjs snapshot.json manifest.json
node frontend/realistic_viewer/town/export-saved-style.mjs snapshot.json manifest.json saved-style.json
blender -b --disable-autoexec --python-exit-code 1 -P scripts/render_studio_home.py -- \
  manifest.json output/furniture-proof --saved-style saved-style.json --quick-proof
```

The proof folder contains the packed editable scene, PNGs and an asset receipt. The approved [Belaya desk attribution](../../src/archimind/_viewer_assets/furniture/BELAYA_ATTRIBUTION.txt) and the materials in the [bedroom surface manifest](../../frontend/realistic_viewer/town/materials/bedroom-sources.json) document the existing sources. The detailed showcase reuses the [licensed woodland meadow panorama](../../frontend/realistic_viewer/town/materials/meadow-source.md) for its views out of windows. For a fixed camera across revisions, use [the saved Town presentation workflow](RENDER_SAVED_TOWN_PRESENTATION.md).
