# 3D door view

`carve.js` removes wood along the previewed moves, `scene.js` draws the door, `controls.js` moves the view and `view.js` is what `door_view.py` calls.

`three.js` is `three@0.188.0` (MIT, see `LICENSE-three.txt`), only the classes below, bundled with esbuild so the app works offline. To rebuild it, put this in `entry.js` and run
`npx esbuild entry.js --bundle --format=esm --minify --legal-comments=inline --outfile=three.js`.

```js
export {
  AmbientLight, BufferAttribute, BufferGeometry, CanvasTexture, Color, CylinderGeometry,
  DirectionalLight, DoubleSide, Group, HemisphereLight, LineBasicMaterial, LineSegments, Mesh,
  MeshBasicMaterial, MeshStandardMaterial, PerspectiveCamera, RepeatWrapping, SRGBColorSpace,
  Scene, Shape, Path, ShapeGeometry, Vector3, WebGLRenderer,
} from "three";
export { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
```
