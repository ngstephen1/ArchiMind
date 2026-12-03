// A small clay tabby, drawn with the same Three.js library as the walkthrough.
import * as T from "three";

export function studioCat(canvas) {
  const renderer = new T.WebGLRenderer({ canvas, alpha: true, antialias: true });
  renderer.setSize(136, 112, false);
  const scene = new T.Scene();
  const camera = new T.OrthographicCamera(-1.7, 1.7, 1.4, -1.4, 0.1, 20);
  camera.position.set(0.8, 1.5, 7);
  camera.lookAt(0, 0.12, 0);
  const cat = new T.Group();
  scene.add(cat);
  const sphere = new T.SphereGeometry(1, 24, 16);
  const cone = new T.ConeGeometry(1, 2, 4);
  function piece(geometry, color, x, y, z, w, h, d) {
    const mesh = new T.Mesh(geometry, new T.MeshStandardMaterial({ color, roughness: 0.78 }));
    mesh.position.set(x, y, z);
    mesh.scale.set(w, h, d);
    cat.add(mesh);
    return mesh;
  }
  const fur = 0xdd8c51, cream = 0xffe1ba, ink = 0x342c29;
  const oval = (...args) => piece(sphere, ...args);
  oval(fur, 0, -0.4, 0, 0.61, 0.68, 0.52);
  oval(cream, 0, -0.4, 0.42, 0.35, 0.39, 0.16);
  for (const side of [-1, 1]) {
    oval(cream, side * 0.32, -0.94, 0.23, 0.24, 0.15, 0.29);
    const ear = piece(cone, fur, side * 0.49, 0.85, 0, 0.34, 0.47, 0.27);
    ear.rotation.z = -side * 0.20;
    const lining = piece(cone, 0xeaab98, side * 0.51, 0.88, 0.16, 0.21, 0.30, 0.12);
    lining.rotation.z = ear.rotation.z;
  }
  oval(fur, 0, 0.44, 0.08, 0.78, 0.64, 0.57);
  for (const side of [-1, 1]) {
    oval(ink, side * 0.31, 0.49, 0.59, 0.077, 0.10, 0.052);
    oval(0xffffff, side * 0.31 - 0.019, 0.52, 0.63, 0.022, 0.025, 0.014);
    oval(cream, side * 0.13, 0.25, 0.61, 0.19, 0.13, 0.10);
    oval(0xb8683e, side * 0.19, 0.91, 0.42, 0.04, 0.09, 0.02);
  }
  oval(ink, 0, 0.34, 0.70, 0.082, 0.056, 0.04);
  oval(0x35654e, 0, -0.10, 0.1, 0.59, 0.12, 0.48);
  oval(0xefc476, 0, -0.21, 0.55, 0.09, 0.09, 0.045);
  const curve = new T.CatmullRomCurve3([[0.43,-0.84,-0.22],[0.92,-0.68,-0.20],[1.03,-0.20,-0.17],[0.93,0.07,-0.15]].map(v=>new T.Vector3(...v)));
  piece(new T.TubeGeometry(curve, 24, 0.13, 12, false), fur, 0, 0, 0, 1, 1, 1);
  oval(cream, 0.93, 0.07, -0.15, 0.13, 0.14, 0.13);
  scene.add(new T.HemisphereLight(0xfff7ea, 0xaa947e, 2.1));
  const light = new T.DirectionalLight(0xfff7e5, 2.5);
  light.position.set(-3, 5, 4);
  scene.add(light);
  let frame = 0;
  return (animate) => {
    cancelAnimationFrame(frame);
    function draw(time) {
      cat.rotation.y = -0.12 + (animate ? Math.sin(time / 950) * 0.28 : 0);
      renderer.render(scene, camera);
      if (animate && canvas.offsetWidth && !document.hidden) frame = requestAnimationFrame(draw);
    }
    draw(performance.now());
  };
}
