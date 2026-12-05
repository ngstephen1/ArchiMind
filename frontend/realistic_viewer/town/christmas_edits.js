export const rooms = [
  "salon",
  "study",
  "kitchen",
  "living",
  "bedroom",
  "bathroom",
];
export const ornaments = {
  salon: "Christmas tree",
  study: "cedar wreath",
  kitchen: "holiday table setting",
};
const targets = {
  salon: /\b(tree|fir|spruce)\b/i,
  study: /\bwreath\b/i,
  kitchen: /\b(table|place settings?|tablecloth|runner)\b/i,
};
const remove =
  /\b(remove|clear|undecorate|take down|take off|put away|strip|unset)\b/i;
const add =
  /\b(add|put|place(?!\s+settings?\b)|hang|set|decorate|dress|trim|bring|install|lay)\b/i;

export function applyEdit(previous, message) {
  const state = { ...previous };
  const parts = message
    .toLowerCase()
    .trim()
    .replace(/[.!?]+$/, "")
    .split(/[,;]|\b(?:and then|then|and|but)\b/);
  let enabled;
  let lastRoom;
  for (let part of parts) {
    part = part.trim();
    if (!part) continue;
    if (remove.test(part)) enabled = false;
    else if (add.test(part)) enabled = true;
    const matches = Object.keys(targets).filter((room) =>
      targets[room].test(part),
    );
    if (
      enabled === undefined ||
      matches.length !== 1 ||
      /\b(no|not|don['’]t|never|instead|or)\b/.test(part)
    )
      throw Error(
        "Try “Add a tree”, “Hang a wreath”, or “Decorate the table”. You can also remove each decoration.",
      );
    const room = matches[0];
    if (
      rooms.some(
        (other) =>
          other !== room && new RegExp("\\b" + other + "\\b").test(part),
      )
    )
      throw Error(
        "The tree is placed in the salon, the wreath in the study, and the table setting in the kitchen.",
      );
    state[room] = enabled;
    lastRoom = room;
  }
  if (!lastRoom) throw Error("Enter a decoration edit.");
  return { state, room: lastRoom };
}

export function asset(room, state, plate = false) {
  const variant = room in ornaments ? (state[room] ? "on" : "off") : "base";
  return (
    "./christmas/" + room + "-" + variant + (plate ? "-plate" : "") + ".jpg"
  );
}
