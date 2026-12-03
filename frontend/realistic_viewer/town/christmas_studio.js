import * as THREE from "three";
import { PDFDocument, StandardFonts, rgb } from "pdf-lib";
import { rooms, ornaments, applyEdit, asset } from "./christmas_edits.js";

const $ = (selector) => document.querySelector(selector);
const key = "archimind-christmas-studio-v1";
const label = (value) => value[0].toUpperCase() + value.slice(1);
const initial = {
  state: { salon: false, study: false, kitchen: false },
  room: "salon",
  prompt: "",
};
let history = [initial];
try {
  const saved = JSON.parse(localStorage.getItem(key));
  if (
    Array.isArray(saved) &&
    saved.length &&
    saved.every(
      (r) =>
        rooms.includes(r?.room) &&
        typeof r.prompt === "string" &&
        Object.keys(ornaments).every((k) => typeof r.state?.[k] === "boolean"),
    )
  )
    history = saved;
} catch {
  /* A fresh tour can also run without local storage. */
}
const current = () => history.at(-1);
let room = current().room,
  mode = "walk",
  yaw = 0,
  pitch = 0,
  sequence = 0;
const canvas = $("canvas"),
  plate = $("#plate"),
  status = $("#status");
let renderer, material, scene, camera;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: false });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  scene = new THREE.Scene();
  camera = new THREE.Camera();
  material = new THREE.ShaderMaterial({
    uniforms: {
      panorama: { value: null },
      aspect: { value: 1 },
      yaw: { value: 0 },
      pitch: { value: 0 },
    },
    vertexShader:
      "varying vec2 point; void main(){point=position.xy;gl_Position=vec4(position.xy,0.,1.);}",
    fragmentShader: `varying vec2 point;uniform sampler2D panorama;uniform float aspect,yaw,pitch;
    void main(){
      vec3 a=normalize(vec3(point.x*aspect*.63,point.y*.63,1.));
      float y=a.y*cos(pitch)+a.z*sin(pitch), z=a.z*cos(pitch)-a.y*sin(pitch);
      vec2 uv=vec2(fract(.5+(atan(a.x,z)+yaw)/6.2831853),.5+asin(clamp(y,-1.,1.))/3.14159265);
      gl_FragColor=texture2D(panorama,uv);
    }`,
  });
  scene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material));
} catch {
  mode = "still";
  $("#walk").disabled = true;
  status.textContent =
    "This browser supports the camera render. Enable WebGL for the 360° tour.";
}
function draw() {
  if (!renderer || mode !== "walk" || !material.uniforms.panorama.value) return;
  const { width, height } = canvas.getBoundingClientRect();
  if (!height || !width) return;
  renderer.setSize(width, height, false);
  material.uniforms.aspect.value = width / height;
  material.uniforms.yaw.value = yaw;
  material.uniforms.pitch.value = pitch;
  renderer.render(scene, camera);
}
new ResizeObserver(draw).observe(canvas);
let last;
canvas.onpointerdown = (e) => {
  last = [e.clientX, e.clientY];
  canvas.setPointerCapture(e.pointerId);
};
canvas.onlostpointercapture = () => {
  last = null;
};
function turn(dx, dy) {
  yaw += dx;
  pitch = Math.max(-1.48, Math.min(1.48, pitch + dy));
  draw();
}
canvas.onpointermove = (e) => {
  if (!last) return;
  turn((last[0] - e.clientX) * 0.005, (e.clientY - last[1]) * 0.005);
  last = [e.clientX, e.clientY];
};
canvas.onkeydown = (e) => {
  const delta = {
    ArrowLeft: [-0.16, 0],
    ArrowRight: [0.16, 0],
    ArrowUp: [0, 0.12],
    ArrowDown: [0, -0.12],
  }[e.key];
  if (delta) {
    e.preventDefault();
    turn(...delta);
  }
};
async function show(nextRoom, nextMode = mode) {
  const seq = ++sequence;
  if (nextRoom !== room) {
    yaw = 0;
    pitch = 0;
  }
  room = nextRoom;
  mode = nextMode;
  const state = current().state,
    photo = asset(room, state, true);
  plate.src = photo;
  plate.alt = label(room) + " camera render, revision " + history.length;
  $("#download").href = photo;
  $("#download").download =
    "Studio-House-r" + history.length + "-" + room + ".jpg";
  $("#revision").textContent = "Revision " + history.length;
  $("#walk").setAttribute("aria-pressed", mode === "walk");
  $("#still").setAttribute("aria-pressed", mode === "still");
  for (const b of $("#rooms").children)
    b.setAttribute("aria-pressed", b.dataset.room === room);
  canvas.hidden = true;
  plate.hidden = false;
  $("#view-label").textContent =
    label(room) +
    " · " +
    (mode === "walk" ? "Loading panorama…" : "Blender camera");
  if (mode !== "walk") return;
  try {
    const texture = await new THREE.TextureLoader().loadAsync(
      asset(room, state),
    );
    if (sequence !== seq) {
      texture.dispose();
      return;
    }
    material.uniforms.panorama.value?.dispose();
    material.uniforms.panorama.value = texture;
    canvas.hidden = false;
    plate.hidden = true;
    draw();
    $("#view-label").textContent = label(room) + " · Drag to look around";
  } catch {
    if (seq === sequence) {
      status.textContent =
        "The panorama could not load. The room render is available.";
      show(room, "still");
    }
  }
}
for (const name of rooms) {
  const b = document.createElement("button");
  b.textContent = label(name);
  b.dataset.room = name;
  b.onclick = () => show(name);
  $("#rooms").append(b);
}
$("#walk").onclick = () => show(room, "walk");
$("#still").onclick = () => show(room, "still");
function conversation() {
  const box = $("#history");
  box.replaceChildren();
  history.slice(1).forEach((r, i) => {
    const row = document.createElement("p");
    row.textContent = "R" + (i + 2) + " · " + r.prompt;
    box.append(row);
  });
  box.scrollTop = box.scrollHeight;
}
for (const text of ["Add a tree", "Hang a wreath", "Decorate the table"]) {
  const b = document.createElement("button");
  b.textContent = text;
  b.onclick = () => {
    $("#message").value = text;
    $("#message").focus();
  };
  $("#suggestions").append(b);
}
$("form").onsubmit = (e) => {
  e.preventDefault();
  const prompt = $("#message").value.trim();
  try {
    const { state, room: changed } = applyEdit(current().state, prompt);
    if (Object.keys(ornaments).every((k) => state[k] === current().state[k])) {
      status.textContent = "The house already matches that request.";
      return;
    }
    history.push({ state, room: changed, prompt });
    let saved = true;
    try {
      localStorage.setItem(key, JSON.stringify(history));
    } catch {
      saved = false;
    }
    status.textContent =
      "Revision " +
      history.length +
      (saved ? " saved." : " is available in this tab only.");
    $("#message").value = "";
    conversation();
    show(changed);
  } catch (err) {
    status.textContent = err.message;
  }
};
async function bytes(url) {
  const res = await fetch(url);
  if (!res.ok) throw Error("Could not load " + url);
  return res.arrayBuffer();
}
$("#book").onclick = async () => {
  const state = { ...current().state },
    revision = history.length,
    button = $("#book");
  button.disabled = true;
  button.textContent = "Assembling book…";
  try {
    const pdf = await PDFDocument.create();
    const title = await pdf.embedFont(StandardFonts.TimesRoman);
    const sans = await pdf.embedFont(StandardFonts.Helvetica);
    const ink = rgb(0.1, 0.23, 0.18);
    pdf.setTitle("Christmas Studio House | Revision " + revision);
    for (const name of rooms) {
      const p = pdf.addPage([792, 540]);
      p.drawText("ARCHIMIND   /   CHRISTMAS STUDIO HOUSE", {
        x: 32,
        y: 507,
        font: sans,
        size: 10,
        color: ink,
      });
      p.drawText(label(name), {
        x: 32,
        y: 464,
        font: title,
        size: 36,
        color: ink,
      });
      p.drawText("DESIGN REVISION " + revision, {
        x: 625,
        y: 475,
        font: sans,
        size: 11,
        color: ink,
      });
      const img = await pdf.embedJpg(await bytes(asset(name, state, true)));
      p.drawImage(img, { x: 32, y: 42, width: 728, height: 409.5 });
      const caption = ornaments[name]
        ? label(ornaments[name]) +
          "   /   " +
          (state[name] ? "Installed" : "Removed")
        : "Furnished room";
      p.drawText(caption, { x: 32, y: 19, size: 12, font: sans, color: ink });
    }
    const original = await PDFDocument.load(
      await bytes("./christmas/handout.pdf"),
    );
    for (const page of await pdf.copyPages(original, original.getPageIndices()))
      pdf.addPage(page);
    const url = URL.createObjectURL(
      new Blob([await pdf.save()], { type: "application/pdf" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "Christmas-Studio-House-r" + revision + ".pdf";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    status.textContent =
      "Book ready for revision " +
      revision +
      ": six current room sheets and the original 16-page handout.";
  } catch (err) {
    status.textContent = "The book could not be assembled. Please try again.";
  } finally {
    button.disabled = false;
    button.textContent = "Download revision book ↓";
  }
};
conversation();
show(room);
