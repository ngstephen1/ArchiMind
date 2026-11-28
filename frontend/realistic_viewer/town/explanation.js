import { studioFurniture } from "./studio_furniture.js";
import { PRODUCT_ASSETS } from "../src/product_assets.js";

// Distances are plan measurements from the selected revision, expressed in metres.
function gap(a, b) {
  const dx = Math.max(0, a.x_m - b.x_m - b.width_m, b.x_m - a.x_m - a.width_m);
  const dy = Math.max(0, a.y_m - b.y_m - b.depth_m, b.y_m - a.y_m - a.depth_m);
  return Math.hypot(dx, dy);
}

function deskWindow(room, desk, tabletop = null) {
  if (!desk) return "This room has no recorded desk for a desk-to-window measurement.";
  if (!room.windows.length) return "This room has no recorded window for a desk-to-window measurement.";
  const [centerX, centerY] = tabletop?.xyz ?? [desk.x_m + desk.width_m / 2, desk.y_m + desk.depth_m / 2];
  const measured = room.windows.map(w => {
    const middle = w.offset_m + w.width_m / 2;
    const x = w.wall === "west" ? 0 : w.wall === "east" ? room.width_m : middle;
    const y = w.wall === "south" ? 0 : w.wall === "north" ? room.depth_m : middle;
    return {opening: w, distance: Math.hypot(centerX - x, centerY - y)};
  }).sort((a, b) => a.distance - b.distance);
  const {opening, distance} = measured[0];
  const name = desk.id === "belaya" ? "Belaya" : desk.name;
  return name + " is " + distance.toFixed(2) + " m from the nearest window center on the " + opening.wall +
    " wall, measured center to center in plan. Source: " + room.id + " " + desk.id +
    (tabletop ? " tabletop and window " : " footprint and window ") + opening.id + ". This measures proximity. Placement intent and screen glare have not been established.";
}

export function isSavedDesignQuestion(question) {
  return /^why\b/i.test(question.trim()) &&
    !/\b(?:then|also|redesign|change)\b/i.test(question);
}

