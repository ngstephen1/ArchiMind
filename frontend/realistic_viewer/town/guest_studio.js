import { studioCat } from "./guest_cat.js";
import { drawSheet, modelViewer } from "./guest_viewer.js";

const $ = (id) => document.getElementById(id);
const all = (selector) => Array.from(document.querySelectorAll(selector));
const examples = {
  "glass-hall": {
    title: "Glass Hall House",
    prompt:
      "Design a multi-floor home with a broad brick street front, a full-height glazed stair hall, tall screened bays on the left and narrow windows on the right. Place a reading landing behind the glass.",
  },
  "split-level": {
    title: "Split-Level Screen House",
    prompt:
      "Design a narrow home with a street entry between levels. Stack recessed landings behind a tall privacy screen, group the windows in the brick wing, and connect the entry to the lower and upper floors. Show the street and floor levels on the elevation.",
  },
};
const suggestions = [
  "Design a 6 × 5 metre Japandi dining room with deep blue walls, oak floors and one round table for four.",
  "Design a 5 × 4 metre walnut study. Leave a 90 cm passage on the hall side.",
  "Design a 15 × 12 metre two-bedroom apartment. Put a table for six in the kitchen-dining room, a study on the garden side and a living room at the front.",
  examples["glass-hall"].prompt,
  examples["split-level"].prompt,
];
function revisionSuggestions(design) {
  const program = design?.spec;
  if (!program?.rooms?.length)
    return ["Change the material palette to walnut."];
  const options = [];
  const study = program.rooms.find((r) =>
    ["study", "library", "studio"].includes(r.kind),
  );
  if (study) {
    const cm = study.clear_passage_m === 0.9 ? 100 : 90;
    options.push(
      `Keep a ${cm} cm clear passage on the hall side of the ${study.label}.`,
    );
  }
  const dining = program.rooms.find((r) =>
    ["dining", "kitchen-dining"].includes(r.kind),
  );
  if (dining) {
    const seats = dining.seats === 6 ? 4 : 6;
    options.push(
      `Set one table for ${seats} in the ${dining.label}. Keep the other rooms as they are.`,
    );
  }
  if (design.levels.length > 1 && design.archetype === "glass-hall") {
    options.push(
      "Add privacy screening to the upper landing and keep the ground-floor hall glazed.",
    );
  }
  const room = study || dining || program.rooms[0];
  const existing = room.finish === "inherit" ? program.palette : room.finish;
  options.push(
    `Use a ${existing === "walnut" ? "sage" : "walnut"} palette in the ${room.label} and keep its dimensions.`,
  );
  return options;
}
const stages = [
  "Elevation drawing",
  "Floor plates and walls",
  "Openings and frames",
  "Rooms and furniture",
  "Materials and screens",
  "Finished render",
];
const hints = {
  render: "Finished image from the saved design.",
  plan: "Measured floor plan · select a floor to inspect its layout.",
  elevation: "Street elevation · floor heights in metres.",
  cutaway: "Drag to orbit. Pinch or scroll to zoom.",
  walk: "Drag to look. Use the arrows or WASD to walk.",
};
const busyStates = ["queued", "interpreting", "planning", "rendering"];
const storeKey = "archimind-studio-guest-v1";
const secret = new URLSearchParams(location.hash.slice(1));
const shared = secret.has("view");
let session = null,
  snapshot = null,
  home = null,
  revision = 0,
  floorId = null,
  engine = null,
  profile = "glass-hall";
let display = "example",
  mode = "render",
  displayedDrawing = "elevation",
  selectedExample = null,
  requestBusy = false,
  timer = null,
  playing = null;
let viewEpoch = 0,
  promptIndex = 0,
  renderUrls = new Map(),
  renderLoads = new Map(),
  lastStatus = "",
  lastRevision = -1;
let replayIndex = 0,
  viewFingerprint = "",
  intervalMs = 1600,
  requestedBody = null;
