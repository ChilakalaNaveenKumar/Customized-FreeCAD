---
name: electronics/schematic
domain: electronics
stage: spec_netlist
when_to_use: A circuit or board is asked for ("ESP32 sensor board", "Nano clone with USB-C", "same board as these Eagle files"), or the circuit of an existing board must change.
entry_condition: no netlist for this board yet, or the user changes the circuit
exit_condition: block diagram + parts list with real MPN/LCSC ids and library footprint names + pin-level netlist; ERC clean (kicad-cli if present, else ours labelled approximate); netlist gate passed
---

# Electronics: requirements → schematic → netlist (gate)

Principle: the model chooses parts and connections; libraries supply symbols, footprints and 3D;
checkers decide. Never invent pad geometry or pin numbers.

## Steps (one default tool each)

1. **Requirements.** Supply (input, rails, current), interfaces (USB, I2C, SPI, CAN), size envelope
   or enclosure, environment, fab/assembler (default JLCPCB 2-layer 1.6 mm, assembly top side), quantity.
2. **Block diagram.** Power tree, MCU, sensors, connectors, protection. `fcad block_diagram ...` as an overview only.
3. **Real parts.** For each block a real MPN (+ LCSC C-number, JLC Basic first) and its datasheet
   application circuit: decoupling, pull-ups, crystal, CC resistors. Footprint = a KiCad library name
   (`fcad footprint_lib action=search query='SOT-23-5'`). Resolver from the KiCad install / easyeda2kicad
   is `fcad kicad_footprint` (real pads from the KiCad library); until then mark every footprint you could not resolve.
4. **Netlist** (parts with ref, value, MPN, footprint; nets pin-level). Today: draw it with
   `fcad schematic parts='[...]' nets='[...]'` via `fcad batch < file` (JSON in a file), every pin
   numbered and named; then `fcad netlist format=kicad`.
5. **ERC.** `fcad kicad_write` then `fcad kicad_check` (kicad-cli ERC); else `fcad erc` — label the result "approximate".
6. **Gate:** parts table (ref, value, MPN/LCSC, footprint, why) + net summary; `fcad stage name=brief
   waiting=1` (netlist gate); one question. 30 s silence = approved → `electronics/pcb_fab`.

## Worked example (E02: Nano-compatible board, CH340, USB-C)

From the Arduino Nano 3.0 reference schematic: ATmega328P-AU, 16 MHz crystal + 2 x 22 pF, reset
10 k pull-up + 100 nF from DTR to RESET (auto-reset), 5 V regulator, Schottky on VBUS, LEDs.
Changes: FT232RL → CH340C (internal oscillator; CH340G would need a 12 MHz crystal), mini-USB →
USB-C receptacle with 5.1 k pull-downs on CC1 and CC2 (USB-C without them gets no 5 V from C-C
cables). Header 2 x 15 at 2.54 mm, rows 15.24 mm apart (breadboard). Turn 3 "auto reset not
working, the 100 nF is there": trace DTR (CH340C pin) → 100 nF → RESET and the 10 k pull-up in the
netlist; name the likely miss.

## Check

- Every part has an MPN and a resolvable footprint; unresolved ones are listed, not guessed.
- ERC: no unconnected used pins, every power net driven, no pin on two nets.
- Required support parts present per datasheet (decaps per power pin, pull-ups, CC resistors).
- Open-source sources keep their licence (CC-BY-SA attribution for Adafruit/Arduino files).

## Common errors

- A labelled box replacing a circuit section.
- Invented footprints or pin numbers; USB-C without CC resistors; dropping I2C pull-ups.
- "ERC passed" without running one.
