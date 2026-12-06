#!/bin/bash
# Puts back the fixes that check.sh reports as missing. An add-on whose patch does not apply cleanly is left untouched.
# Usage: apply.sh [Mod folder]   Exit 1 when any add-on is still without its fixes.
. "$(dirname "${BASH_SOURCE[0]}")/_state.sh"

bad=0
for a in $(addons); do
    dir="$MOD_DIR/$a"
    patch="$PATCH_DIR/$a-phase0.patch"
    s="$(patch_state "$a")"
    if [ "$s" = missing ]; then
        # --index also stages the renames (pcb); fall back to files only when the index differs
        if git -C "$dir" apply --index --check "$patch" 2>/dev/null; then
            git -C "$dir" apply --whitespace=nowarn --index "$patch"
        else
            git -C "$dir" apply --whitespace=nowarn "$patch"
        fi
        if [ "$(patch_state "$a")" = applied ]; then
            s="applied now"
        else
            s="FAILED"
            bad=1
        fi
    elif [ "$s" = conflict ]; then
        s="conflict, left untouched"
        bad=1
        git -C "$dir" apply --check "$patch" 2>&1 | sed 's/^/    /'
    elif [ "$s" = absent ]; then
        bad=1
    fi
    printf '%-25s %s%s\n' "$s" "$a" "$(base_note "$a")"
done
exit $bad
