# Building the FreeCAD C++ tree (cpp/FreeCAD, 1.1.4) on this Mac

Written 2026-12-06 from read-only checks. Nothing was installed, configured or built.
Every time and size marked "estimate" is a guess, not a measurement.

## Short answer

- The tools are here (cmake, ninja, ccache, pixi, Apple clang). The **libraries are not**: the pixi
  environment that holds Qt6, OCCT, Coin, Python, PySide and the rest lived on the ADATA drive, which
  is not mounted. `cpp/FreeCAD/.pixi` and `cpp/FreeCAD/.git` are symlinks into `/Volumes/ADATA/...`.
- So step one is either plug the ADATA drive in, or recreate the environment with `pixi install`
  (the lock file is in the tree and pins the same library builds the app bundle ships).
- Disk is the tight spot: 34 GiB free on a 460 GiB disk (93 % used). Environment + build tree need
  roughly 15 to 25 GiB (estimate).
- The 0006 patch is not applied by a build step: the edits are already in `cpp/FreeCAD/src`.
  The patch is the record (and the way to apply the same fixes to another checkout).

## What is on this machine

| item | found | note |
|---|---|---|
| CPU / RAM | Apple M3 Pro, 12 cores, 36 GiB | on battery when checked |
| macOS / SDK | macOS 27.0.1, SDK 27.0 at `/Library/Developer/CommandLineTools/SDKs/MacOSX.sdk` | Command Line Tools only, no Xcode.app |
| Compiler | Apple clang 21.0.0 (`/usr/bin/clang++`) | pixi would bring its own clang 18.1.8 (`clangxx_osx-arm64`) |
| cmake | 4.5.1 (Homebrew) | presets set `CMAKE_POLICY_VERSION_MINIMUM=3.5`, so cmake 4 is expected to work |
| ninja | `/Library/Frameworks/Python.framework/Versions/3.10/bin/ninja` | pixi also installs one |
| ccache | 4.14.4 (Homebrew) | |
| pixi | 0.85.0 (Homebrew); `pixi.toml` needs >= 0.48 | |
| pixi package cache | `~/Library/Caches/rattler` 3.8 GiB, holds the big packages (qt6-main, occt, coin3d, pyside6, vtk-base, python 3.11, boost, clangxx, smesh, pcl) | `pixi install` should mostly reuse it instead of downloading |
| pixi environment | **missing** (`cpp/FreeCAD/.pixi` -> unmounted `/Volumes/ADATA/Mac-Offload/...`) | |
| git metadata | **missing** (`cpp/FreeCAD/.git` -> same unmounted drive) | the build still works; version strings come out as "Unknown" |
| Qt6 outside pixi | none. `/opt/anaconda3/bin/qmake` is Qt 5.15.2, not usable | |
| OCCT, Coin, PySide outside pixi | none in Homebrew | |
| swig | not on PATH (pixi provides 4.3.1) | |
| 3Dconnexion framework | `/Library/Frameworks/3DconnexionClient.framework` not installed | the macOS preset sets `FREECAD_3DCONNEXION_SUPPORT=Both`; the shipped libFreeCADGui links that framework. If configure or link complains, override it with `-DFREECAD_3DCONNEXION_SUPPORT=None` (not tried) |
| Submodule sources | present in the tree (`src/3rdParty/OndselSolver`, `GSL`, `src/Mod/AddonManager`, `tests/lib`) | no `git submodule update` needed |
| Source size | `src` is 470 MiB; 1,981 FreeCAD .cpp files plus 1,614 third-party source files | |
| Free disk | 34 GiB | |

## What the app bundle was built against (`otool -L`, `conda-meta`)

`apps/FreeCAD-dev.app` is the conda build of FreeCAD 1.1.4 (package `freecad-1.1.4-he8ea13f_0`,
library files dated 2026-11-30), 2.7 GiB, arm64, minimum macOS 11.0.

