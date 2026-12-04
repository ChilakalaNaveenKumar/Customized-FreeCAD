---
name: mechanical/furniture
domain: furniture
stage: build
when_to_use: Standalone furniture or joinery to be made: CNC plywood desk, shelf, wardrobe carcass, bed frame, cabinet; cut list, sheet nesting, hardware list. (Placing ready-made furniture in a room is `residential/design_interiors`.)
entry_condition: a furniture item to design and fabricate
exit_condition: each panel/member is its own Body in one App::Part; joints sized from the measured stock thickness parameter; cut list and nesting from the model; hardware listed
---

# Furniture and woodworking

## Steps (one default tool each)

1. **Spec.** Overall size, use, material and **measured** thickness (ply is rarely nominal), process
   (CNC router, table saw, hand tools), finish, hardware. Defaults stated: 18 mm birch/BWP ply,
   desk height 720–750 mm, counter 850–900 mm, wardrobe depth 560–600 mm, router bit 6 mm.
2. **Params.** `fcad params set="t=18mm; W=1400mm; D=700mm; H=740mm; fit=0.2mm; bit=6mm"`.
3. **Panels.** `fcad wood_panel length=1400mm width=700mm thickness=18mm plane=XY at=0,0,722mm name=Top`;
   shelves `between='Side_L,Side_R'`. Bind sizes to Params.
4. **Joints.** CNC slot joints: slot width = t + fit, dog-bone fillets of bit/2 at inside corners;
   dowels/pocket screws `fcad wood_joint panel1=Side_L panel2=Top kind=dowels`; `wood_joinery` for others.
5. **Hardware.** `fcad hardware ...` (hinges, slides, cam locks) as linked instances.
6. **Cut list + nesting.** `fcad cut_list refs=<panels> board=2440x1220x18mm kerf=6mm` → sizes, counts,
   boards, waste; flat DXF per part; better nesting via Deepnest (say so).
7. **Deliver.** Cut list, DXF, `fcad eng_drawing part=Desk`, BOM.

## Worked example (M05: CNC plywood desk 1400 x 700, Opendesk-style)

Parts: top, two side frames, modesty panel, two stretchers, each a Body in `Desk`; height 740 mm.
Slot joints from `t + fit`, dog-bones r = 3 mm. Turn 2 "my plywood is actually 17.6 mm": set
`t=17.6mm` once → every slot updates; report the new slot width 17.8 mm. Turn 3: `cut_list`
on 2440 x 1220 → parts per sheet, sheets needed, waste %; DXF for the router.

## Check

- Each panel one solid; no panel fused to another; `clash` only at joints.
- Slot widths measured = t + fit on every joint after a thickness change.
- Cut list counts = model counts.

## Common errors

- Whole desk one solid; slots edited one by one instead of one parameter.
- Nominal 18 mm used when the user measured otherwise.
- Cut list typed by hand, not from the model.
