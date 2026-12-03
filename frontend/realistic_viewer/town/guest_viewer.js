import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const xyz = ([x, y, z]) => new THREE.Vector3(x, z, -y);
const clamp = THREE.MathUtils.clamp;
const phases = ["massing", "openings", "furniture", "finishes"];
const paper = "#f5f2e9";
const ink = "#344a40";

export function drawSheet(canvas, home, mode, floorId) {
  const level =
    home.levels.find((item) => item.id === floorId) || home.levels[0];
  const box = canvas.getBoundingClientRect();
  const dpr = Math.min(devicePixelRatio || 1, 2);
  canvas.width = Math.max(1, Math.round(box.width * dpr));
  canvas.height = Math.max(1, Math.round(box.height * dpr));
  const ctx = canvas.getContext("2d");
  const w = box.width,
    h = box.height;
  if (!w || !h) return;
  ctx.scale(dpr, dpr);
  ctx.fillStyle = paper;
  ctx.fillRect(0, 0, w, h);
  const firstZ = home.levels[0].z;
  const roof = Math.max(...home.levels.map((l) => l.z + l.height));
  const plan = mode === "plan";
  const metresHigh = plan ? home.depth : roof - firstZ;
  const pad = Math.min(55, w * 0.12, h * 0.13);
  const scale = Math.min(
    (w - 2 * pad) / home.width,
    (h - 2 * pad) / metresHigh,
  );
  const left = (w - home.width * scale) / 2,
    bottom = (h + metresHigh * scale) / 2;
  const X = (x) => left + x * scale,
    Y = (y) => bottom - (y - (plan ? 0 : firstZ)) * scale;
  function line(x1, y1, x2, y2, color, width = 1) {
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
  }
  ctx.font = "10px system-ui";
  ctx.fillStyle = ink;
  if (plan) {
    for (const room of level.rooms) {
      const floor = home.elements.find(e => e.kind === "floor" && e.room_id === room.id && e.level_id === level.id);
      ctx.fillStyle = home.materials[floor?.material]?.color || "#ebe5d9";
      ctx.fillRect(
        X(room.x),
        Y(room.y + room.depth),
        room.width * scale,
        room.depth * scale,
      );
    }
    for (const e of home.elements.filter(
      (e) =>
        e.level_id === level.id &&
        (e.kind !== "wall" ||
          (e.z <= level.z + 1.2 && e.z + e.height > level.z + 1.2)) &&
        ["wall", "furniture", "stair", "window", "door"].includes(e.kind),
    )) {
      const color = home.materials[e.material]?.color || "#b0a695";
      ctx.fillStyle = e.kind === "wall" ? ink : color;
      const width = Math.max(e.width * scale, 0.6);
      const depth = Math.max(e.depth * scale, 0.6);
      ctx.save();
      ctx.translate(X(e.x + e.width / 2), Y(e.y + e.depth / 2));
      ctx.rotate(-(e.yaw || 0) * Math.PI / 180);
      if (e.shape === "cylinder" || e.shape === "sphere") {
        ctx.beginPath();
        ctx.ellipse(0, 0, width / 2, depth / 2, 0, 0, Math.PI * 2);
        ctx.fill();
      } else {
        ctx.fillRect(-width / 2, -depth / 2, width, depth);
      }
      ctx.restore();
    }
    for (const room of level.rooms) {
      const text = room.label || room.kind,
        cx = X(room.x + room.width / 2),
        cy = Y(room.y + room.depth / 2);
      ctx.font = "600 11px system-ui";
      ctx.textAlign = "center";
      const tw = ctx.measureText(text).width;
      if (tw + 6 > room.width * scale) continue;
      ctx.fillStyle = "#fffdf4eb";
      ctx.fillRect(cx - tw / 2 - 3, cy - 9, tw + 6, 15);
      ctx.fillStyle = ink;
      ctx.fillText(text, cx, cy + 2);
    }
  } else {
    const panels = home.elements
      .filter((e) => e.exterior && e.kind !== "landscape")
      .sort((a, b) => b.y - a.y);
    for (const e of panels) {
      const width = e.width * scale,
        height = e.height * scale;
      const x = X(e.x),
        y = Y(e.z + e.height);
      const fills = {
        wall: "#ded9cb",
        window: "#acbab7",
        screen: "#8c8572",
        frame: "#6b7069",
        floor: "#bcbaaf",
        roof: "#817f75",
      };
      ctx.fillStyle = fills[e.kind] || "#d4cec1";
      ctx.strokeStyle = "#6b7069";
      ctx.lineWidth = 0.55;
      ctx.fillRect(x, y, Math.max(0.55, width), Math.max(0.55, height));
      if (width > 2 && height > 2) ctx.strokeRect(x, y, width, height);
    }
    ctx.textAlign = "left";
    for (const [name, z] of Object.entries(
      home.datums || Object.fromEntries(home.levels.map((l) => [l.label, l.z])),
    )) {
      const y = Y(z);
      ctx.setLineDash([4, 4]);
      line(7, y, w - 8, y, "#7f8b7b", 0.55);
      ctx.setLineDash([]);
      ctx.fillStyle = ink;
      ctx.font = "10px system-ui";
      ctx.fillText(name + "  " + z.toFixed(1) + " m", 8, y - 4);
    }
  }
  ctx.textAlign = "center";
  ctx.fillStyle = ink;
  ctx.font = "10px system-ui";
  line(left, bottom + 12, X(home.width), bottom + 12, ink, 0.6);
  for (const x of [left, X(home.width)])
    line(x, bottom + 9, x, bottom + 15, ink, 0.8);
  ctx.fillText(home.width.toFixed(1) + " m", w / 2, bottom + 24);
}

