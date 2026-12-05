import test from "node:test";
import assert from "node:assert/strict";
import { applyEdit, asset } from "../town/christmas_edits.js";

test("compound decorations accumulate and can be removed independently", () => {
  const empty = { salon: false, study: false, kitchen: false };
  const { state } = applyEdit(
    empty,
    "Add a tree, hang a wreath, and decorate the table.",
  );
  assert.deepEqual(state, { salon: true, study: true, kitchen: true });
  assert.deepEqual(applyEdit(state, "Remove the wreath").state, {
    salon: true,
    study: false,
    kitchen: true,
  });
  assert.deepEqual(
    applyEdit(state, "Remove the tree and the place settings").state,
    {
      salon: false,
      study: true,
      kitchen: false,
    },
  );
  assert.equal(empty.salon, false);
  assert.equal(asset("salon", state, true), "./christmas/salon-on-plate.jpg");
});

test("an unsupported room or ambiguous request cannot partially apply the edit", () => {
  const empty = { salon: false, study: false, kitchen: false };
  for (const prompt of [
    "hang a wreath in the bedroom",
    "add a tree and repaint the walls",
    "don't add a tree",
    "add a tree but no wreath",
  ]) {
    assert.throws(() => applyEdit(empty, prompt));
    assert.equal(empty.salon, false);
  }
});
