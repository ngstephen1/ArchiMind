# Compound questions in Town

Open the [portable home](../nov24-fresh-live/README.md), select revision 2, open **Client presentation**, and submit the following questions. The [actual answer matrix](matrix.json) records both the 1440 × 1000 and 390 × 844 browser passes. The [bedroom measurements](../nov24-fresh-live/paired-measurements.json) identify the two input snapshots and geometry.

| Request | Expected evidence |
| --- | --- |
| Will the bedroom chair fit under Belaya with minimal noise transfer to the study? | Bedroom desk-chair and belaya. Revision 2 records a 0.36 m footprint gap. Ask for clear width, underside and chair arm height. Sound transfer to the study needs separate evidence. |
| Verify if the bedroom chair’s position changed between revisions. | The same project, bedroom desk-chair and belaya in revisions 1 and 2. The chair moved 0.300 m and its closest gap increased from 0.060 to 0.360 m. |
| Does the bedroom chair fit under Belaya after I changed its position? | Use the displayed revision. The operating envelope still needs measurements. |
| Will the bedroom chair fit under the study desk? | Identify the bedroom chair and study desk separately. A gap between two room-local footprints would have no physical interpretation. |
| How far is the living room desk from its window? | The saved living room has no desk. |
| Between Belaya and the study desk, would the bedroom chair fit under it? | Ask which desk the client meant before measuring. |

The [regression suite](../../../frontend/realistic_viewer/tests/town_explanation.test.js) also exercises rephrased acoustic clauses, two chairs in one room, a unique named alias, a replaced model under the same reservation and a hypothetical move. Public examples are development data. Independent evaluation cases stay separate.

[Desktop](board-1440.jpg) · [Narrow viewport](board-390.jpg)
