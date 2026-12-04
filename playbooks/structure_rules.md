---
name: structure_rules
domain: all
stage: all
when_to_use: Reference for how to group and contain objects. Pull it when building a multi-part object, a building, a board, or when check reports a structure problem.
entry_condition: any build or structure repair
exit_condition: check reports no root solids, no unlinked duplicate shapes, no BIM element outside a storey, no Body with more than one solid
---

# Structure rules

Source: `analysis/research/02_model_structure_grouping.md` §2–§8 (cited as 02 §x) and
`DECISION_architecture.md` §2. Each rule is "if → then".

**Enforcement column**
- **TOOL** = a tool must guarantee it (creating tools do it by default; `check`† fails when it is broken).
  Until the tool exists, the AI does it and verifies it.
- **CHECK** = the tool cannot prevent it, but `check`† / lint reports it.
- **AI** = judgement; stays in playbooks.

Four separate axes, never one folder tree (02 §1): **where** it is (storey/space, Part), **how it
displays** (layer), **what it is** (IfcType/classification), **how it is organised** (Group).

## A. Universal

| # | If | Then | Enforced |
|---|---|---|---|
| U1 | Creating any solid | It goes into a container (active storey, Part, Body, Assembly), never the document root. If none is active, make/pick one named after the object. | TOOL (02 §8.1) |
| U2 | The thing is one piece of material, made in one go | One `PartDesign::Body` (or one Part feature). | AI |
| U3 | A Body yields more than one solid after recompute | Split into Bodies or report; a chair is never one Body. | CHECK (02 §8.5) |
| U4 | Two pieces can move, come apart, differ in material/process, are bought, or need their own BOM line/drawing | Separate Bodies, each in its own `App::Part` (with Id/Type/Material set). | AI (02 §2.2) |
| U5 | Several Bodies form one object the user names ("a table") | Wrap them in one `App::Part` labelled after the object. | AI |
| U6 | A named object contains named sub-objects | Nested `App::Part`s; use Assembly + sub-assemblies if joints or motion are needed. | AI |
| U7 | The same shape appears 2 or more times | One definition + `App::Link`s (`clone`), or a Draft link array if patterned. Never Std Copy. | TOOL default + CHECK duplicates (02 §8.2) |
| U8 | The user wants a variant that must later diverge | Real copy; write the reason in Label2. | AI |
| U9 | Repeats follow a grid or circle | OrthoArray/PolarArray in link mode, or Link ElementCount. | AI |
| U10 | A repeated feature inside one solid (holes, ribs, vents, teeth) | PartDesign Linear/Polar pattern or MultiTransform, not separate objects. | AI |
| U11 | A number drives size or position | Put it in the model's one VarSet/Params sheet; bind geometry by expression. | TOOL (02 §8.8) |
| U12 | Creating an object | Label = role-based, unique, human (`Leg_FL`, `Wall_Ext_N`); reject `Box001`/`Pad002`. Address by internal Name, show Label. | TOOL (02 §8.7) |
| U13 | Folders are wanted only for tidiness | `App::DocumentObjectGroup`; never rely on it for placement. | AI |
| U14 | Asked to move/rotate a plain Group | Convert to (or offer) `App::Part` and move that, not the children one by one. | TOOL (02 §8.6) |
| U15 | Display or drawing control is needed | Draft Layer, independent of containers. | AI |
| U16 | Placing a sketch or datum | Attach to Origin planes or datums with offsets; to a generated face only with an explicit reason. | TOOL default (02 §8.9) |
| U17 | Adding fillets/chamfers | Last in the Body. | AI |
| U18 | Before saying "done" | Run the structure report (`check`†; today `fcad verify` + `fcad inspect deep=1`): tree, links → sources, orphans, duplicates. | TOOL (02 §8.11) |

## B. Mechanical