| library | version in the bundle | pinned in `cpp/FreeCAD/pixi.lock` (osx-arm64) |
|---|---|---|
| Qt (`libQt6Core.6`, Widgets, Gui, OpenGL, Svg, Xml, Network, UiTools, PrintSupport) | 6.8.3 (`qt6-main-6.8.3-hc9525f7_4`) | same build |
| OCCT (`libTKernel.7.8`) | 7.8.1 (`occt-7.8.1-all_h869bdd7_203`) | same build |
| Coin (`libCoin.80`) | 4.0.3 (`coin3d-4.0.3-h705ab75_2`) | same build |
| Python | 3.11.14 (`libpython3.11`) | same build |
| PySide / shiboken | 6.8.3 (`pyside6-6.8.3-py311h8511715_0`) | same build |
| pivy | 0.6.9 | same build |
| VTK | 9.3.1 | same build |
| SMESH | 9.9.0.0 | same build |
| xerces-c | 3.3.0 (`libxerces-c-3.3`) | same build |
| yaml-cpp | 0.8.0 | same build |
| fmt | 12.1.0 (`libfmt.12`) | 12.0.0 (same `libfmt.12` library name) |
| Boost | 1.86.0 | 1.86.0 |
| libc++ | conda `libcxx` 21.1.7 (`@rpath/libc++.1.dylib`) | same build |
| TBB, HDF5, PCL, Eigen | 2022.3.0, 1.14.3, 1.15.0, 3.4.0 | same builds |

This matters: libraries built from the locked pixi environment are binary-compatible with the ones
inside the bundle, so rebuilt FreeCAD libraries can be dropped into the bundle. Do not run
`pixi update`; that would move the pins.

Bundle layout: the three core libraries (`libFreeCADBase.dylib`, `libFreeCADApp.dylib`,
`libFreeCADGui.dylib`) and all 47 module libraries (`Part.so`, `PartGui.so`, ...) are in
`Contents/Resources/lib/`, each with run path `@loader_path/`. `Contents/Resources/Mod/` holds
only Python and resources, including our AIBridge and AutoCADFeel.

Signing: hardened runtime, Team ID 289DJRF23X, with the entitlement
`com.apple.security.cs.disable-library-validation`. That entitlement is what lets libraries signed
by someone else (or ad hoc) load. `codesign --verify --deep` already reports "a sealed resource is
missing or invalid", which is expected because we added files under `Mod/`.

## Commands I would run (in this order)

Not run. `pixi run configure-release` is avoided on purpose: its `initialize` step runs
`git submodule update`, which fails without `.git`.

```sh
cd ~/workarea/ai-cad/cpp/FreeCAD

# 0. only if the ADATA drive stays unplugged: replace the dangling link with a real folder
#    (owner decision: this changes where the environment lives)
#    rm .pixi            # removes the symlink only
# 1. recreate the locked environment (several GiB; mostly from the local cache)
pixi install --frozen

# 2. configure. Preset: Ninja, Release, build dir build/release, external SMESH/fmt, PCL, tests on
pixi run cmake --preset conda-macos-release \
    -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache
#    if the 3Dconnexion framework is reported missing, add: -DFREECAD_3DCONNEXION_SUPPORT=None

# 3. build the base libraries first: catches errors in the widely included headers we changed
pixi run cmake --build build/release --target FreeCADBase FreeCADApp -- -j4

# 4. build everything
nice -n 10 pixi run cmake --build build/release -- -j4

# 5. C++ unit tests (ENABLE_DEVELOPER_TESTS is ON in the preset)
pixi run ctest --test-dir build/release --output-on-failure

# 6. run from the build tree, without touching the app bundle
pixi run build/release/bin/FreeCADCmd -c "import FreeCAD; print(FreeCAD.Version())"
```

`-j4` and `nice` are there for laptop heat. The project caps compile jobs at one per GiB of RAM
(36 here), so plain `cmake --build` would use every core.

To shorten the first build, modules we do not use can be switched off at configure time, for
example `-DBUILD_FEM=OFF -DBUILD_ROBOT=OFF -DBUILD_REVERSEENGINEERING=OFF -DBUILD_INSPECTION=OFF
-DENABLE_DEVELOPER_TESTS=OFF`. Only do that for a compile check: a build meant to replace the
bundle's libraries has to keep every module the bundle ships.

## Build time (estimate, not measured)

- Full Release build of everything, all 12 cores: about 40 to 90 minutes, CPU pinned the whole
  time. This is from typical FreeCAD build reports on Apple Silicon scaled to this machine, not
  from a run here.
- With `-j4` to keep heat down: about 2 to 3 hours.
- Rebuild after this patch on an existing build: `src/App/MappedName.h` and
  `src/App/ExtensionPython.h` are included almost everywhere, so most of App, Gui and the modules
  recompile. Expect most of a full build the first time; later small edits take minutes.
