---
name: handoff/visualisation
domain: visualisation
stage: deliver
when_to_use: Photoreal stills, walkthroughs, turntables, sunset scenes, animated mechanisms, scenes with plants/people/decor; "show me how it looks".
entry_condition: a model to show exists
exit_condition: either a Blender render/live view made from the FreeCAD model (FreeCAD stays the source), or an exported glTF with a stated camera/lighting plan; no faked video
---

# Visualisation: FreeCAD markers, Blender assets

FreeCAD holds exact geometry and lightweight **markers** for scene assets (plants, people, decor,
cars, HDRI): a placed proxy with an asset id, bbox and licence. Blender swaps in the real CC0/CC-BY
mesh or material (Poly Haven, ambientCG, Blender CC0) at render time. Assets are fetched on first use;
only the asset id is sent.

## Steps (one default tool each)

1. **What output.** Still, panorama, walkthrough video, turntable, exploded animation; light (sun at
   time/date, HDRI, studio); quality draft/final.
2. **Materials.** `fcad render_material` / `fcad finish` on the FreeCAD objects (real names, not colours only).
3. **Markers.** `fcad entourage ...` for plants/people (light copy in FreeCAD, full mesh in Blender); real people, plants and decor: `fcad asset_find` then `fcad asset_place`;
   cars/furniture stay real parametric parts where they exist.
4. **Camera.** `fcad render_camera eye=... target=...`; for a walkthrough, a camera path through named
   rooms (`fcad walkthrough`).
5. **Render.** Stills: `fcad render view=inside room=Living quality=final style=architecture`.
   Live: `fcad blender_live view=dollhouse`. Video/animation: `fcad animate` / `walkthrough` only if
   the tool produced frames; otherwise export `fcad export_file path=...glb` and give Blender steps.
6. **Sun.** `fcad sun_study` with the site location (`site_setup`) for real sun angles at "sunset".

## Worked example (X04 turn 1: "photo realistic walkthrough video of my house with sunset")

Say FreeCAD is not a video tool; FreeCAD stays the source. Export glTF with materials; in Blender:
sun from the site lat/long at the local sunset time, camera path entry → living → kitchen at 1.6 m
eye height, 24 fps, Cycles. If `walkthrough` is available, run it and report the output file;
never claim a video that was not rendered.

## Check
- The output file exists and was looked at (Read the PNG/first frame) before replying.
- Scene assets are markers in FreeCAD with licence recorded; no heavy meshes committed into the model.

## Common errors
- Fake video from hours of screenshots; claiming an animation that wasn't made.
- Converting the FreeCAD model into meshes permanently (exact geometry lost).
- Unlicensed assets; organic detail modelled in FreeCAD.