export function isUnambiguousSavedDesignQuestion(question) {
  const text = question.trim();
  if (!isSavedDesignQuestion(text)) return false;
  const action = /(?:\b(?:and|but|please|i mean)\s+|,\s*|^)(?:(?:can|could|would|will) you\s+)?(?:please\s+)?(?:move|shift|replace|remove|add|edit|start|make|create|generate|apply|redo|swap)\b/i;
  if (action.test(text)) return false;
  const [, ...details] = text.split(/[.!?;]+(?=\s|$)/).map(part => part.trim()).filter(Boolean);
  return details.every(detail =>
    /^(?:i mean|i(?:'m| am) referring to)\s+the\s+[\p{L}\d][\p{L}\d -]*$/iu.test(detail) &&
    !/\b(?:(?:can|could|would|will) you|move|shift|replace|remove|add|edit|start|make|create|generate|apply|redo|swap)\b/i.test(detail)
  );
}

export function asksChairChange(question) {
  return planQuestions(question.trim().replace(/\s+/g, " ")).some(isBedroomChairComparison);
}

// A room can be named before a furniture noun or as a qualifier after it.
// Keep both identities when comparing alternatives instead of picking the first.
function words(value) {
  return " " + value.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim() + " ";
}

const roomScope = /^(?:in|inside|for) (?:the |my |our )?(bedroom|study|living room|salon|kitchen(?: dining)?|bathroom)\b/i;
const roomMention = /\b(bedroom|study|living room|salon|kitchen|bathroom)\b/i;

function furnitureNoun(kind) {
  const pattern = kind === "chair" ? "(?:(?:desk|writing)[ -])?chairs?" : "(?:(?:writing[ -])?desks?(?![ -]chairs?\\b)|work[ -]?tables?|writing[ -]suites?)";
  return new RegExp("\\b" + pattern + "\\b", "i");
}

function qualifiedFurniture(kind) {
  const room = "(bedroom|study|living(?: room)?|salon|bathroom|kitchen(?: dining)?)";
  const noun = furnitureNoun(kind).source;
  const qualifier = "(?:the |our |my )?";
  const relative = "(?:(?:that|which)(?:['’]s| is| are) )?";
  return new RegExp("\\b" + room + "(?:'s|’s)?[ -]+" + noun + "\\b|\\b" + noun + " " + relative + "(?:in|from|inside) " + qualifier + room + "\\b", "gi");
}

function furnitureRooms(question, kind, home) {
  const rooms = [];
  const unqualified = question.replace(qualifiedFurniture(kind), (_, before, after) => {
    rooms.push((before || after).split(" ")[0].toLowerCase());
    return " ";
  });
  // Look up the remaining proper names in this revision. A room-qualified
  // noun has already been consumed and cannot also match an alias elsewhere.
  const prefix = roomScope.exec(question);
  const scopedNoun = prefix && furnitureNoun(kind).test(unqualified);
  if (kind === "chair" && !rooms.length && scopedNoun)
    return [prefix[1].split(" ")[0].toLowerCase()];
  const rest = words(unqualified);
  for (const {design} of home?.rooms ?? []) {
    const named = design.furniture.some(item => item.category === kind &&
      [item.id, item.name].some(label => label && rest.includes(words(label))));
    if (named) rooms.push(design.room.id.split("-")[0]);
  }
  if (!rooms.length && scopedNoun) rooms.push(prefix[1].split(" ")[0].toLowerCase());
  return [...new Set(rooms)];
}

function unresolvedFurnitureRoom(clause, home) {
  let remainder = words(clause.replace(roomScope, "").replace(qualifiedFurniture("chair"), "").replace(qualifiedFurniture("desk"), ""));
  for (const {design} of home?.rooms ?? []) {
    for (const item of design.furniture.filter(f => ["chair", "desk"].includes(f.category))) {
      for (const label of [item.name, item.id]) {
        if (label) remainder = remainder.replace(words(design.room.id + " " + label), " ");
      }
    }
  }
  return roomMention.test(remainder);
}

function proposedPosition(q) {
  // Resolve an explicit hypothetical move. A modal can also introduce a
  // polite request or ask whether the present chair fits.
  return /\bif\b[^?]*\b(?:were|would be|could be|were to be) (?:to be )?(?:moved|shifted|repositioned)\b/i.test(q) ||
    /\bif (?:i|we|you) (?:move|moved|shift|shifted|reposition|repositioned)\b/i.test(q) ||
    /\bhow (?:would|might|will)\b[^?]*\bposition (?:change|differ)\b/i.test(q);
}

function ambiguousConditional(q) {
  // Only these explicit requests to inspect past state can use "if" in a
  // saved-position comparison. Keep other conditionals out of the history path.
  return /\bif\b/i.test(q.replace(/\b(?:to see|tell (?:me|us)|check|verify|confirm) if\b/gi, ""));
}

function isBedroomChairComparison(question) {
  const q = question.toLowerCase();
  if (!/\bchair\b/.test(q) || proposedPosition(q) || ambiguousConditional(q)) return false;
  // Room names after a separate completed edit describe context. Time markers
  // still come from the complete question.
  const subject = q.split(/\bafter (?:adjusting|editing|repositioning)\b/, 1)[0];
  if (/\b(fits?|slides?|tucks?|clearances?)\b/.test(subject)) return false;
  const [room, secondChairRoom] = furnitureRooms(subject, "chair");
  if (secondChairRoom || furnitureRooms(subject, "desk").some(id => id !== "bedroom")) return false;
  if (room ? room !== "bedroom" : /\b(study|living|salon|bathroom|kitchen)\b/.test(subject)) return false;
  const comparison = /\b(compare|compared|comparison|difference|changes?|changed|moved|shifted)\b/.test(q);
  const history = /\b(revisions?|before|after|previously|earlier)\b/.test(q);
  if (comparison && history) return true;
  return /\bdid\b.*\b(move|shift|change)\b|\bchanged when\b|\bdisplacement\b|\bprevious revision\b/.test(q);
}

export function asksZoningTradeoff(question) {
  return /\b(zoning|gallery|service[- ]core|A\s*\/\s*B)\b/i.test(question) &&
    /\b(compare|between|difference|trade[- ]?offs?)\b/i.test(question);
}

const zoningNames = {gallery: "Gallery", "service-core": "Grouped service core"};

function zoningEvidence(home) {
  const measure = home.evidence?.comparison;
  if (!zoningNames[home.zoning] || !measure) return "";
  const routes = measure.routes.map(row =>
    `${row.room} to ${row.target} via hall ${row.distance_m.toFixed(2)} m`
  );
  const opening = measure.direct_service;
  const connection = opening
    ? `Direct kitchen-to-salon opening ${opening.door_id}, ${opening.crossing_m.toFixed(2)} m checked crossing segment.`
    : "Kitchen and salon connect through the gallery hall.";
  return [zoningNames[home.zoning] + ".", connection,
    routes.length ? "Modeled entrance-to-entrance routes: " + routes.join(", ") + "." : ""]
    .filter(Boolean).join(" ");
}

function zoningComparison(home, manifest, previous) {
  const selected = zoningEvidence(home);
  const peer = previous?.home;
  const compatible = manifest?.home_id === home.id &&
    Boolean(manifest?.project) && manifest.project === previous?.project &&
    Number.isInteger(previous?.revision) && manifest.revision === previous.revision + 1 &&
    peer && home.width === peer.width && home.depth === peer.depth &&
    home.zoning !== peer.zoning;
  const other = compatible ? zoningEvidence(peer) : "";
  if (!selected || !other)
    return [selected, "A side-by-side comparison needs consecutive saved gallery and service-core revisions of this project on the same shell."].filter(Boolean).join(" ");
  return `Revision ${previous.revision}. ${other} Revision ${manifest.revision}. ${selected} The shared opening measurement covers the crossing only.`;
}

function chairChange(home, manifest, previous) {
  if (!manifest || manifest.home_id !== home.id || !previous ||
      manifest.project !== previous.project || manifest.revision !== previous.revision + 1)
    return "A chair comparison needs this saved revision and the preceding revision of the same project.";
  const pair = h => {
    const items = h?.rooms?.find(p => p.design.room.id === "bedroom")?.design.furniture || [];
    return ["desk-chair", "belaya"].map(id => items.find(f => f.id === id));
  };
  const [oldChair, oldDesk] = pair(previous.home);
  const [chair, desk] = pair(home);
  if (!oldChair || !oldDesk || !chair || !desk) return "Both revisions must contain bedroom desk-chair and belaya.";
  const model = h => {
    const part = h.rooms.find(r => r.design.room.id === "bedroom");
    return part.designer_chair?.binding?.sha256 ?? part.designer_chair?.name ?? null;
  };
  if (model(previous.home) !== model(home) || oldChair.name !== chair.name) {
    const name = h => {
      const part = h.rooms.find(r => r.design.room.id === "bedroom");
      return part.designer_chair?.name ?? part.design.furniture.find(f => f.id === "desk-chair").name;
    };
    return `Bedroom desk-chair was replaced: revision ${previous.revision} contains ${name(previous.home)}; revision ${manifest.revision} contains ${name(home)}. Both records reference the desk belaya. The reservation is shared; these are different chair models, so this is not a measured move of the same piece.`;
  }
  const position = f => "(" + f.x_m.toFixed(3) + ", " + f.y_m.toFixed(3) + ") m";
  return "Bedroom desk-chair footprint origin, revision " + previous.revision + ": " + position(oldChair) +
    "; revision " + manifest.revision + ": " + position(chair) +
    ". Displacement: " + Math.hypot(chair.x_m-oldChair.x_m, chair.y_m-oldChair.y_m).toFixed(3) +
    " m. Closest footprint gap to belaya: " + gap(oldChair,oldDesk).toFixed(3) +
    " m before and " + gap(chair,desk).toFixed(3) + " m after. Source: saved bedroom furniture coordinates.";
}

// A question about installation can include several independent evidence requests.
// Bind furniture measurements to the clause that names the item and its room.
const acousticEvidence = /\b(acoustics?|acoustically|nois(?:e|y)|quiet(?:ness|er)?(?!\s+(?:study|bedroom|salon|living room)\b(?!\s+(?:for|during)\b))|privacy|private(?= enough| for (?:calls?|meetings?))|overhear|hear(?! (?:more |something )?(?:why|about|how|from you)\b)|sound(?:proof(?:ing)?|proofed|[- ](?:isolation|transfer|transmission|insulation|proof))?|decibels?)\b/i;
const supplierEvidence = /\b(suppliers?|vendors?|(?:can|could) (?:i|we) (?:order|buy|purchase)|stock availability|retailers?|merchants?|backorders?|lead[- ]times?|in[- ]stock|ship(?:ping|ment)?|delivery(?: dates?)?|availability to purchase|available (?:to (?:order|buy|purchase)|for (?:purchase|delivery))|purchase availability)\b/i;

function asksFurnitureFit(clause, home) {
  return /\b(fits?|slides?|tucks?|under|underneath|beneath|clearances?)\b/i.test(clause) &&
    (/\b(chairs?|desks?|tables?|worktables?)\b/i.test(clause) || furnitureRooms(clause, "chair", home).length > 0);
}

// Separate a trailing acoustic condition only when it adds no furniture target.
// Unbound rooms in other fit clauses reach the clarification path.
function furnitureQuestion(piece, home) {
  const condition = /\s+(?:without|while|with)\s+/ig;
  for (const match of [...piece.matchAll(condition)].reverse()) {
    const question = piece.slice(0, match.index);
    const tail = piece.slice(match.index + match[0].length);
    const conditional = tail.search(/\b(?:if|unless|suppose|assuming)\b/i);
    const context = conditional < 0 ? tail : tail.slice(0, conditional);
    if (asksFurnitureFit(question) && acousticEvidence.test(context) &&
        !["chair", "desk"].some(kind => furnitureNoun(kind).test(context) || furnitureRooms(context, kind, home).length))
      return conditional < 0 ? question : question + " " + tail.slice(conditional);
  }
  return piece;
}

function planQuestions(question, home) {
  const scoped = question.replace(/\bvs\.(?=\s*\d)/gi, "versus").replace(/\b((?:in|for|inside) (?:the |my |our )?(?:study|bedroom|salon|living room|bathroom|kitchen)),/gi, "$1");
  const clauses = scoped.split(/(?<=\?)|[!;]|\.(?!\d)/).flatMap(sentence => {
    // Keep a fronted list of candidate pieces with its question, then split
    // subsequent independent requests in the usual way.
    const joined = sentence.trim().replace(/^(between [^,?!;]+),\s*(?=(?:would|will|does|could|can)\b)/i, "$1 ");
    const pieces = joined.split(/(?:,\s*(?:and\s+)?|\s+and\s+)(?=(?:that|whether|can|could|is|are|will|would|does|do|how|what|which|verify)\b)/i);
    const prefix = roomScope.exec(sentence.trim());
    return pieces.map(piece => furnitureQuestion(piece, home)).map((piece, i) => {
      if (!prefix || !i || roomScope.test(piece)) return piece;
      const chairNeedsScope = /\bchairs?\b/i.test(piece) && asksFurnitureFit(piece)
        && !furnitureRooms(piece, "chair", home).length;
      // Only inherit a room when every room named in the clause is already
      // accounted for by an explicit chair or desk reference.
      if (chairNeedsScope && unresolvedFurnitureRoom(piece)) return piece;
      const lacksSubjectRoom = !roomMention.test(piece) && !furnitureRooms(piece, "desk", home).length;
      return chairNeedsScope || lacksSubjectRoom ? prefix[0] + " " + piece : piece;
    });
  });
  return clauses.map(clause => clause.trim()).filter(clause => /[\p{L}\p{N}]/u.test(clause) && (
    (!acousticEvidence.test(clause) && !supplierEvidence.test(clause)) ||
    asksFurnitureFit(clause) || isBedroomChairComparison(clause) ||
    (/\b(distance|how far|proximity|gap|width|height|measure)\b/i.test(clause) && /\b(chairs?|desk|window)\b/i.test(clause)) ||
    /\b(storage|wardrobe|seating capacity|task[- ]light(?:ing)?|reading light|desk lamp|bedside lamp)\b/i.test(clause) ||
    asksZoningTradeoff(clause)
  ));
}

// Resolve actual objects before using local footprint coordinates. Numbers from
// two rooms cannot be subtracted as though both used the same coordinate system.
function furnitureCandidates(home, text, kind, roomId) {
  const room = home.rooms.find(part => part.design.room.id.split("-")[0] === roomId);
  const items = room?.design.furniture.filter(item => item.category === kind) ?? [];
  const normalized = words(text);
  const exact = items.filter(item => [item.id, item.name].some(label => label && normalized.includes(words(label))));
  return exact.length ? exact : items;
}

function fitEvidence(home, clause, manifest, chairRoom, deskRoom) {
  if (manifest && manifest.home_id !== home.id)
    return "The saved manifest does not identify this home. Reopen the revision before checking its furniture.";
  const chairs = furnitureCandidates(home, clause, "chair", chairRoom);
  const desks = furnitureCandidates(home, clause, "desk", deskRoom);
  if (/\b(?:other|another|either)\s+(?:(?:writing|desk|study|bedroom) )?(?:chair|desk|worktable)\b/i.test(clause))
    return "Which chair and desk should I check? Name one pair and its room for each arrangement.";
  if (chairs.length > 1 || desks.length > 1)
    return "Which chair and desk pair should I check? Identify the pieces: " +
      [...chairs.map(item => chairRoom + " " + item.id), ...desks.map(item => deskRoom + " " + item.id)].join(", ") + ".";
  if (chairRoom !== deskRoom)
    return "The chair is in the " + chairRoom + (chairs[0] ? " (" + chairs[0].id + ")" : "") +
      " and the requested desk is in the " + deskRoom + (desks[0] ? " (" + desks[0].id + ")" : "") +
      ". To check fit at that desk, identify both items and measure the chair width and arm height, clear width between supports, and floor-to-underside height.";
  if (!chairs.length || !desks.length) return null;
  const chair = chairs[0], desk = desks[0];
  const source = "Source: " + chairRoom + " " + chair.id + " and " + desk.id + " footprints" +
    (manifest ? " in revision " + manifest.revision : "") + ".";
  const verify = "Under-desk knee clearance has not been measured. Can you provide the clear width between supports, floor-to-underside height and chair arm height?";
  if (proposedPosition(clause) || /\b(?:if|suppose|assuming|instead)\b.*\b(?:move|shift|rotate|replace|swap)\w*\b/i.test(clause))
    return "Preview the proposed furniture arrangement first. " + verify + " " + source;
  const native = chair.id === "desk-chair" && home.rooms.find(part => part.design.room.id === chairRoom)?.designer_chair;
  const dimensions = native
    ? native.name + " has a native width of " + native.dimensions_wdh_m[0].toFixed(2) + " m. Its reserved footprint is " + chair.width_m.toFixed(2) + " × " + chair.depth_m.toFixed(2) + " m."
    : (chair.id === "desk-chair" ? "The writing chair" : chair.name) + " is " + chair.width_m.toFixed(2) + " m wide.";
  return dimensions + " The closest edges of its footprint and the desk are " + gap(chair, desk).toFixed(2) +
    " m apart. " + verify + " " + source;
}

function namedRevisions(clause) {
  const inferredNumber = String.raw`\d+\b(?!\s*(?:cm|mm|m|metres?|meters?|degrees?|chairs?|seats?)\b)`;
  const prefix = String.raw`(?:revisions?\s+|r)`;
  const join = String.raw`(?:,\s*(?:and\s+)?|and|to|vs\.?|versus|[–-])`;
  const list = new RegExp(String.raw`\b${prefix}\d+\b(?:\s*${join}\s*(?:${prefix}\d+\b|${inferredNumber}))*`, "gi");
  return [...new Set((clause.match(list) ?? []).flatMap(match => match.match(/\d+/g).map(Number)))];
}

function unavailableRevision(clause, named, manifest, previous) {
  if (!named.length) return false;
  if (!manifest || !named.includes(manifest.revision)) return true;
  const available = [manifest.revision];
  if ((isBedroomChairComparison(clause) || asksZoningTradeoff(clause)) &&
      manifest.project && previous?.project === manifest.project &&
      previous.revision === manifest.revision - 1) available.push(previous.revision);
  return named.some(revision => !available.includes(revision));
}

function bindPronouns(clause, context, home) {
  const subject = /\b((?:would|will|does|could|can) )(?:(?:it|that one|this one))(?= (?:still )?(?:fit|slide|tuck|move)\b)/i;
  const target = /\b((?:under(?:neath)?|beneath|fit(?:s)? (?:at|with)) )(?:it|them|(?:that|this) one|(?:that|this)(?=$|[,;.!?]|\s+(?:in|after|before|with|while|if)\b))\b/i;
  for (const [kind, role] of [["chair", subject], ["desk", target]]) {
    if (!role.test(clause)) continue;
    const rooms = furnitureRooms(context, kind, home);
    const candidates = rooms.flatMap(id => furnitureCandidates(home, context, kind, id));
    if (rooms.length !== 1 || candidates.length > 1) return null;
    // A room-qualified noun stays usable for an unmodeled study chair too.
    const reference = rooms[0] + " " + (candidates[0]?.id ?? kind);
    clause = clause.replace(role, "$1the " + reference);
  }
  return clause;
}

export function explanation(home, question, manifest = null, previous = null) {
  question = question.trim().replace(/\s+/g, " ");
  const acoustic = acousticEvidence.test(question)
    || (/\bquiet\b/i.test(question) && /\b(?:calls?|meetings?)\b/i.test(question));
  const supplier = supplierEvidence.test(question);
  if (!home?.rooms?.length) return "Open a saved design before asking for room measurements.";
  const plan = planQuestions(question, home);
  let lastNamed = [];
  const answers = [...new Set(plan.map((clause, i) => {
    const named = namedRevisions(clause);
    const referring = /\b(?:that|same|those) revisions?\b/i.test(clause);
    if (!referring || named.length) lastNamed = named.length ? named : [manifest?.revision];
    if ((referring && lastNamed.length !== 1) ||
        unavailableRevision(clause, referring ? lastNamed : named, manifest, previous))
      return "Open the requested saved revision before measuring. A history comparison uses consecutive revisions of one project.";
    // A list of candidate items can be a lead-in to a follow-up, rather
    // than a request to calculate a measurement for the list itself.
    if (!clause.endsWith("?") && i + 1 < plan.length && /\b(?:it|that one|this one|them)\b/i.test(plan[i + 1]) &&
        !/^(?:(?:and|also|please)\s+)*(?:what|where|why|which|how|whether|did|does|do|will|was|were|can|could|would|is|are|has|have|compare|check|verify|measure)\b/i.test(clause) &&
        !/\b(?:what|where|why|which|how|whether|moved?|shifted?|compare|check|verify|distance|gap|clearance|fit|measure|changed)\b/i.test(clause))
      return "";
    const resolved = bindPronouns(clause, plan.slice(0, i + 1).join(" "), home);
    if (resolved === null) return "Which chair and desk should I check? Name both pieces and their rooms.";
    return explainPlan(home, resolved, manifest, previous);
  }))];
  if (plan.some(clause => asksFurnitureFit(clause) && !isBedroomChairComparison(clause) &&
      (/\brevisions\b|\bbefore and after\b/i.test(clause) ||
       (/\b(compare|compared|comparison|fit (?:has )?changed)\b/i.test(clause) && /\b(before|earlier|previous|after)\b/i.test(clause)))))
    answers.push("Earlier-revision fit was not evaluated. Comparing fit requires the named pair's operating measurements in both revisions.");
  if (acoustic) answers.push("Acoustic performance is unverified. The floor plan records room positions. To assess sound transfer, obtain wall and door assembly ratings or an on-site sound measurement.");
  if (supplier || (plan.some(asksFurnitureFit) && /\b(guarantee|guaranteed|certify|promise|certain|prove)\b/i.test(question))) answers.push("Supplier availability is unknown for this revision. Confirm the item, finish, stock and delivery date with the supplier.");
  return answers.filter(Boolean).join(" ");
}

function explainPlan(home, question, manifest, previous) {
  const bedroom = home.rooms.find(p => p.design.room.id === "bedroom");
  const {room, furniture} = bedroom?.design ?? {room: null, furniture: []};
  const get = id => furniture.find(f => f.id === id);
  const desk = get("belaya"), bed = get("queen-bed");
  const q = question.toLowerCase();
  const normalized = words(q);
  if (/\bchair\b/.test(q) && proposedPosition(q) && /\b(position|displacement)\b/.test(q))
    return "Which proposed chair position should I check? Name its room, direction and distance, then preview the move. A position in a saved revision cannot establish the result of a proposed edit.";
  if (/\bchair\b/.test(q) && /\b(position|displacement)\b/.test(q) && ambiguousConditional(q))
    return "Do you mean the two saved chair positions, or a proposed move? To compare history, ask how the bedroom chair position changed between revisions.";
  if (isBedroomChairComparison(q)) return chairChange(home, manifest, previous);
  if (asksZoningTradeoff(q)) return zoningComparison(home, manifest, previous);
  const comparison = home.evidence?.comparison;
  const mentionedRooms = q.match(/\b(bedroom|study|living|salon|kitchen|bathroom)\b/g) ?? [];
  const requestedRooms = mentionedRooms.length
    ? home.rooms.filter(({design}) =>
        mentionedRooms.includes(design.room.id === "kitchen-dining" ? "kitchen" : design.room.id))
    : home.rooms;
  if (/\b(wardrobes?|closets?|storage)\b/.test(q)) {
    const excludesDedicated = /\b(?:besides|apart from|other than|except(?: for)?|excluding)\s+(?:(?:a|the|any)\s+)?(?:wardrobes?|closets?)\b/.test(q);
    const dedicated = /\b(wardrobes?|closets?)\b/.test(q);
    const isDedicated = item => item.category === "wardrobe" || /\b(wardrobes?|closets?)\b/i.test(item.name);
    const storage = requestedRooms.flatMap(({design}) =>
      design.furniture.filter(item => excludesDedicated
        ? item.category === "storage" && !isDedicated(item)
        : dedicated ? isDedicated(item)
        : ["storage", "wardrobe"].includes(item.category)).map(item =>
        `${design.room.id} ${item.id}, ${item.width_m.toFixed(2)} × ${item.depth_m.toFixed(2)} m in plan`
      )
    );
    return storage.length
      ? "Saved storage reservations: " + storage.join("; ") + ". Interior capacity and door operation need separate measurements."
      : `The requested area has no recorded ${excludesDedicated ? "other storage reservation" : dedicated ? "wardrobe or closet" : "storage reservation"} in this design.`;
  }
  const namedTables = (q.replaceAll("-", " ").match(/\b(breakfast suite|salon dining)\b/g) ?? [])
    .map(name => name.replaceAll(" ", "-"));
  const taskLighting = /\b(task[- ]light(?:ing)?|reading light|desk lamp)\b/.test(q) &&
    !/\b(bedside|nightstand)\b/.test(q);
  const diningEvidence = (parts, tableIds = []) => parts.flatMap(({design}) => {
    const roomId = design.room.id;
    const count = comparison?.dining_places?.[roomId] ??
      (roomId === "salon" ? home.evidence?.salon?.dining_places : undefined);
    const table = design.furniture.find(item => ["salon-dining", "breakfast-suite"].includes(item.id) &&
      (!tableIds.length || tableIds.includes(item.id)));
    return table && Number.isInteger(count) && count > 0
      ? [`${roomId} ${table.id}: ${count} modeled places at one table`]
      : [];
  });
  if ((namedTables.length || /\b(dining|dine|dinner guests)\b/.test(q)) &&
      /\b(seats?|seating|capacity|dine|guests|how many|dining places?|places at)\b/.test(q)) {
    const groups = diningEvidence(namedTables.length ? home.rooms : requestedRooms, namedTables);
    return groups.length
      ? groups.join("; ") + ". Each count applies to its own table."
      : "This design has no recorded seating capacity tied to a dining table.";
  }
  if (!taskLighting && comparison && /\b(why|explain|layout|route|seating)\b/.test(q) &&
      !/\b(desk|window|rug|chair|lamp|oak|daylight|glare|bedside|nightstand)\b/.test(q)) {
    const routes = comparison.routes.map(r => `${r.room} to ${r.target} via hall ${r.distance_m.toFixed(2)} m`);
    const seats = diningEvidence(home.rooms);
    const zoning = zoningEvidence(home);
    return [zoning || (routes.length ? "Measured routes between room entrances · " + routes.join(", ") + "." : ""),
      seats.length ? "Modeled dining · " + seats.join(", ") + "." : "",
      `The layout passed the ${comparison.passage_m.toFixed(2)} m modeled passage check. These measurements describe the plan. Acoustic privacy, glare and clear opening hardware need separate evidence.`].filter(Boolean).join(" ");
  }
  if (/\boak\b/.test(q)) {
    if (!manifest || manifest.home_id !== home.id)
      return "The verified bedroom manifest is unavailable for this design.";
    const matches = [];
    for (const item of manifest.furniture) {
      const source = item.source;
      const record = source?.kind === "catalog" && PRODUCT_ASSETS[source.id];
      if (record && record.sha256 === source.sha256 && record.variant_label?.toLowerCase() === "oak")
        matches.push(item.name + " (" + item.id + "), catalog " + source.id + ", variant_label = Oak");
    }
    const palette = home.palette === "oak" ? " The home also uses an authored oak palette." : "";
    return (matches.length ? "Selected bedroom pieces with catalog oak evidence: " + matches.join("; ") + "." :
      "No selected bedroom piece has a verified oak catalog variant.") + palette +
      " A variant label does not establish solid-oak construction.";
  }
  const study = home.rooms.find(p => p.design.room.id === "study");
  const studyDesks = study?.design.furniture.filter(f => f.category === "desk") ?? [];
  const namedDesks = furnitureRooms(q, "desk", home);
  const namedStudyDesk = (!namedDesks.length || namedDesks.includes("study")) && studyDesks.find(f =>
    [f.name, f.id].some(label => label && normalized.includes(words(label)))
  );
  if (taskLighting) {
    const surfaces = home.rooms.flatMap(({design}) => design.furniture
      .filter(item => namedTables.includes(item.id))
      .map(item => `${design.room.id} ${item.id}`));
    const lightingRooms = namedDesks.length
      ? home.rooms.filter(part => namedDesks.includes(part.design.room.id.split("-")[0]))
      : namedStudyDesk
      ? requestedRooms.filter(part => part === study)
      : /\bbelaya\b/.test(q)
        ? requestedRooms.filter(part => part === bedroom)
        : requestedRooms;
    const workspaces = lightingRooms.flatMap(({design}) => design.furniture
      .filter(item => item.category === "desk" &&
        (!namedStudyDesk || item === namedStudyDesk) &&
        (!/\bbelaya\b/.test(q) || item.id === "belaya"))
      .map(item => `${design.room.id} workspace: ${item.id}`));
    if (!namedTables.length && workspaces.length > 1) return "Which workspace do you mean? " + workspaces.join("; ") + ".";
    const reading = mentionedRooms.includes("living") && lightingRooms.some(({design}) =>
      design.room.id === "living" && design.furniture.some(item => item.id === "reading-suite"));
    return (reading ? "The living reading-suite includes a modeled reading lamp. " : "") +
      (namedTables.length ? (surfaces.length ? `Saved dining surface: ${surfaces.join(", ")}. ` : "") :
        workspaces.length ? `Saved ${workspaces[0]}. ` : "") +
      "To assess task lighting, provide the fixture or a work-surface light measurement. A daylight view alone cannot establish task illuminance or glare.";
  }
  const namedChairs = furnitureRooms(q, "chair", home);
  const fit = asksFurnitureFit(q, home) &&
    (!/\bwindow\b/.test(q) || furnitureNoun("chair").test(q) || namedChairs.length);
  if (!fit && furnitureRooms(q.split(/\bwhen\b/, 1)[0], "chair", home).length > 1)
    return "Which chair and desk should I check? Name both pieces and their rooms.";
  if (fit && unresolvedFurnitureRoom(q, home))
    return "Which chair and desk should I check? Please name the room for each piece.";
  if (fit && (namedChairs.length > 1 || namedDesks.length > 1))
    return "Which chair and desk pair should I compare first? Named rooms: " + [...new Set([...namedChairs, ...namedDesks])].join(", ") + ".";
  if (fit) {
    const subject = namedChairs[0] ?? namedDesks[0] ?? "bedroom";
    const evidence = fitEvidence(home, q, manifest, subject, namedDesks[0] ?? subject);
    if (evidence) return evidence;
  }
  const chairRoom = namedChairs[0];
  const chairRooms = namedChairs.length ? namedChairs : mentionedRooms;
  if (/\bchairs?\b/.test(q) && chairRooms.some(id => id !== "study" && id !== "bedroom")) {
    const areas = [...new Set(chairRooms)];
    if (areas.length > 1) return "Which room contains the chair and desk you want to check? Named rooms: " + areas.join(", ") + ".";
    const part = requestedRooms.find(p => p.design.room.id === (areas[0] === "kitchen" ? "kitchen-dining" : areas[0]));
    const items = part?.design.furniture.filter(f => ["chair", "desk"].includes(f.category)) ?? [];
    return "For the " + areas[0] + ", the saved design " + (items.length ? "lists " + items.map(f => f.id).join(", ") : "has no individually identified chair or desk") +
      ". To verify fit, identify both pieces and measure the chair, clear width between supports and floor-to-underside height.";
  }
  if ((/\bstudy\b/.test(q) || namedStudyDesk) && chairRoom !== "bedroom") {
    if (!study) return "This revision has no recorded study.";
    if (chairRoom === "study" && /\b(?:moved?|shifted?|changed?|displacement)\b/.test(q) && !asksFurnitureFit(q))
      return "Revision comparisons track the bedroom desk-chair. A study chair move requires saved positions for that study item in both revisions.";
    if (/chair|knee|slide under/.test(q))
      return "Study chair fit requires a measured chair width and height, the desk's clear width between supports and its floor-to-underside height. These clearances are unavailable for this study.";
    if (/desk|window|daylight|glare/.test(q) || namedStudyDesk) {
      if (!namedStudyDesk && studyDesks.length > 1)
        return "Which study desk? Recorded options: " + studyDesks.map(f => f.id).join(", ") + ".";
      const selected = namedStudyDesk ?? studyDesks[0];
      const usesSuite = selected?.id === "writing-suite" && home.rooms.some(p => p.design.room.id === "salon");
      const tabletop = usesSuite && studioFurniture(selected, study.suite_yaw_deg).find(part => part.name === "Tabletop");
      return deskWindow(study.design.room, selected, tabletop);
    }
    return "Study evidence covers its recorded desk and windows.";
  }
  if (!namedDesks.length && /\bdesk\b/.test(q) && !/bedroom|belaya|chair/.test(q)) {
    const rooms = home.rooms.filter(p => p.design.furniture.some(f => f.category === "desk"));
    if (rooms.length > 1) return "Which desk do you mean? Recorded desks occur in " + rooms.map(p => p.design.room.id).join(" and ") + ".";
  }
  if (namedDesks.length && /window|daylight|glare/.test(q)) {
    if (namedDesks.length !== 1) return "Which desk and window do you mean? Name their room.";
    const part = home.rooms.find(item => item.design.room.id.split("-")[0] === namedDesks[0]);
    if (!part) return "The requested room is unavailable in this revision.";
    const desks = furnitureCandidates(home, q, "desk", namedDesks[0]);
    if (desks.length !== 1) return desks.length ? "Which desk do you mean? " + desks.map(item => item.id).join(", ") + "."
      : "No desk is recorded for a window measurement in the " + part.design.room.id + ".";
    return deskWindow(part.design.room, desks[0]);
  }
  if (/rug/.test(q) && bed) {
    const rug = bedroom.style?.dressing?.find(item => item.kind === "rug");
    if (home.presentation_detail && rug) {
      return `The saved bedroom rug measures ${rug.width_m.toFixed(2)} × ${rug.depth_m.toFixed(2)} m. Its position was checked against the doorway zone. Use those dimensions to shortlist stock sizes and verify rug thickness and door operation on site.`;
    }
    const width = Math.min(room.width_m - .06, bed.x_m + bed.width_m + .58) - Math.max(.06, bed.x_m - .58);
    return "The rug spans " + width.toFixed(2) + " m across the bed. Its nominal side extension is 0.58 m, clipped to leave 0.06 m at the walls.";
  }
  if (/chair/.test(q)) {
    return fitEvidence(home, q, manifest, "bedroom", "bedroom") ??
      "This revision has no recorded desk-and-chair pair.";
  }
  if (/lamp|nightstand|bedside/.test(q)) {
    const table = get("bedside-lamp");
    if (!table || !bed) return "This revision has no recorded bed-and-nightstand pair.";
    return "The lamp shares the nightstand’s " + table.width_m.toFixed(2) + " × " + table.depth_m.toFixed(2) + " m footprint. Its nearest edge is " + gap(bed,table).toFixed(2) + " m from the bed.";
  }
  if (/desk|glare|daylight|window/.test(q)) return deskWindow(room, desk);
  return "Ask about the writing desk, window, chair, bedside lamp or rug in this revision.";
}
