// Furniture at saved dimensions, shared by Town and the Blender board export.
import { studioFurniture } from "./studio_furniture.js";

export const FURNITURE_PROFILE = "detailed-v1";
export const bedroomNativeSlots = new Set(["belaya", "queen-bed", "desk-chair", "bedside-lamp"]);

export function detailedFurniture(f, suiteYaw, diningVariant) {
  const existing = studioFurniture(f, suiteYaw, diningVariant);
  if (existing.length) return existing;
  const [w, d, h] = [f.width_m, f.depth_m, f.height_m];
  const parts = [];
  const add = (name, finish, xyz, wdh, radius = 0.009, shape = "box") => {
    parts.push({name, finish, xyz: [f.x_m + xyz[0], f.y_m + xyz[1], xyz[2]], wdh, radius, shape});
  };
  const wood = f.id === "refrigerator" ? "steel" : "oak";
  if (f.category === "storage" || f.category === "wardrobe") {
    const front = 0.025, base = Math.min(0.12, h / 4);
    const span = h - base - 0.035;
    const drawers = f.id.includes("dresser");
    const rows = drawers ? 3 : 1;
    add("Recessed plinth", "ink", [w / 2, d / 2, base / 2], [w * 0.87, d * 0.77, base]);
    add("Cabinet case", wood, [w / 2, (d + front) / 2, (h + base) / 2], [w, d - front, h - base]);
    for (let row = 0; row < rows; ++row) {
      for (let col = 0; col < 2; ++col) {
        const x = w * (col + 0.5) / 2, z = base + span * (row + 0.5) / rows;
        add(drawers ? "Drawer face" : "Door panel", wood, [x, front * 0.64, z], [w / 2 - 0.008, front * 0.7, span / rows - 0.006]);
        add("Recessed pull", f.id === "refrigerator" ? "ink" : "brass",
          [x, 0.004, z], [w * 0.17, 0.008, 0.019], 0.003);
      }
    }
  } else if (f.category === "chair") {
    const s = h * 0.52;
    for (const x of [w * .14, w * .86]) {
      for (const y of [d * .14, d * .86])
        add("Oak chair leg", "oak", [x, y, s * .47], [w * .085, d * .085, s * .94]);
      add("Back upright", "oak", [x, d * .9, h * .72], [w * .077, d * .083, h * .47]);
    }
    add("Tailored upholstery", "moss", [w / 2, d / 2, s], [w, d * .91, h * .13], 0.035);
    add("Shaped backrest", "oak", [w / 2, d * .93, h * .865], [w, d * .14, h * .27], 0.025);
  } else if (f.category === "desk" || f.category === "table" || f.category === "bench") {
    const top = Math.min(0.049, h * .16), leg = h - top;
    add("Beveled timber top", "oak", [w / 2, d / 2, h - top / 2], [w, d, top], 0.014);
    for (const x of [w * .12, w * .88])
      for (const y of [d * .14, d * .86])
        add("Timber leg", "walnut", [x, y, leg / 2], [w * .061, d * .10, leg], 0.007);
    add("Inset apron", "oak", [w / 2, d / 2, leg * .91], [w * .85, d * .76, leg * .15]);
  } else if (f.category === "lamp") {
    add("Weighted base", "ink", [w / 2, d / 2, h * .02], [w * .8, d * .8, h * .04], 0, "cylinder");
    add("Brushed brass stem", "brass", [w / 2, d / 2, h * .46], [w * .08, d * .08, h * .9], 0, "cylinder");
    add("Linen shade", "paper", [w / 2, d / 2, h * .9], [w, d, h * .2], 0, "cylinder");
  }
  return parts;
}

// Small styling pieces sit within the verified desktop and share its position.
export function desktopAccents(part) {
  const desk = part.design.furniture.find((piece) => piece.id === "belaya");
  if (!desk || desk.width_m < 0.8 || desk.depth_m < 0.38) return [];
  const { x_m: x, y_m: y, height_m: height, width_m: width, depth_m: depth } = desk;
  const parts = [];
  const add = (name, finish, local, wdh, shape = "cylinder", radius = 0) =>
    parts.push({
      name,
      finish,
      xyz: [x + local[0], y + local[1], height + local[2]],
      wdh,
      shape,
      radius,
    });
  const lamp = [0.20, depth * 0.62];
  add("Task lamp weighted base", "brass", [...lamp, 0.014], [0.155, 0.155, 0.028]);
  add("Task lamp riser", "brass", [...lamp, 0.18], [0.014, 0.014, 0.34]);
  add("Task lamp pivot arm", "brass", [lamp[0] + 0.08, lamp[1], 0.35],
    [0.17, 0.014, 0.014], "box", 0.005);
  add("Task lamp shade", "brass", [lamp[0] + 0.16, lamp[1], 0.309],
    [0.074, 0.074, 0.103]);
  add("Inset opal lens", "paper", [lamp[0] + 0.16, lamp[1], 0.257],
    [0.06, 0.06, 0.005]);

  const potX = width - 0.21, potY = depth * 0.65;
  add("Glazed stoneware planter", "marble", [potX, potY, 0.057],
    [0.125, 0.125, 0.114], "sphere");
  add("Planter opening", "ink", [potX, potY, 0.104], [0.07, 0.07, 0.005]);
  for (const [dx, dy, leaf] of [[0.03, 0.025, 0.16], [-0.04, 0.028, 0.175],
    [-0.038, -0.04, 0.13], [0.047, -0.008, 0.143], [0.0, 0.0, 0.201]]) {
    const length = leaf - 0.10;
    add("Plant stem", "moss", [potX + dx / 2, potY + dy / 2, 0.10 + length / 2],
      [0.005, 0.005, length]);
    add("Plant leaf", "moss", [potX + dx, potY + dy, leaf],
      [0.05, 0.025, 0.015], "sphere");
  }
  return parts;
}