- `pixi install`: 5 to 20 minutes, depending on how much comes from the cache.
- Disk: environment 6 to 8 GiB, Release build tree 8 to 15 GiB (a Debug build is much larger).

## Putting the built libraries into `apps/FreeCAD-dev.app`

Safer first: do not replace anything. Run the build tree (step 6) and the aibridge tests against
`build/release/bin/FreeCADCmd`, or copy the app and work on the copy.

When the build is good:

```sh
cd ~/workarea/ai-cad/cpp/FreeCAD
# install into a staging folder so the libraries get install-time run paths
pixi run cmake --install build/release --prefix "$PWD/build/stage"

APP=~/workarea/ai-cad/apps/FreeCAD-dev-cpp.app          # a copy, not the working app
cp -R ~/workarea/ai-cad/apps/FreeCAD-dev.app "$APP"
LIB="$APP/Contents/Resources/lib"

# replace ALL FreeCAD libraries together (headers changed, so mixing old and new is unsafe)
cp build/stage/lib/libFreeCAD*.dylib "$LIB/"
cp build/stage/lib/*.so "$LIB/"

# check each replaced file still finds its neighbours: expect "@loader_path/" among the run paths
otool -l "$LIB/libFreeCADGui.dylib" | grep -A2 LC_RPATH
#   if it is missing: install_name_tool -add_rpath @loader_path/ <file>

# re-sign what changed (ad hoc); the bundle's entitlement allows such libraries to load
codesign --force -s - "$LIB"/libFreeCAD*.dylib "$LIB"/*.so
```

Do not copy `build/stage/Mod` over the bundle's `Mod`: the bundle's Python there carries our
patches 0001 to 0004, AIBridge and AutoCADFeel. Only the binary libraries change with patch 0006.
Things to check after the swap: the install layout really puts module `.so` files in `lib/`
(it does in the bundle), `otool -L` of a replaced library shows the same library names as before,
and `freecadcmd` starts and runs the aibridge test command from PHASE0_BRIEF.md.

The fuller route is the project's own packaging: `cpp/FreeCAD/package/rattler-build`
(`recipe.yaml`, `build.sh`, `osx/create_bundle.sh`) builds the conda package and the .app the same
way the current bundle was made. It is the cleanest result and the slowest (full build plus
bundling).

## Building somewhere other than this laptop

| option | what you get | notes |
|---|---|---|
| Another Apple Silicon Mac (owned or borrowed) | the same commands as above; copy `build/stage/lib` back | simplest; needs about 25 GiB free there |
| GitHub Actions, macOS arm64 runner, on the private Customized-FreeCAD repo | a workflow that checks out FreeCAD 1.1.4, applies the patches, runs `pixi install --frozen` and the build, and uploads the libraries (or a whole .app via rattler-build) as an artifact | macOS minutes on private repos count at a higher rate than Linux; check the account's quota before the first run. Upstream FreeCAD has pixi/rattler workflows to copy from |
| Rented cloud Mac (AWS EC2 Mac, Scaleway, MacStadium) | same as a second Mac | billed by the hour or day; AWS Mac hosts have a 24-hour minimum |
| Linux cloud VM (for example on the existing GCP project) | **not** macOS libraries, but a full compile check plus `ctest` and headless `FreeCADCmd` runs with the same pixi lock (`conda-linux-release` preset) | cheapest way to find out whether patch 0006 compiles and passes the unit tests before spending Mac time; most of the 44 files are platform-independent. The macOS-only parts would stay unchecked |
| This laptop, overnight, plugged in, `-j4` | everything | works, but needs the disk space freed first and runs hot for 2 to 3 hours (estimate) |

Suggested order: Linux VM compile + unit tests first (cheap, tells us if the unbuilt patch is
sound), then one macOS build to get the libraries for the bundle.

## Open points for the owner

1. Where the pixi environment should live: plug in ADATA, or recreate it on the internal disk
   (needs space freed first).
2. Where to build (table above).
3. Whether to keep building against Qt 6.8.3. The macOS accessibility crash (OUR-STAB-06,
   #34140, #34546) is reported gone with Qt 6.11.3, but moving Qt means leaving the locked
   environment and the bundle's library set, so it is a rebuild of the whole bundle, not a
   library swap.
