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
