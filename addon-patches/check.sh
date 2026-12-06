#!/bin/bash
# Reports, per add-on, whether our fixes are in place. Exit 1 when any is missing, in conflict or absent.
# Usage: check.sh [Mod folder]   (default: $FREECAD_MOD_DIR, else the FreeCAD 1.1 user Mod folder)
. "$(dirname "${BASH_SOURCE[0]}")/_state.sh"

bad=0
for a in $(addons); do
    s="$(patch_state "$a")"
    case "$s" in
        applied) hint="" ;;
        missing) hint="  -> run apply.sh"; bad=1 ;;
        conflict) hint="  -> the add-on changed under the patch; redo the fix by hand, then regenerate the patch"; bad=1 ;;
        absent) hint="  -> add-on folder not found in $MOD_DIR"; bad=1 ;;
    esac
    printf '%-9s %s%s%s\n' "$s" "$a" "$(base_note "$a")" "$hint"
done
exit $bad
