# Native 3D visual workspace — visual and operating guide (v0.7)

## Required runtime

The Godot project is native source. Open `project.godot` in the official **Godot 4.5+** editor. Godot itself is not redistributed in this package. A computer with a Vulkan-capable GPU is recommended for the default **Forward+** renderer. This release was developed without a Godot executable available for native testing.

## Graphics fallback

1. Back up `project.godot`.
2. Copy the contents of `project_compatibility.godot` over `project.godot`.
3. Reimport in Godot, then run. Compatibility renders may lack the Forward+-specific ambient occlusion and anti-aliasing effects.
4. If the scene reports unsupported `Environment.ssao_*` properties or warnings, set `ssao_enabled = false` in `scripts/Main.gd` and retry.

## Practical controls

- Right mouse button: orbit; middle: pan; scroll wheel: zoom.
- The main left panel scrolls independently of the 3D viewport.
- Select assets, press **F** to focus them, then press **E** to enter/exit move mode.
- Save scene parameters from Godot to the *Godot* user data folder. It will override the bundled JSON until manually cleared.
- View modes show overview, intake/washing, fry line, packaging, and warehouse. Synthetic CCTV is not a stream from real cameras.
- Adjust vehicle speed, belt length/width/speed, fryer target and illustrative staff count; these are demonstration controls, not validated process-control parameters.

## Model fidelity / asset provenance

The 27 GLB models are in-house original mechanical illustrations, *not* true CAD twins of real machines. The visible frames, valves, pipes, motor covers and guards are conceptual details. Mechanical clearances, sanitary standards, material properties, dynamic behaviors, collision proxies and mass properties must be verified against real vendor data before real engineering decisions.

For genuine realism, gather written commercial-use permissions and exact STEP/URDF/SDF vendor files, dimensional drawings, process design data and calibrated joint/sensor specs. `tools/install_authorized_asset.py` can place licensed GLBs in the catalog but does not build joint hierarchies or controllers.

## Visual evidence

`examples/ForgeTwin_v07_actual_3D_assets_render.png` and close-ups are offscreen VTK renders of meshes bundled in this package. They let you assess the *actual* asset detail even where the Godot editor is unavailable. Do not label them native screenshots.

## Security and safety

Completely offline, virtual assets and synthetic people only. No real machinery outputs, biometric identification, safety-rated driving, collision certification or workplace surveillance integration.
