# Shared by check.sh and apply.sh: where the add-ons live and what state one patch is in.
PATCH_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MOD_DIR="${1:-${FREECAD_MOD_DIR:-$HOME/Library/Application Support/FreeCAD/v1-1/Mod}}"

# prints: applied | missing | conflict | absent
patch_state() {
    local dir="$MOD_DIR/$1" patch="$PATCH_DIR/$1-phase0.patch"
    if [ ! -d "$dir" ]; then
        echo absent
    elif git -C "$dir" apply --reverse --check "$patch" 2>/dev/null; then
        echo applied
    elif git -C "$dir" apply --check "$patch" 2>/dev/null; then
        echo missing
    else
        echo conflict
    fi
}

# prints a note when the add-on is no longer at the commit the patch was made against
base_note() {
    local base head
    base="$(awk -v a="$1" '$1 == a { print $2 }' "$PATCH_DIR/BASE_COMMITS.txt")"
    head="$(git -C "$MOD_DIR/$1" rev-parse HEAD 2>/dev/null)"
    if [ -n "$base" ] && [ -n "$head" ] && [ "$base" != "$head" ]; then
        echo " (add-on moved from ${base:0:7} to ${head:0:7})"
    fi
}

addons() {
    for p in "$PATCH_DIR"/*-phase0.patch; do
        basename "$p" -phase0.patch
    done
}
