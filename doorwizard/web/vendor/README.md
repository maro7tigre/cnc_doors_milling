# Vendored files

Everything the interface loads, so it works without internet. Nothing here is edited by hand.

| File | Source |
| --- | --- |
| `preact.js` | `htm@3.1.1/preact/standalone.module.js` (Preact, hooks and htm) |
| `three.js` | `three@0.188.0`, only the classes listed below, bundled with esbuild |
| `*.woff2` | `@fontsource/barlow`, `@fontsource/barlow-semi-condensed`, `@fontsource/ibm-plex-mono` |

To rebuild `three.js`, put this in `entry.js` and run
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
