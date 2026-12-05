import { drawSheet, modelViewer } from "./guest_viewer.js";

const $ = (id) => document.getElementById(id);
const examples = {
  "glass-hall": "Glass Hall House",
  "split-level": "Split-Level Screen House",
};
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
  elevation: "Street elevation · floor heights in metres.",
  plan: "Measured floor plan · select a floor to inspect its layout.",
  cutaway: "Drag to orbit. Pinch or scroll to zoom.",
  walk: "Drag to look. Use WASD or the arrows to walk.",
};

const viewButtons = [...document.querySelectorAll("[data-mode]")];
const replay = $("replay");
const floor = $("floor");
const models = new Map();
let home;
let mode = "render";
let engine;
let timer;
let index = 0;
let selection = 0;

function showView() {
  let view = replay.hidden
    ? mode
    : index === 0
      ? "elevation"
      : index === 5
        ? "render"
        : "assembly";
  $("model").hidden = !["cutaway", "walk", "assembly"].includes(view);
  if (!$("model").hidden) {
    try {
      engine ??= modelViewer($("model"), (level) => {
        floor.value = level;
      });
      engine.setView(home, view, floor.value, replay.hidden ? 3 : index - 1);
    } catch {
      view = "plan";
      $("model").hidden = true;
    }
  }
  $("hero").hidden = view !== "render";
  $("drawing").hidden = !["plan", "elevation"].includes(view);
  $("walk-pad").hidden = view !== "walk";
  floor.hidden = !(
    home?.levels.length > 1 && ["plan", "walk", "cutaway"].includes(view)
  );
  viewButtons.forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.mode === view));
    button.disabled = !home && button.dataset.mode !== "render";
  });
  if (!$("drawing").hidden) drawSheet($("drawing"), home, view, floor.value);
  $("view-hint").textContent = replay.hidden
    ? hints[view]
    : "Recorded build · " + stages[index];
}

function stop() {
  clearInterval(timer);
  timer = null;
  $("play-pause").textContent = "Play";
}

function seek(step) {
  index = step;
  $("timeline").value = step;
  $("stage-label").value = stages[step];
  if (step === 5) stop();
  showView();
}

function play() {
  stop();
  seek(index === 5 ? 0 : index);
  timer = setInterval(() => seek(index + 1), 1800);
  $("play-pause").textContent = "Pause";
}

async function load(id, watch = false) {
  const requested = ++selection;
  $("error").textContent = "";
  try {
    if (!models.has(id)) {
      const response = await fetch("./examples/" + id + ".json");
      if (!response.ok) throw Error("The example model could not be loaded.");
      models.set(id, await response.json());
    }
  } catch (error) {
    if (requested === selection) $("error").textContent = error.message;
    return;
  }
  if (requested !== selection) return;
  stop();
  home = models.get(id);
  const title = examples[id];
  $("scene-title").textContent = title;
  $("hero").src = "./examples/" + id + ".png";
  $("hero").alt = "Finished render of " + title;
  $("save-render").href = "./examples/" + id + ".png";
  $("save-book").href = "./examples/" + id + ".pdf";
  floor.replaceChildren(
    ...home.levels.map(
      (level) => new Option(level.label || level.id, level.id),
    ),
  );
  floor.value = home.entry?.level_id || home.levels[0].id;
  mode = "render";
  replay.hidden = !watch;
  if (watch) {
    seek(0);
    const reducedMotion = matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    if (!reducedMotion) play();
    $("viewer").scrollIntoView({
      behavior: reducedMotion ? "instant" : "smooth",
    });
  } else showView();
}

for (const button of viewButtons) {
  button.addEventListener("click", () => {
    mode = button.dataset.mode;
    stop();
    replay.hidden = true;
    showView();
  });
}
for (const button of document.querySelectorAll("[data-example]")) {
  button.addEventListener("click", () => load(button.dataset.example, true));
}
for (const button of document.querySelectorAll("[data-walk]")) {
  button.addEventListener("click", () => engine?.move(button.dataset.walk));
}
floor.addEventListener("change", showView);
$("timeline").addEventListener("input", () => {
  stop();
  seek(Number($("timeline").value));
});
$("play-pause").addEventListener("click", () => (timer ? stop() : play()));
new ResizeObserver(() => {
  if (!$("drawing").hidden) showView();
}).observe($("stage"));

const url = new URL(location.href);
$("archive-notice").hidden = !(
  url.searchParams.has("project") ||
  new URLSearchParams(url.hash.slice(1)).has("view")
);
load("glass-hall");