export function modelViewer(canvas, onLevel) {
  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: true,
    alpha: false,
  });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.6));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.12;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#ebe7de");
  const camera = new THREE.PerspectiveCamera(47, 1, 0.045, 500);
  const orbit = new OrbitControls(camera, canvas);
  orbit.enableDamping = false;
  orbit.minDistance = 1.3;
  orbit.maxDistance = 100;
  orbit.maxPolarAngle = Math.PI * 0.49;
  const sky = new THREE.HemisphereLight(0xfff5df, 0xb8b3a2, 2.2);
  const sun = new THREE.DirectionalLight(0xffebcb, 2.8);
  scene.add(sky, sun, sun.target);
  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(360, 360),
    new THREE.MeshStandardMaterial({ color: "#cdc8b9", roughness: 1 }),
  );
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  scene.add(ground);
  sun.castShadow = true;
  sun.shadow.mapSize.set(1024, 1024);
  sun.shadow.bias = -0.0005;
  sun.shadow.normalBias = 0.025;
  const primitives = {
    box: new THREE.BoxGeometry(),
    sphere: new THREE.SphereGeometry(0.5, 10, 8),
    cylinder: new THREE.CylinderGeometry(0.5, 0.5, 1, 14),
  };
  const group = new THREE.Group();
  let animationFrame = 0;
  scene.add(group);
  let home,
    levelId,
    mode = "cutaway",
    yaw = 0,
    pitch = 0,
    activeStair = null;
  let cursor = null,
    wallBoxes = [],
    phaseId = 3;
  const draw = () => {
    if (!canvas.hidden) renderer.render(scene, camera);
  };
  orbit.addEventListener("change", draw);
  function resize() {
    if (canvas.hidden) return;
    const { width, height } = canvas.getBoundingClientRect();
    if (!width || !height) return;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    draw();
  }
  new ResizeObserver(resize).observe(canvas);
  function prepare() {
    cancelAnimationFrame(animationFrame);
    for (const mesh of group.children) {
      mesh.material.dispose();
      mesh.dispose();
    }
    group.clear();
    const bins = new Map(),
      level = home.levels.find((l) => l.id === levelId) || home.levels[0];
    for (const e of home.elements) {
      if (phases.indexOf(e.stage) > phaseId) continue;
      if (
        (mode === "cutaway" || (mode === "assembly" && phaseId === 2)) &&
        (e.kind === "roof" ||
          (e.level_id && e.level_id !== level.id && e.kind !== "landscape") ||
          (e.exterior &&
            e.kind !== "floor" &&
            e.kind !== "landscape" &&
            (e.y + e.depth * 0.5 < 0.5 ||
              e.x + e.width * 0.5 > home.width - 0.35)))
      )
        continue;
      const shape = Object.hasOwn(primitives, e.shape) ? e.shape : "box";
      const entering =
        mode === "assembly" && phases.indexOf(e.stage) === phaseId;
      const key = [e.material, shape, entering].join("|");
      if (!bins.has(key))
        bins.set(key, { shape, material: e.material, parts: [], entering });
      bins.get(key).parts.push(e);
    }
    for (const { shape, material, parts, entering } of bins.values()) {
      const m = home.materials[material] || {};
      const opacity = m.opacity ?? 1;
      const mat = new THREE.MeshStandardMaterial({
        color: phaseId < 3 ? "#d9d2c4" : (m.color ?? "#c9beac"),
        roughness: m.roughness ?? 0.75,
        metalness: m.metalness ?? 0,
        opacity,
        transparent: opacity < 1,
        depthWrite: opacity >= 1,
      });
      const mesh = new THREE.InstancedMesh(
        primitives[shape],
        mat,
        parts.length,
      );
      mesh.castShadow = opacity > 0.7;
      mesh.receiveShadow = true;
      const transform = new THREE.Object3D();
      parts.forEach((e, i) => {
        transform.position.set(
          e.x + e.width / 2,
          e.z + e.height / 2,
          -e.y - e.depth / 2,
        );
        transform.scale.set(
          Math.max(0.005, e.width),
          Math.max(0.005, e.height),
          Math.max(0.005, e.depth),
        );
        transform.rotation.y = THREE.MathUtils.degToRad(e.yaw || 0);
        transform.updateMatrix();
        mesh.setMatrixAt(i, transform.matrix);
      });
      mesh.userData.entering = entering;
      group.add(mesh);
    }
    wallBoxes = home.elements.filter(
      (e) => e.kind === "wall" || e.kind === "window",
    );
  }
  function origin(l) {
    if (l.id === home.entry?.level_id) return [home.entry.x, home.entry.y];
    const room = l.rooms.find((r) => r.kind === "hall") || l.rooms[0];
    return room
      ? [room.x + room.width / 2, room.y + room.depth / 2]
      : [home.width / 2, home.depth / 2];
  }
  function aim() {
    camera.rotation.order = "YXZ";
    camera.rotation.y = yaw;
    camera.rotation.x = pitch;
    camera.rotation.z = 0;
    draw();
  }
  function setView(manifest, nextMode, floor, phase = 3, pose = null) {
    home = manifest;
    mode = nextMode;
    levelId = floor || home.levels[0].id;
    phaseId = phase;
    activeStair = null;
    prepare();
    resize();
    const l = home.levels.find((l) => l.id === levelId) || home.levels[0];
    const size = Math.max(
      home.width,
      home.depth,
      home.levels.at(-1).z + home.levels.at(-1).height,
      7,
    );
    const cx = home.width / 2,
      cy = home.depth / 2;
    ground.position.y = home.levels[0].z - 0.06;
    sun.position.set(cx + size * 0.9, size * 1.9, -cy + size);
    sun.target.position.set(cx, 0, -cy);
    Object.assign(sun.shadow.camera, {
      left: -size * 1.35,
      right: size * 1.35,
      top: size * 1.35,
      bottom: -size * 1.35,
      far: size * 6,
    });
    sun.shadow.camera.updateProjectionMatrix();
    orbit.enabled = mode !== "walk";
    if (mode === "walk") {
      const [x, y] = origin(l);
      camera.position.set(
        x,
        (l.id === home.entry?.level_id ? home.entry.z : l.z) + 1.57,
        -y,
      );
      camera.fov = 67;
      yaw = 0;
      pitch = 0;
      camera.updateProjectionMatrix();
      aim();
    } else if (mode === "assembly") {
      const p = pose || home.cameras?.exterior;
      if (phaseId === 2) {
        // Pull the visible floor out of the shell while its furniture is assembled.
        camera.position.set(cx + size * 0.84, l.z + size * 1.12, -cy + size);
        orbit.target.set(cx, l.z + 0.8, -cy);
        camera.fov = 43;
      } else {
        camera.position.copy(
          xyz(p?.eye || [cx + size, -size * 1.5, size * 0.7]),
        );
        orbit.target.copy(xyz(p?.target || [cx, cy, size * 0.32]));
        camera.fov = p?.fov || 45;
      }
      camera.updateProjectionMatrix();
      orbit.update();
      if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
        const entering = group.children.filter(
          (mesh) => mesh.userData.entering,
        );
        const start = performance.now();
        function settle(now) {
          const progress = clamp((now - start) / 680, 0, 1);
          for (const mesh of entering) {
            mesh.position.y =
              (1 - progress) ** 3 * (phaseId === 0 ? 0.85 : 0.38);
          }
          draw();
          if (progress < 1) animationFrame = requestAnimationFrame(settle);
        }
        settle(start);
      } else draw();
    } else {
      camera.fov = 43;
      camera.updateProjectionMatrix();
      orbit.target.set(cx, l.z + 1, -cy);
      camera.position.set(cx + size * 0.9, l.z + size * 1.25, -cy + size * 1.1);
      orbit.update();
      draw();
    }
  }
  function move(direction, amount = 0.23) {
    if (!home || mode !== "walk" || canvas.hidden) return;
    const l = home.levels.find((l) => l.id === levelId),
      a =
        yaw +
        ({ forward: 0, back: Math.PI, left: Math.PI / 2, right: -Math.PI / 2 }[
          direction
        ] || 0);
    const x = clamp(
      camera.position.x - Math.sin(a) * amount,
      0.2,
      home.width - 0.2,
    );
    const y = clamp(
      -camera.position.z + Math.cos(a) * amount,
      0.2,
      home.depth - 0.2,
    );
    const eye = camera.position.y;
    if (
      wallBoxes.some(
        (e) =>
          eye > e.z + 0.04 &&
          eye < e.z + e.height + 0.04 &&
          x > e.x - 0.12 &&
          x < e.x + e.width + 0.12 &&
          y > e.y - 0.12 &&
          y < e.y + e.depth + 0.12,
      )
    )
      return;
    const inside = (s) =>
      x >= s.x && x <= s.x + s.width && y >= s.y && y <= s.y + s.depth;
    const stairs = home.stairs || [];
    const surface = eye - 1.57;
    const previousStair = activeStair;
    if (!activeStair || !inside(activeStair)) {
      activeStair =
        stairs.find(
          (s) =>
            inside(s) &&
            ((s.from_level === l.id &&
              Math.abs(surface - s.bottom_z) < 0.35 &&
              y < s.y + 0.55) ||
              (s.to_level === l.id &&
                Math.abs(surface - s.top_z) < 0.35 &&
                y > s.y + s.depth - 0.55) ||
              ([s.from_level, s.to_level].includes(l.id) &&
                Math.abs(surface - s.landing_z) < 0.22 &&
                y >= s.landing_y &&
                y <= s.landing_y + s.landing_depth)),
        ) || null;
    }
    const bridge = (l.walkways || []).find(
      (s) => inside(s) && Math.abs(s.z - surface) < 0.28,
    );
    let z = bridge?.z ?? l.z;
    if (activeStair) {
      const s = activeStair,
        half = Math.floor(s.steps / 2),
        landing = s.landing_depth || 0,
        tread = (s.depth - landing) / s.steps,
        d = y - s.y;
      const lowRun = half * tread,
        highRun = s.depth - lowRun - landing;
      if (d < lowRun)
        z = s.bottom_z + (s.landing_z - s.bottom_z) * clamp(d / lowRun, 0, 1);
      else if (d <= lowRun + landing) z = s.landing_z;
      else
        z =
          s.landing_z +
          (s.top_z - s.landing_z) *
            clamp((d - lowRun - landing) / highRun, 0, 1);
      const id =
        d >= s.depth - 0.25 ? s.to_level : d <= 0.25 ? s.from_level : levelId;
      if (id !== levelId) {
        levelId = id;
        onLevel(id);
      }
    } else if (Math.abs(z - surface) > 0.32) {
      activeStair = previousStair;
      return;
    }
    camera.position.set(x, z + 1.57, -y);
    draw();
  }
  const keys = {
    ArrowUp: "forward",
    w: "forward",
    ArrowDown: "back",
    s: "back",
    ArrowLeft: "left",
    a: "left",
    ArrowRight: "right",
    d: "right",
  };
  canvas.addEventListener("keydown", (event) => {
    if (mode === "walk" && keys[event.key]) {
      event.preventDefault();
      move(keys[event.key]);
    }
  });
  canvas.addEventListener("pointerdown", (event) => {
    if (mode === "walk") {
      cursor = [event.clientX, event.clientY];
      canvas.setPointerCapture(event.pointerId);
      canvas.focus({ preventScroll: true });
    }
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!cursor || mode !== "walk") return;
    yaw -= (event.clientX - cursor[0]) * 0.006;
    pitch = clamp(pitch - (event.clientY - cursor[1]) * 0.006, -1.2, 1.2);
    cursor = [event.clientX, event.clientY];
    aim();
  });
  for (const name of ["pointerup", "pointercancel", "lostpointercapture"])
    canvas.addEventListener(name, () => {
      cursor = null;
    });
  function capturePose() {
    return {
      position: camera.position.clone(),
      rotation: camera.rotation.clone(),
      stair: activeStair,
      target: orbit.target.clone(),
      yaw,
      pitch,
    };
  }
  function restorePose(p) {
    if (!p) return;
    if (mode === "walk" && p.stair) {
      const fields = [
        "id",
        "from_level",
        "to_level",
        "x",
        "y",
        "width",
        "depth",
        "bottom_z",
        "top_z",
        "landing_y",
        "landing_z",
        "landing_depth",
        "steps",
      ];
      const matched = home.stairs?.find((s) =>
        fields.every((key) => s[key] === p.stair[key]),
      );
      if (!matched) return; // The new stair changed. Stay at the safe floor entry.
      activeStair = matched;
    }
    camera.position.copy(p.position);
    camera.rotation.copy(p.rotation);
    orbit.target.copy(p.target);
    yaw = p.yaw;
    pitch = p.pitch;
    if (mode !== "walk") orbit.update();
    draw();
  }
  return { setView, move, capturePose, restorePose };
}
