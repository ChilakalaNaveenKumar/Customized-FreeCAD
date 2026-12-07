# SPDX-License-Identifier: LGPL-2.1-or-later
# ai-cad: run by Application::initApplication just before FreeCADInit.py, in the same namespace;
# FreeCADInit's load_mods takes AddonPatches out of it and calls AddonPatches.run(). Imports stay
# inside the methods so that no module is left in that namespace.

class AddonPatches:
    """
    ai-cad: puts our add-on fixes back after an add-on update (port of addon-patches/check.sh +
    apply.sh). One <AddOn>-phase0.patch per add-on folder; git apply when the add-on is a git
    checkout and git exists, the small unified-diff applier below otherwise.
    """

    SUFFIX = "-phase0.patch"
    PARAM = "User parameter:BaseApp/Preferences/Mod/AICAD"

    @classmethod
    def patch_dir(cls) -> "Path | None":
        """FREECAD_ADDON_PATCHES_DIR, else Mod/AICAD/AddonPatchesDir, else <resources>/addon-patches."""
        import os
        from pathlib import Path
        import FreeCAD

        candidates = (
            os.environ.get("FREECAD_ADDON_PATCHES_DIR", ""),
            FreeCAD.ParamGet(cls.PARAM).GetString("AddonPatchesDir", ""),
            str(Path(FreeCAD.getResourceDir()) / "addon-patches"),
        )
        for candidate in candidates:
            if candidate and Path(candidate).is_dir():
                return Path(candidate)
        return None

    @staticmethod
    def _split(text: str) -> list[str]:
        lines = text.split("\n")
        result = [line + "\n" for line in lines[:-1]]
        return result + [lines[-1]] if lines[-1] else result

    @classmethod
    def parse(cls, text: str) -> list[dict]:
        """Split a git patch into per-file diffs: old/new path, created/deleted, hunks."""
        files, hunk, left, sides = [], None, [0, 0], ()
        for line in cls._split(text):
            body = line.rstrip("\n")
            if hunk is not None and body.startswith("\\"):
                for side in sides:  # "\ No newline at end of file" ends the previous line
                    hunk[side][-1] = hunk[side][-1][:-1]
                continue
            if hunk is not None and (left[0] or left[1]):
                kind, content = (line[:1], line[1:]) if line != "\n" else (" ", "\n")
                sides = {" ": ("old", "new"), "-": ("old",), "+": ("new",)}[kind]
                for side in sides:
                    hunk[side].append(content)
                    left[side == "new"] -= 1
                continue
            if body.startswith("diff --git "):
                old, _, new = body[len("diff --git a/"):].partition(" b/")
                files.append({"old": old, "new": new, "created": False, "deleted": False, "hunks": []})
                hunk = None
            elif not files:
                continue
            elif body.startswith("new file mode"):
                files[-1]["created"] = True
            elif body.startswith("deleted file mode"):
                files[-1]["deleted"] = True
            elif body.startswith("rename from "):
                files[-1]["old"] = body[len("rename from "):]
            elif body.startswith("rename to "):
                files[-1]["new"] = body[len("rename to "):]
            elif body.startswith("GIT binary patch"):
                raise ValueError("binary patches need git")
            elif body.startswith("@@ "):
                ranges = [r[1:].split(",") for r in body.split()[1:3]]
                left = [int(r[1]) if len(r) > 1 else 1 for r in ranges]
                hunk = {"start": int(ranges[0][0]), "old": [], "new": []}
                files[-1]["hunks"].append(hunk)
        return files

    @staticmethod
    def _apply_hunks(lines: list[str], hunks: list[dict], reverse: bool) -> list[str] | None:
        src, dst = ("new", "old") if reverse else ("old", "new")
        result, offset = list(lines), 0
        for hunk in hunks:
            old, new = hunk[src], hunk[dst]
            guess = max(hunk["start"] - 1 + offset, 0)
            spots = [p for p in range(len(result) - len(old) + 1) if result[p:p + len(old)] == old]
            if not spots:
                return None
            pos = min(spots, key=lambda p: abs(p - guess))
            result[pos:pos + len(old)] = new
            offset += len(new) - len(old)
        return result

    @classmethod
    def plan(cls, root: "Path", files: list[dict], reverse: bool) -> "dict[Path, str | None] | None":
        """New content per path (None = delete) if the patch applies cleanly, else None."""
        writes = {}
        for diff in files:
            src, dst = (diff["new"], diff["old"]) if reverse else (diff["old"], diff["new"])
            created, deleted = (diff["deleted"], diff["created"]) if reverse else (diff["created"], diff["deleted"])
            src_path, dst_path = root / src, root / dst
            if created:
                if dst_path.exists():
                    return None
                lines = []
            else:
                if not src_path.is_file():
                    return None
                lines = cls._split(src_path.read_bytes().decode("utf-8", "surrogateescape"))
            if src != dst and not created and dst_path.exists():
                return None
            lines = cls._apply_hunks(lines, diff["hunks"], reverse)
            if lines is None or (deleted and lines):
                return None
            if src != dst or deleted:
                writes[src_path] = None
            if not deleted:
                writes[dst_path] = "".join(lines)
        return writes

    @staticmethod
    def _git(directory: "Path", *args: str) -> bool:
        import shutil
        import subprocess
        git = shutil.which("git")
        if not git or not (directory / ".git").exists():
            raise FileNotFoundError("git")
        result = subprocess.run([git, "-C", str(directory), "apply", *args], capture_output=True)
        return result.returncode == 0

    @classmethod
    def state(cls, directory: "Path", patch: "Path") -> str:
        """applied | missing | conflict | absent, as check.sh reports it."""
        if not directory.is_dir():
            return "absent"
        try:
            if cls._git(directory, "--reverse", "--check", str(patch)):
                return "applied"
            return "missing" if cls._git(directory, "--check", str(patch)) else "conflict"
        except FileNotFoundError:
            pass
        files = cls.parse(patch.read_bytes().decode("utf-8", "surrogateescape"))
        if cls.plan(directory, files, reverse=True) is not None:
            return "applied"
        return "missing" if cls.plan(directory, files, reverse=False) is not None else "conflict"

    @classmethod
    def apply(cls, directory: "Path", patch: "Path") -> bool:
        """Apply a missing patch; the add-on is left untouched when it does not apply cleanly."""
        try:
            if cls._git(directory, "--index", "--check", str(patch)):
                return cls._git(directory, "--whitespace=nowarn", "--index", str(patch))
            return cls._git(directory, "--whitespace=nowarn", str(patch))
        except FileNotFoundError:
            pass
        files = cls.parse(patch.read_bytes().decode("utf-8", "surrogateescape"))
        writes = cls.plan(directory, files, reverse=False)
        if writes is None:
            return False
        for path, content in writes.items():
            if content is None:
                path.unlink()
        for path, content in writes.items():
            if content is not None:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content.encode("utf-8", "surrogateescape"))
        return True

    @classmethod
    def run(cls, mod_dirs: "collections.abc.Iterable[Path]", fallback_mod_dir: "Path") -> dict[str, str]:
        """Check every patch and re-apply the missing ones; report to the Report view."""
        import FreeCAD

        patches = cls.patch_dir()
        if patches is None or not FreeCAD.ParamGet(cls.PARAM).GetBool("ReapplyAddonPatches", True):
            return {}
        folders = {path.name: path for path in mod_dirs}
        report = {}
        for patch in sorted(patches.glob("*" + cls.SUFFIX)):
            name = patch.name[: -len(cls.SUFFIX)]
            directory = folders.get(name, fallback_mod_dir / name)
            try:
                status = cls.state(directory, patch)
                if status == "missing":
                    status = "reapplied" if cls.apply(directory, patch) and cls.state(directory, patch) == "applied" else "failed"
            except (OSError, ValueError) as e:
                status = f"failed ({e})"
            report[name] = status
            if status == "reapplied":
                FreeCAD.Console.PrintMessage(f"Add-on fixes re-applied to {name}\n")
            elif status != "applied" and status != "absent":
                FreeCAD.Console.PrintWarning(
                    f"Add-on fixes for {name}: {status}; the add-on changed under {patch}, it was left untouched\n"
                )
        return report