const manifestCache = new Map();
let config;
function notify(text) {
  $("status").textContent = text || "";
}
function privatePath(suffix = "") {
  return "/guest/" + encodeURIComponent(session.session) + suffix;
}
function apiBase() {
  if (!config?.api)
    throw Error(
      "Live design is currently unavailable. You can still explore both recorded examples.",
    );
  return config.api.replace(/\/$/, "");
}
async function api(path, { body, asset = false, auth = true } = {}) {
  const headers = {};
  if (auth && session)
    headers.Authorization =
      "Bearer " + (shared ? session.view_token : session.owner_token);
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(apiBase() + path, {
    method: body === undefined ? "GET" : "POST",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
    referrerPolicy: "no-referrer",
  });
  if (!res.ok) {
    let detail;
    try {
      const j = await res.json();
      detail = j.error || j.detail;
    } catch {}
    const e = Error(
      typeof detail === "string"
        ? detail
        : "The design service could not complete this request.",
    );
    e.status = res.status;
    throw e;
  }
  return asset ? res.blob() : res.json();
}
function safe(fn) {
  return async (event) => {
    try {
      await fn(event);
    } catch (e) {
      notify(e.message);
    }
  };
}
function stopPlayback() {
  clearInterval(playing);
  playing = null;
  $("play-pause").textContent = "Play";
}
function hidePlayback() {
  stopPlayback();
  $("replay").hidden = true;
}
const show = (id, visible) => {
  $(id).hidden = !visible;
};
function selectFloor(id) {
  floorId = id;
  $("floor").value = id;
}
function establishHome(next, keepFloor = false) {
  home = next;
  const prev = floorId;
  $("floor").replaceChildren(
    ...(home?.levels || []).map(
      (level) => new Option(level.label || level.id, level.id),
    ),
  );
  floorId = home?.entry?.level_id || home?.levels?.[0]?.id || null;
  if (keepFloor && home?.levels.some((l) => l.id === prev)) floorId = prev;
  if (floorId) $("floor").value = floorId;
}
function focusStage() {
  $("viewer").scrollIntoView({
    behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
      ? "instant"
      : "smooth",
    block: "start",
  });
}
function formState() {
  const edit = Boolean(snapshot?.revision),
    hasSession = Boolean(session);
  const ongoing = ["queued", "interpreting", "planning"].includes(
    snapshot?.status,
  );
  const canSubmit =
    !shared &&
    !requestBusy &&
    !ongoing &&
    (!hasSession || snapshot?.can_edit !== false);
  $("design-form").hidden =
    shared;
  $("generate").disabled = !canSubmit;
  $("suggest").disabled = !canSubmit;
  $("brief").readOnly = !canSubmit;
  $("generate").firstChild.textContent = edit
    ? "Generate revision "
    : "Generate design ";
  $("brief-label").textContent = edit
    ? `Your next edit to revision ${snapshot.revision}`
    : "Your design brief";
  $("allowance").textContent = edit
    ? "Each saved revision updates the walkthrough, render and book."
    : "Submit a brief, then keep refining it by chat.";
  $("headline").textContent = shared
    ? "Shared design."
    : edit
      ? "Your design."
      : "Design your space.";
  $("intro").textContent = shared
    ? "Explore this design and download its finished outputs."
    : edit
      ? "Walk through your design, inspect its plans and take the finished client book with you."
      : "Describe a room, apartment or multi-floor home. Walk through the design and take the finished render and client book with you.";
  show("session-actions", !shared && hasSession);
  show(
    "resume",
    !shared &&
      hasSession &&
      (display === "example" ||
        (!timer && busyStates.includes(snapshot?.status))),
  );
  show(
    "share",
    !shared && Boolean(session?.view_token) && Boolean(snapshot?.revision),
  );
  if (shared) {
    $("examples").hidden = true;
    document.querySelector('.mast nav a[href="#examples"]').hidden = true;
  }
}
function setSceneHeader() {
  $("view-kind").textContent =
    display === "example"
      ? $("replay").hidden
        ? "Architectural example"
        : "Recorded build"
      : shared
        ? "Shared design"
        : "Guest design";
  $("scene-title").textContent =
    home?.title ||
    (display === "example" ? examples[profile].title : "Your live design");
  const compare = $("revision-choice");
  compare.hidden = display === "example" || !(snapshot?.revision >= 2);
  const latest = snapshot?.revision || 0;
  if (compare.dataset.latest !== String(latest)) {
    compare.dataset.latest = String(latest);
    compare.replaceChildren(...Array.from({length: latest}, (_, i) =>
      new Option("Revision " + (i + 1) + (i + 1 === latest ? " · Latest" : ""), String(i + 1))));
  }
  compare.value = String(revision);
  show(
    "revision",
    display === "session" && Boolean(revision) && compare.hidden,
  );
  $("revision").textContent = "Revision " + revision;
}
function renderSrc() {
  if (display === "example") return "./examples/" + profile + ".png";
  return renderUrls.get(revision);
}
function getAsset(n, file) {
  return api(privatePath("/revisions/" + n + "/" + file), { asset: true });
}
async function loadLiveRender(n) {
  if (renderUrls.has(n)) return renderUrls.get(n);
  if (!renderLoads.has(n))
    renderLoads.set(
      n,
      getAsset(n, "render.png")
        .then((blob) => {
          const u = URL.createObjectURL(blob);
          renderUrls.set(n, u);
          return u;
        })
        .finally(() => renderLoads.delete(n)),
    );
  return renderLoads.get(n);
}
function outputAvailable(n, kind) {
  if (display === "example") return true;
  const status = snapshot?.exports?.[n]?.status;
  if (status) return status === "ready";
  return n === snapshot?.revision
    ? Boolean(snapshot.outputs[kind])
    : Boolean(n && n < snapshot?.revision);
}
function outputButtons() {
  const render = outputAvailable(revision, "render");
  const book = outputAvailable(revision, "book");
  const retry =
    display === "session" &&
    !shared &&
    snapshot?.can_edit &&
    snapshot?.exports?.[revision]?.can_retry;
  show("output-links", render || book || retry);
  show("save-render", render);
  show("save-book", book);
  show("retry-exports", retry);
}
function showDrawing(drawing) {
  displayedDrawing = drawing;
  drawSheet($("drawing"), home, displayedDrawing, floorId);
}
function drawView() {
  const replay = !$("replay").hidden;
  const actual = replay
    ? replayIndex === 0
      ? "elevation"
      : replayIndex === 5
        ? "render"
        : "assembly"
    : mode;
  const has = Boolean(home);
  $("stage").dataset.build = replay && replayIndex === 0 ? "drawing" : "";
  const is3d = has && ["cutaway", "walk", "assembly"].includes(actual);
  show("hero", actual === "render" && Boolean(renderSrc()));
  if (!$("hero").hidden) {
    $("hero").classList.toggle(
      "framed-example",
      display === "example" && !replay,
    );
    $("hero").src = renderSrc();
    $("hero").alt =
      "Finished render of " + (home?.title || examples[profile].title);
  }
  show("model", is3d);
  show("drawing", has && ["plan", "elevation"].includes(actual));
  const empty = $("hero").hidden && $("drawing").hidden && !is3d;
  show("stage-empty", empty);
  $("stage-empty").textContent =
    snapshot?.exports?.[revision]?.status === "failed" && display === "session"
      ? "The render could not be finished for this revision. The saved walkthrough is available."
      : has
        ? "The finished render is being prepared. Explore the walkthrough or floor plan."
        : "The model will appear when its geometry is ready.";
  show("walk-pad", actual === "walk" && has);
  show(
    "floor",
    has &&
      home.levels.length > 1 &&
      ["plan", "walk", "cutaway"].includes(actual),
  );
  all("[data-mode]").forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.dataset.mode === actual));
    btn.disabled = !has && btn.dataset.mode !== "render";
  });
  if (!$("drawing").hidden) showDrawing(actual);
  if (is3d) {
    try {
      engine ??= modelViewer($("model"), selectFloor);
      engine.setView(home, actual, floorId, replay ? replayIndex - 1 : 3);
    } catch (e) {
      console.warn("Model view unavailable", e);
      show("model", false);
      show("walk-pad", false);
      show("drawing", true);
      showDrawing("plan");
      $("view-hint").textContent =
        "3D is unavailable on this device. Showing the floor plan.";
      outputButtons();
      return;
    }
  }
  $("view-hint").textContent = replay
    ? (display === "example"
        ? "Recorded model assembly · "
        : "Your model assembly · ") + stages[replayIndex]
    : hints[actual] || "";
  setSceneHeader();
  outputButtons();
}
async function exampleManifest(id) {
  if (!manifestCache.has(id)) {
    const response = await fetch("./examples/" + id + ".json");
    if (!response.ok) throw Error("The example model could not be loaded.");
    manifestCache.set(id, await response.json());
  }
  return manifestCache.get(id);
}
function stageAt(i) {
  replayIndex = i;
  $("timeline").value = i;
  $("stage-label").value = stages[i];
  if (i >= Number($("timeline").max)) stopPlayback();
  drawView();
}
function play() {
  stopPlayback();
  if (replayIndex >= Number($("timeline").max)) replayIndex = 0;
  stageAt(replayIndex);
  playing = setInterval(
    () => stageAt(Math.min(Number($("timeline").max), replayIndex + 1)),
    1900,
  );
  $("play-pause").textContent = "Pause";
}
async function openExample(id, replay = false, scroll = true) {
  const epoch = ++viewEpoch;
  hidePlayback();
  const result = await exampleManifest(id);
  if (epoch !== viewEpoch) return;
  display = "example";
  updateCat();
  profile = id;
  revision = 0;
  mode = "render";
  establishHome(result);
  if (replay) {
    show("replay", true);
    $("timeline").max = 5;
    replayIndex = 0;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) stageAt(0);
    else play();
  } else drawView();
  formState();
  if (scroll) focusStage();
}
const workflowSteps = {
  sending: [0, "Sending your brief"],
  queued: [1, "Waiting for the design worker"],
  interpreting: [1, "Reading your brief"],
  planning: [2, "Laying out your space"],
  rendering: [3, "Preparing the render and book"],
  ready: [4, "Your design is ready"],
};
let drawCat;
function updateCat(status, samples) {
  const step = workflowSteps[status];
  show("cat-progress", Boolean(step));
  if (!step) { drawCat?.(false); return; }
  const [count, title] = step;
  $("cat-label").textContent = title;
  const hasSamples = status === "rendering" && Number.isFinite(samples);
  const percent = hasSamples ? 75 + Math.floor(Math.min(100, Math.max(0, samples)) * 0.24) : count * 25;
  $("cat-percent").textContent = percent + "%";
  $("cat-meter").value = percent;
  $("cat-caption").textContent = hasSamples ? "Cycles samples complete · " + Math.round(samples) + "%" : count + " of 4 workflow steps complete";
  if (drawCat === undefined) {
    try { drawCat = studioCat($("studio-cat")); }
    catch { drawCat = null; show("studio-cat", false); show("cat-fallback", true); }
  }
  drawCat?.(count < 4 && !matchMedia("(prefers-reduced-motion: reduce)").matches);
}
function updateEvents(state) {
  const events = state.events || [];
  $("events").replaceChildren(
    ...events.slice(-9).map((e) => {
      const li = document.createElement("li");
      li.textContent = e.message;
      return li;
    }),
  );
  show("events", events.length > 0);
}
async function showSnapshot(state, { force = false } = {}) {
  snapshot = state;
  const live = display === "session";
  if (live) {
    const justBuilt = state.home && state.revision !== lastRevision && !force;
    if (force || justBuilt) {
      revision = state.revision;
      lastRevision = state.revision;
      establishHome(state.home, true);
      mode = state.home ? "cutaway" : "render";
      viewFingerprint = "";
    }
    if (justBuilt && state.status === "rendering") {
      show("replay", true);
      $("timeline").max = 4;
      replayIndex = 0;
      if (matchMedia("(prefers-reduced-motion: reduce)").matches) stageAt(0);
      else play();
    }
    updateEvents(state);
    updateCat(state.exports?.[revision]?.status === "rendering" && !busyStates.includes(state.status) ? "rendering" : state.status, state.render_progress);
    if (
      revision > 0 &&
      outputAvailable(revision, "render") &&
      !renderUrls.has(revision)
    ) {
      const epoch = viewEpoch;
      await loadLiveRender(revision);
      if (epoch !== viewEpoch || display !== "session") return;
      if (!$("replay").hidden && state.status === "ready") {
        $("timeline").max = 5;
        if (replayIndex === 4) stageAt(5);
      }
      if (!force && mode === "render") viewFingerprint = "";
    }
    const fingerprint = [
      revision,
      Boolean(home),
      mode,
      Boolean(renderUrls.has(revision)),
    ].join("|");
    if (force || fingerprint !== viewFingerprint) {
      drawView();
      viewFingerprint = fingerprint;
    } else {
      setSceneHeader();
      outputButtons();
    }
    $("stage").dataset.loading = String(busyStates.includes(state.status));
    if (state.error) {
      notify(state.error);
    } else if (force || state.status !== lastStatus) {
      const messages = {
        empty: "",
        queued: "Your request is queued.",
        interpreting: "Reading your brief…",
        planning: "Building the layout…",
        rendering:
          "Your layout is ready to explore. Preparing the finished render and book.",
        ready: "Your finished render and client book are ready.",
        failed: "The request could not be completed.",
      };
      notify(messages[state.status] || "");
    }
    lastStatus = state.status;
  }
  const brief = $("brief");
  const revisedBrief = state.revision > 0 && brief.dataset.base !== String(state.revision);
  if (revisedBrief) {
    if (!force || !brief.value.trim()) brief.value = "";
    $("brief").placeholder = revisionSuggestions(state.home)[0];
    promptIndex = 0;
    brief.dataset.base = String(state.revision);
    selectedExample = null;
  }
  if (
    force &&
    !shared &&
    state.status === "failed" &&
    state.last_request?.base === state.revision &&
    !brief.value.trim()
  ) {
    brief.value = state.last_request.prompt || "";
    selectedExample = state.last_request.example || null;
  }
  formState();
}
async function refresh(force = false) {
  clearTimeout(timer);
  timer = null;
  if (!session) return;
  try {
    const known = snapshot?.home ? snapshot : null;
    const query = known ? "?known_revision=" + known.revision : "";
    const state = await api(privatePath(query));
    if (state.home_unchanged && known && state.revision === known.revision) {
      state.home = known.home;
    }
    await showSnapshot(state, { force });
    intervalMs = 1600;
    if (
      busyStates.includes(state.status) ||
      Object.values(state.exports || {}).some(
        (entry) => entry.status === "rendering",
      )
    )
      timer = setTimeout(() => refresh(), intervalMs);
  } catch (e) {
    notify(e.message);
    if (e.status === 401 || e.status === 404) {
      if (!shared) {
        localStorage.removeItem(storeKey);
        session = null;
        snapshot = null;
        formState();
      }
    } else {
      intervalMs = Math.min(intervalMs * 2, 15000);
      timer = setTimeout(() => refresh(), intervalMs);
    }
  }
}
function liveScene() {
  ++viewEpoch;
  hidePlayback();
  display = "session";
  viewFingerprint = "";
  revision = snapshot?.revision || 0;
  establishHome(snapshot?.home || null);
  mode = home ? "cutaway" : "render";
  drawView();
  formState();
}
async function submit(event) {
  event.preventDefault();
  if (requestBusy || shared) return;
  const prompt = $("brief").value.trim();
  if (!prompt) {
    $("brief").focus();
    return;
  }
  const base = snapshot?.revision || 0;

  requestBusy = true;
  formState();
  notify("Sending your brief…");
  updateCat("sending");
  try {
    if (!session) {
      // Check local persistence before a paid request so the guest can return.
      localStorage.setItem("archimind-storage-test", "1");
      localStorage.removeItem("archimind-storage-test");
      session = await api("/guest/session", { body: {}, auth: false });
      localStorage.setItem(storeKey, JSON.stringify(session));
    }
    const input = { prompt, base, example: selectedExample };
    const signature = JSON.stringify(input);
    if (requestedBody?.signature !== signature)
      requestedBody = { signature, id: crypto.randomUUID() };
    const state = await api(privatePath(base ? "/edit" : "/design"), {
      body: { ...input, id: requestedBody.id },
    });
    requestedBody = null;
    liveScene();
    await showSnapshot(state, { force: true });
    focusStage();
    await refresh();
  } catch (error) {
    updateCat();
    throw error;
  } finally {
    requestBusy = false;
    formState();
  }
}
async function chooseRevision(n) {
  const epoch = ++viewEpoch;
  hidePlayback();
  const row = await api(privatePath("/revisions/" + n));
  if (epoch !== viewEpoch) return;
  const oldFloor = floorId;
  const pose = ["walk", "cutaway"].includes(mode)
    ? engine?.capturePose()
    : null;
  revision = n;
  establishHome(row.home, true);
  if (mode === "render" && outputAvailable(n, "render"))
    await loadLiveRender(n);
  if (epoch === viewEpoch) {
    drawView();
    if (pose && floorId === oldFloor) engine.restorePose(pose);
  }
}
async function download(file) {
  const example = display === "example";
  const name = file === "render.png" ? "png" : "pdf";
  const requestedRevision = revision;
  const blob = example ? null : await getAsset(requestedRevision, file);
  const a = document.createElement("a");
  a.href = example
    ? "./examples/" + profile + "." + name
    : URL.createObjectURL(blob);
  a.download = example
    ? profile + "." + name
    : "ArchiMind-r" + requestedRevision + "." + name;
  a.click();
  if (blob) setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
$("design-form").addEventListener("submit", safe(submit));
$("suggest").onclick = () => {
  const choices = snapshot?.revision
    ? revisionSuggestions(snapshot.home)
    : suggestions;
  $("brief").value = choices[promptIndex++ % choices.length];
  selectedExample = null;
  $("brief").focus();
};
$("brief").addEventListener("input", () => {
  requestedBody = null;
});
$("floor").onchange = () => {
  selectFloor($("floor").value);
  drawView();
};
$("timeline").oninput = () => {
  stopPlayback();
  stageAt(Number($("timeline").value));
};
$("play-pause").onclick = () => {
  if (playing) stopPlayback();
  else play();
};
$("resume").onclick = safe(async () => {
  liveScene();
  await refresh(true);
  focusStage();
});
$("revision-choice").onchange = safe(() =>
  chooseRevision(Number($("revision-choice").value)),
);
$("save-render").onclick = safe(() => download("render.png"));
$("save-book").onclick = safe(() => download("book.pdf"));
$("retry-exports").onclick = safe(async () => {
  const n = revision;
  if (shared || !snapshot?.can_edit || !snapshot.exports?.[n]?.can_retry)
    return;
  $("retry-exports").disabled = true;
  try {
    const updated = await api(
      privatePath("/revisions/" + n + "/retry-exports"),
      { body: {} },
    );
    await showSnapshot(updated);
    notify("Preparing the render and book for revision " + n + ".");
    await refresh();
  } finally {
    $("retry-exports").disabled = false;
  }
});
$("share").onclick = safe(async () => {
  const link = new URL("./studio.html", location.href);
  link.hash = new URLSearchParams({
    session: session.session,
    view: session.view_token,
  }).toString();
  try {
    await navigator.clipboard.writeText(link.href);
    notify("Viewing link copied. Anyone with the link can view and download.");
  } catch {
    $("share-url").hidden = false;
    $("share-url").value = link.href;
    $("share-url").select();
    notify("Copy this private viewing link.");
  }
});
all("[data-mode]").forEach(
  (btn) =>
    (btn.onclick = safe(async () => {
      hidePlayback();
      mode = btn.dataset.mode;
      if (
        mode === "render" &&
        display === "session" &&
        revision &&
        outputAvailable(revision, "render")
      )
        await loadLiveRender(revision);
      drawView();
    })),
);
all("[data-walk]").forEach((btn) => {
  let held;
  function up() {
    clearInterval(held);
  }
  btn.onpointerdown = (e) => {
    e.preventDefault();
    btn.setPointerCapture(e.pointerId);
    engine?.move(btn.dataset.walk);
    up();
    held = setInterval(() => engine?.move(btn.dataset.walk, 0.12), 42);
  };
  btn.onpointerup = btn.onpointercancel = btn.onlostpointercapture = up;
  btn.onclick = (e) => {
    if (e.detail === 0) engine?.move(btn.dataset.walk);
  };
});
all("[data-action]").forEach(
  (btn) =>
    (btn.onclick = safe(async () => {
      const id = btn.closest("[data-example]").dataset.example;
      if (btn.dataset.action === "watch") {
        await openExample(id, true);
        return;
      }
      if (["queued", "interpreting", "planning"].includes(snapshot?.status)) {
        notify(
          "Wait for the current layout before submitting another brief.",
        );
        return;
      }
      selectedExample = id;
      const ref = await exampleManifest(id);
      $("brief").value = ref.prompt || examples[id].prompt;
      $("brief").scrollIntoView({ block: "center" });
      $("brief").focus({ preventScroll: true });
    })),
);
new ResizeObserver(() => {
  if (!$("drawing").hidden && home) showDrawing(displayedDrawing);
}).observe($("stage"));
window.addEventListener("hashchange", (event) => {
  const isPrivate = (value) =>
    new URLSearchParams(new URL(value).hash.slice(1)).has("view");
  if (isPrivate(event.oldURL) || isPrivate(event.newURL)) location.reload();
});
window.addEventListener("pageshow", (e) => {
  if (e.persisted && session) refresh();
});
try {
  config = await fetch("./config.json", { cache: "no-store" }).then((r) =>
    r.json(),
  );
  if (shared) {
    session = {
      session: secret.get("session"),
      view_token: secret.get("view"),
    };
    if (!session.session || !session.view_token)
      throw Error("The private viewing link is incomplete.");
  } else {
    try {
      session = JSON.parse(localStorage.getItem(storeKey) || "null");
    } catch {
      session = null;
    }
  }
  if (session) {
    liveScene();
    await refresh(true);
  } else await openExample("glass-hall", false, false);
} catch (e) {
  notify(e.message);
}
formState();
