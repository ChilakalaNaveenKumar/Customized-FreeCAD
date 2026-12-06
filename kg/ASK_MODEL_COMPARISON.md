# cadkg ask: Haiku vs Sonnet vs Opus (measured 2026-12-06)

Same prompt, same write-ups, effort high. Two questions; citations spot-checked against the code.

| Question | Model | Time | Cost | Right answer? | Citations checked |
|---|---|---|---|---|---|
| add a door into a wall | Haiku | 118 s | $0.09 | yes | door signature, BimDoor.py:34, commands.py:163, aliases.py:64 all correct (door cited at :448, def is :448, decorator :447) |
| | Sonnet | 70 s | $0.48 | yes | bim.py:447-452, bimx.py:641 `opening`, bim2.py:1492 all correct; also found the bare-hole tool |
| | Opus | 70 s | $0.90 | yes | bim.py:447, signature matches; door_window_edit cited :1489-1493 (def at :1492) |
| undo steps, window + worker | Haiku | 138 s | $0.06 | yes | server.py:190-191, :205-207, InitGui.py:78-80, Gui/Document.cpp:540, App/Document.cpp:712 correct |
| | Sonnet | 76 s | $0.38 | yes | same facts, plus "change InitGui line too" |
| | Opus | 74 s | $0.56 | yes | same facts, plus where the limit is enforced (Document.cpp:497-499) and the undo_steps tool (elec_io.py:1263), both correct |

No wrong function name or line found in any of the six answers (not every citation was checked).
Answers saved in kg/asks/.
