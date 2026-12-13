# three.js 0.187.0 (vendored)

The 3D view of the web (`web/builder/`) uses [three.js](https://threejs.org) (MIT, see
`LICENSE`). The files are copied unchanged from the npm package `three@0.187.0`
(https://registry.npmjs.org/three/-/three-0.187.0.tgz, integrity
`sha512-Qiu7R+Cmh8CstZsY1uJOSWnVlfo7ZtNLV7mF8Jltk3LB3AtDu9cRZlcnRKkAk8Y4z6KKw35z7Y7Urd7jWY8etA==`):

| file | from the package |
| --- | --- |
| `three.module.js` | `build/three.module.js` |
| `three.core.js` | `build/three.core.js` (imported by `three.module.js`) |
| `OrbitControls.js` | `examples/jsm/controls/OrbitControls.js` (imports `three`: the page maps it with an import map) |
| `LICENSE` | `LICENSE` |

`SHA256SUMS` pins them; `web/tests/test_web.py` checks it. The page loads nothing from a CDN.
The gateway gzips them once in memory (2.1 MB → about 0.45 MB on the wire).