| # | If | Then | Enforced |
|---|---|---|---|
| M1 | The object has moving parts or the user asks for motion | Assembly: root Assembly, components inserted as links, joints, one grounded part. | AI |
| M2 | Parts must fit each other (lid on box, hole patterns) | Shared master sketch / parameters; binders from the master sketch, not from faces. | AI |
| M3 | Fasteners or standard bought items | One definition per size (Fasteners add-on), linked instances, own Part with Id/vendor. | AI |
| M4 | A bought part is needed as a reference (board, motor, enclosure) | Model it as a simple reference body from its drawing, label it `REF_<name>`, mark it bought (part_info); never fuse it into your parts. | AI |
| M5 | The user asks for versions (S/M/L) | Configuration table (`config_table`) or VarSet sets, not duplicated models. | AI |
| M6 | Parts for printing or cutting | Each printed/cut piece is its own Body so it exports alone. | CHECK at export |

## C. Architecture / BIM

| # | If | Then | Enforced |
|---|---|---|---|
| B1 | Starting a building | Site → Building → one BuildingPart per storey, IfcType Building Storey, correct elevation and height. | TOOL (`level`) |
| B2 | Creating a wall, slab, door, window, column, beam, stair, furniture | It is in exactly one storey; the tool sets it from elevation if not given. | TOOL (02 §8.4) |
| B3 | A room | An Arch Space in its storey (`room`), named, so schedules and area statements count it. | AI |
| B4 | Several identical floors | Model the typical floor once (one BuildingPart); other storeys hold a Link to it with only the Z offset (`repeat_storey`†). | TOOL (02 §8.3) |
| B5 | A floor differs slightly from the typical floor | Typical link + per-floor additions beside the link in that storey; never a full copy that is then edited. | AI |
| B6 | An edit is asked on a linked floor | Decide: edit the typical source (all linked floors) or add a per-floor override. Say which floors change. | AI |
| B7 | Repeated doors, windows, chajjas, fixtures, furniture | One definition per type + links; type data (size, IfcType) on the definition. | TOOL default (clone) |
| B8 | Vertical elements that pass through floors (lift shaft, stair core, columns, risers) | Same XY on every storey; check alignment per storey. | CHECK |
| B9 | Assigning layers | NCS-style names (`A-WALL`, `A-DOOR`, `A-GLAZ`, `A-FLOR`, `S-COLS`, `A-FURN`), one per category; never instead of containers. | TOOL (02 §8.10) |
| B10 | IFC delivery or classification asked | IfcType on every element (wall, slab, column, beam, door, window, stair, railing, roof, space, covering); no proxies for things that have a class. | CHECK |
| B11 | Before IFC export | Pre-check: elements outside storeys, missing IfcType, Links/Parts/Bodies (not fully supported by the exporter); expand linked floors into real elements per storey. | TOOL (02 §8.12, amendment) |
| B12 | A protected or existing element (household shelter, load-bearing wall, party wall) | Mark it (Label2 + layer `A-EXST`/`A-PROT`); edits to it need an explicit rule check first. | AI |

## D. Electronics

| # | If | Then | Enforced |
|---|---|---|---|
| E1 | A PCB is involved | `App::Part` `PCB_<name>` with a Body for the substrate (outline sketch + thickness + holes). | AI |
| E2 | Components | One package definition per footprint/3D model; links named by reference designator (R1, U3), placed by x/y/rotation/side. | AI |
| E3 | Pad, footprint, 3D package geometry | From a library file (KiCad footprint/STEP, easyeda2kicad), never invented. | TOOL (resolver)† |
| E4 | An enclosure must fit a board | The enclosure references the board outline/holes through a binder; the board never references the enclosure. | AI |
| E5 | KiCad round-trip | Keep the board outline as a sketch so it can be pushed back (`kicad_board action=push`). | AI |

## E. What tools must enforce (summary)

TOOL: U1, U7 (default), U11, U12, U14, U16, U18, B1, B2, B4, B7 (default), B9, B11, E3.
CHECK: U3, U7 (duplicates), M6, B8, B10.
Everything else is judgement and lives in the playbooks.
