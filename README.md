# Window Stash

![Window Stash: static dock, floating dock, floating icons and floating previews.](preview.png)

Window minimization for **tiling layouts** in Omarchy/Hyprland. Stash running windows
in a private workspace and restore them to the current or original workspace.
Floating windows retain size and position; scrolling layouts retain window width.

| Mode | Behavior |
|---|---|
| Static dock | Any screen edge, bar clearance and overflow scrolling. Unlock to drag along the edge; lock to retain placement. |
| Floating dock | Draggable stack; one window restores directly, multiple windows unfold into a row or column. |
| Floating icons | Independent icons you can snap to a screen edge or place freely. |
| Floating previews | Resizable miniatures with snapshot/live updates, optional app interaction and fullscreen inside the preview. |

All modes follow Omarchy's theme, support individual windows or app groups, and
show the global stash or only the current workspace's entries. Positions persist
per monitor; static dock placement also persists per edge. An empty stash occupies
no space. The default is a floating dock with edge gravity and hidden backgrounds.
Omarchy's floating workspace mode uses its native dock; individual floating windows
on tiled workspaces remain supported.

| Static dock with grouping and hover previews | Floating previews |
|---|---|
| ![Grouped Ghostty windows and a live Brave hover preview.](docs/media/static-dock.png) | ![Borderless Brave, Ghostty, PDF and Files previews.](docs/media/floating-previews.png) |

## Installation

Works on **Omarchy 4**, including **4.5 and 4.6**. Requires Python 3, Git, Hyprland Lua IPC
(`hyprctl eval`/`repl`) with runtime `hl.bind`/`hl.on`, and the shell modules
`qs.Commons`, `qs.Ui`, `Quickshell.Widgets`, `QtQuick.Effects` and `Quickshell.Wayland`.
Run as your desktop user:

```sh
omarchy plugin add https://github.com/artu-ole/omarchy-window-stash --enable
```

Update:

```sh
omarchy plugin update community.window-stash
```

Remove:

```sh
omarchy plugin remove community.window-stash
```

Setup and cleanup are automatic. Disabling/removing restores owned stashed windows
and releases shortcuts. Updates and shell restarts retain the stash; preferences
and positions survive removal. Occupied shortcuts stay inactive and report a
conflict in Settings without replacing personal bindings.

After an update, Window Stash checks the running settings panel.
If the shell still displays an older version, choose **Reload shell** in the
notification or run `omarchy restart shell` later. Older helper installations
migrate automatically, preserving customized files and backing up legacy integrations.

## Controls

| Input | Action |
|---|---|
| Super+D | Minimize the focused window; over a floating preview, fold it into an icon. |
| Super+Z / Super+Alt+Z | Restore newest / oldest eligible window. Folded previews unfold first. |
| Super+Shift+Z | Search all stashed windows, including windows from other workspaces. |
| Click | Restore a window or expand a group/stack. Floating previews follow their click and interaction settings. |
| Right-click | Window/app menu, Settings, recovery, Restore all and Close all. During interaction, use **Manage**. |
| Middle-click / title × | Close represented stashed windows; title × requires titles enabled. Interactive content receives application input. |
| Drag | Move floating items or an unlocked static dock. Preview sides change proportions; corners scale proportionally; Super+corners reshape freely. |
| Left-drag the preview toolbar | Move an unlocked preview from anywhere on the toolbar, including its buttons. A click still runs the button's action. |
| Right-drag the toolbar | Resize freely. The opposite corner stays fixed and the preview shows its dimensions. |
| Scroll on the toolbar | Zoom the content inside the frame. |
| Middle-click the toolbar | Fold the preview into an icon. |
| Super+left drag preview | Move an unlocked preview in Manual or Always mode. A stationary Super+left click activates a Manual preview. |
| Super+right drag preview | Resize freely from anywhere on the preview, using the starting quadrant as the dragged corner. |
| Super+scroll over preview | Scroll up to enlarge the app content or down to fit more inside the same frame. |
| Scroll / arrows / Enter | Scroll overflowing collections; navigate and select in choosers, unfolded docks and preview groups. |
| Escape / outside click | Dismiss menus and expanded views. During interaction, plain Escape reaches the app. |

Close requests wait for the client; windows with save prompts restore. Unstashed
instances are unaffected. Restoration
preserves floating geometry, fullscreen/pinned state and scrolling width within
the destination's bounds; tiled windows rejoin the layout. Missing monitors fall
back to the current monitor's workspace bank and saved slot. Switcher activation
restores the selected window automatically.

Open Settings or the recovery chooser even with an empty stash:

```sh
omarchy-shell window-stash settings
omarchy-shell window-stash all
```

## Settings

Right-click a stashed item and choose **Settings**. Open a page from the sidebar
or the menu on narrow screens. The **?** beside each setting expands or
collapses an explanation of its options.

| Page | Controls |
|---|---|
| General | Display mode, workspace visibility, grouping, restore destination, Reset positions and Reset to defaults. |
| Layout | Dock position, preview monitor, snapping, drag behavior, preview overlap and resizing. |
| Appearance | Icon size and shape, frames, opacity and animations. |
| Previews | Hover thumbnails, floating preview updates and rendering support. |
| Interaction | App input, focus, controls and fullscreen. Available in **Floating previews** mode. |
| Shortcuts | Minimize, restore newest or oldest, search all stashed windows and release preview focus. |

Settings apply immediately. For shortcuts, press Enter or choose **Apply**.
**Reset positions** clears dock, icon and preview placement on all displays.
It preserves preview sizes, proportions, shortcuts and other settings.
**Restore all** uses your restore destination. Both bulk actions respect workspace
visibility. **Close all** asks for confirmation and excludes newly stashed windows.
**General → Reset to defaults** asks for confirmation and preserves stashed
windows and positions. Preferences live under `community.window-stash` in
`$XDG_CONFIG_HOME/omarchy/shell.json`. The same keys work through shell IPC.

```sh
omarchy-shell window-stash configure presentation floating
omarchy-shell window-stash configure sizePreset 150
```

### Display, layout and appearance

| Key | Default | Options / meaning |
|---|---|---|
| `presentation` | `floating` | `dock` (Static dock), `floating` (Floating dock), `bubbles` (Floating icons), `previews` (Floating previews) |
| `scope` | `global` | `global` shows all entries. `workspace` filters by original workspace, including restore shortcuts and bulk actions |
| `restoreDestination` | `current` | `current`, `original` |
| `grouping` | `window` | `window`, `app`; groups show a count badge |
| `dockSide` | `bottom` | `bottom`, `top`, `left`, `right` |
| `staticDockLock` | `locked` | `locked`, `unlocked`; edge dragging |
| `floatingDirection` | `vertical` | `vertical`, `horizontal`; floating dock |
| `floatingPlacement` | `edges` | `edges`, `free`; floating icons, dock and previews |
| `iconShape` | `auto` | `auto`, `circle`, `square`, `rounded`, `squircle` |
| `sizePreset` | `100` | Percent: 50, 75, 100, 125, 150, 175, 200, 250, 300; bounded by screen area |
| `iconFrame` / `dockFrame` | `hidden` | `shown`, `hidden`; hiding icon frames enlarges artwork |
| `iconOpacity` / `dockOpacity` | `100` | 0–100%; icon/preview opacity and dock background opacity |
| `dockCorners` | `theme` | `theme`, `custom`; independent of icon shape |
| `dockCornerRadius` | `12` | 0–64 px; custom corners, without clipping icons |

Hover restores full opacity and tints icons. Active interactive previews remain
opaque. Zero-opacity elements still accept input.

### Motion

| Key | Default | Options / meaning |
|---|---|---|
| `dragMotion` | `physics` | `physics`: flicks, coasting, collisions and trailing stack icons; `direct` |
| `floatingAnimation` | `arc` | `arc`, `glide`, `cascade`, `spring`, `swing`, `matryoshka`, `matryoshka-hop`, `jumping` |
| `animations` | `full` | `full`, `reduced` (fades/color), `off` |
| `animationSpeed` | `normal` | `slow` 0.5×, `relaxed` 0.75×, `normal` 1×, `fast` 1.5×, `ultrafast` 2.5× |

The floating dock unfolds from its fixed front icon and folds 800 ms after pointer
leave. Outside clicks fold it immediately and reach the underlying window. Speed
controls transitions and stack following; hover delays and coasting are independent.

| Horizontal floating dock | Floating icons with edge gravity |
|---|---|
| ![Floating stack unfolding into a row and folding back.](docs/media/floating-dock.gif) | ![Floating icon snapping back to the edge after dragging.](docs/media/floating-icons-gravity.gif) |

### Floating previews

Previews start borderless and untitled. Sides reshape and reflow the hidden app;
ordinary corners preserve proportions, Super+corners change both dimensions.
Super+right drag anywhere on the preview also resizes freely, keeping the opposite
corner fixed. It works during interaction even with resize handles hidden.
Original restoration geometry stays intact. Position, size and proportions persist
per monitor, separately from icon positions. The window menu offers **Aspect ratio**
presets from portrait to ultrawide and **Reset preview proportions** for the original
ratio. Locked placement or preset sizing disables resizing.

**Super+scroll** changes the hidden app's working size while keeping the preview
in place. Each wheel step changes the scale by a factor of 1.05, subject to the
app's minimum size. Restoring the window returns it to its original desktop size.
Zoom is available in Manual and Always, and on free, unlocked view-only previews.
The percentage shows the original window width divided by the current app width.
The shell remembers this scale for the same window across restores until the
window closes or the shell restarts. **Reset content zoom** returns to the
original width and keeps your chosen frame proportions.

Choose **Make click-through** on a single preview to pass clicks, scrolling and
drops through it. Its toolbar stays visible. Use **Manage → Turn off click-through**
to take input again. Restoring the window also clears this option.

| Key | Default | Options / meaning |
|---|---|---|
| `floatingPreviewMonitor` | `focused` | Follow the focused monitor, use `output:DP-1` (replace DP-1 with a connected output name) to pin previews, or use `all` for one copy per monitor. Offline pins fall back to focus. |
| `floatingPreviewSizing` | `free` | `free`: drag to resize; `preset`: scale dropdown |
| `floatingPreviewScale` | `100` | Same nine percentage presets; 100% is 280 logical px wide, bounded by screen area |
| `floatingPreviewUpdate` | `hover` | `still` for a snapshot, `hover` for live on hover, `adaptive` for automatic idle suspension, `live` for always live |
| `floatingPreviewResizeRate` | `realtime` | `immediate`, `realtime` (Responsive), `balanced`, `efficient`, `release` (On release) |
| `floatingPreviewTitles` / `floatingPreviewFrame` | `hidden` | `hidden`, `shown`; title/close strip and background/border |
| `floatingPreviewLock` | `unlocked` | `unlocked`, `locked`; movement and resizing |
| `floatingPreviewOverlap` | `prevent` | Choose **Allow** under **Layout → Preview overlap** to drag previews over one another. Click an exposed part to bring that preview to the front. |
| `floatingPreviewSnap` | `off` | Enable **Layout → Snap previews** to align neighboring edges, leave an 8 px gap and match nearby widths or heights when resizing. Screen-edge placement is independent. |

**Previews → Window updates → Adaptive** keeps changing windows live and stops
copying a still view after about 0.8 seconds. The first new surface commit,
hover or interaction resumes capture. Adaptive uses native preview support
while visible. Switching modes restores your previous rendering support choice.
If the bridge is unavailable, the preview continues with standard live capture.

**Resize updates** controls how often a reshape drag asks the app to change its
layout. **Immediate** sends the latest size as soon as the controller is free.
**Responsive**, **Balanced** and **Efficient** group moves over roughly 32, 80
and 200 ms respectively. These modes temporarily show live frames during the
drag, then resume the saved capture policy. **On release** waits until you let
go. Every mode sends the final size immediately on release. Super+scroll stays
independent of this setting.

Use **Fold into icon** in the window menu or minimize over the preview. Clicking the
icon or using newest/FIFO unfolds it first; the next action restores the window
without changing stash order. Context-menu and CLI restore skip folding stages.
App covers fold together; expanded thumbnails fold individually. Folded icons
inherit icon appearance and placement settings.

### Preview interaction

With **Floating previews** selected, open **Interaction → Interaction mode**.
Choose **Manual** to enter a window with **Interact** or **Super+left click**.
Choose **Always** to send the first click,
scroll, or drag directly to the app. **Manage** opens window actions and **Restore**
returns the full window. Group covers expand so you can select the exact window.

To prevent accidental restores, set **Click on an inactive preview** to **Do nothing**.
In Manual mode you can also choose **Start interacting**, which consumes the first
click.

![Using, resizing and scrolling a stashed Brave preview; optional interactive resize handles enabled.](docs/media/interactive-preview.gif)

| Key | Default | Options / meaning |
|---|---|---|
| `floatingPreviewInteraction` | `off` | `off`, `on` (Manual), `always` |
| `floatingPreviewActivation` | `explicit` | For a passive preview, `explicit` restores, `ignore` does nothing, and `click` starts Manual interaction. Always sends clicks to the app. |
| `floatingPreviewKeyboard` | `mouse` | `mouse` enables pointer input only. `click` enables mouse and keyboard input. |
| `floatingPreviewFocusBadge` | `off` | Choose `on` to mark the keyboard target with a small keyboard symbol. |
| `floatingPreviewKeyboardFocus` | `click` | In **Always** with **Mouse and keyboard**, choose **On click** or **Follow pointer** to decide which preview receives typing and app shortcuts. |
| `floatingPreviewFullscreen` | `preview` | `preview`: fullscreen inside miniature; `desktop`: restore for fullscreen |
| `floatingPreviewInteractionFps` | `monitor` | `monitor`, `30`, `60`, `uncapped` |
| `floatingPreviewControls` | `hover` | `hover`, `always`; controls appear on hover or stay visible. A Manual session keeps them visible |
| `floatingPreviewInteractionResize` | `off` | `off`, `on`; resize handles during interaction |
| `floatingPreviewExitShortcut` | `CTRL + ALT + Escape` | Session-only exit chord; empty disables; occupied bindings rejected |

An accent-colored edge marks the preview receiving keyboard input. **On click**
keeps typing in that window while you scroll another preview. **Follow pointer**
sends keys to the preview under the pointer and releases focus when you leave.
Hovering and scrolling preserve the stacking order. A held drag stays with its
source through release. The active preview renders live. Idle previews
follow the saved update policy. Selection, clipboard, app shortcuts and browser
tabs work inside the miniature.
With the default fullscreen policy, a video's fullscreen button, F11 or Super+F
fills the miniature; keyboard commands require keyboard focus. Fullscreen remains
after stopping input. For continuous picture-in-picture, choose **Always live**
and **Enhanced** support.

File drag-and-drop works between normal windows and previews, including two
previews. Manual requires activating the preview source. Always lets you drag
directly. Destinations accept drops in either mode. Expand grouped previews to choose a window. Drops briefly refresh
snapshots before restoring the saved update policy. Verified with native Wayland
Flea and Brave; applications decide which files and drop actions they accept.
Restore XWayland windows to receive file drops.

An outside click or the exit shortcut releases app focus. In Manual, **Stop**
also ends the session. In Always, click to interact again. With **Follow pointer**,
leaving and re-entering the preview also resumes keyboard input.
Drag any toolbar button with the left mouse button to move the preview without a
keyboard. You can also use Super+left drag on the preview. Super+right drag
resizes it even with resize handles hidden. Unmodified content drags stay available to the app.
Wayland app menus can flip or slide to fit inside the preview. Menus that still
cannot fit, modal dialogs and external activation/window-management requests
restore the full window. Pointer-locked apps and
input-method popup positioning require restoration. Interaction respects
`no_screen_share`; keyboard input also respects `no_focus`.

### Hover previews

Icon/dock modes support individual thumbnails for grouped windows, with overflow
scrolling. Click restores, middle-click closes and right-click opens the menu.

| Key | Default | Options / meaning |
|---|---|---|
| `hoverPreview` | `off` | `off`, `still`, `live` |
| `livePreviewCompatibility` | `standard` | `standard`: app-supplied frames; `enhanced`: native rendering support |
| `previewSize` | `medium` | `small`, `medium`, `large`: maximum widths 200/280/380 logical px |
| `previewPlacement` | `auto` | `auto`, `above`, `below`, `left`, `right`; adjusts to available space |
| `previewTitles` | `shown` | `shown`, `hidden`; title strips include close buttons |
| `previewDelay` | `400` | 0–1500 ms before opening |
| `previewHideDelay` | `200` | 0–1000 ms pointer-transfer grace |

### Native preview support

Standard frames can freeze when hidden apps stop drawing. Enhanced support keeps
visible live previews updating, including Ghostty/btop. Hover previews need **Live**
and **Enhanced**; floating previews use their own update policy.

Enhanced rendering, custom proportions, Super gestures and interaction use a local
Hyprland bridge, built/loaded automatically as needed. Requires x86-64, a C++26
compiler, `pkg-config` and development headers matching the running compositor.
The bridge cache must belong to your account. If Settings reports an unsafe cache,
choose a private `XDG_CACHE_HOME` and let Window Stash build a fresh copy.
Setup errors appear in Settings; ordinary stashing and Standard previews still work.
The bridge requests up to 15 frames per second for passive Enhanced previews.
During Manual or Always interaction, **Match monitor** uses the refresh rate of the
output showing the preview to fill gaps in capture feedback. **Uncapped** follows
that output’s compositor frames. Both modes let a healthy capture stream supply
its own feedback. **30 FPS** and **60 FPS** limit the bridge’s extra requests.
The visible frame rate also depends on the application, capture and display.
Hidden previews release capture resources; capture pauses on lock/display sleep.
Apps may still throttle their own drawing.

Bridge updates offer **Reload preview support / Later**, preserving windows and the
stash while ending interaction and temporary fullscreen. The earliest experimental
interactive bridge requires one logout/login. Header mismatches require matching
headers; after a compositor upgrade, restart the session to run the matching build.

### Shortcuts

| Key | Default |
|---|---|
| `minimizeShortcut` | `SUPER + D` |
| `restoreLastShortcut` | `SUPER + Z` |
| `restoreOldestShortcut` | `SUPER + ALT + Z` |
| `searchShortcut` | `SUPER + SHIFT + Z` |

Type an unused chord and press Enter to save it. Use **×**
to disable a shortcut or **↺** to reset it. An empty value also disables it.
Duplicate or occupied chords are rejected. Restore actions follow visibility
scope and the configured destination. Updates preserve saved shortcuts, including
disabled ones.

## Development

Shell IPC: `omarchy-shell window-stash` with `settings`, `all`, `minimize`,
`restoreLast`, `restoreOldest`, `configure KEY VALUE`, `status`, `refresh`, `dismiss`.
For controller commands, use `python3 controller/stash.py --help`.
[Service.qml](Service.qml) and [ui/](ui/) provide the frontend; [controller/](controller/)
manages the locked ledger, runtime shortcuts and cleanup. Only owned/tagged windows
on `special:window-stash` are managed. Logout/compositor restart does not preserve
application sessions.

| Local data | Location |
|---|---|
| Settings | `$XDG_CONFIG_HOME/omarchy/shell.json` |
| Session ledger/locks | `$XDG_RUNTIME_DIR/omarchy-window-stash/<compositor signature>/` |
| Positions, preference checkpoint, recovery errors, migration backups | `$XDG_STATE_HOME/omarchy/window-stash/` |
| Native bridge cache | `$XDG_CACHE_HOME/omarchy/window-stash/preview-bridge/` |

Data can include window titles, app IDs, monitor identifiers and geometry. It stays
local, with no telemetry or runtime network requests; preview frames remain in
memory. Keep runtime data and raw recordings out of commits.

```sh
python3 tools/check.py
# Build the optional bridge without loading it:
python3 tools/build-preview-bridge.py --cache-dir /tmp/window-stash-preview-cache
```

Checks require Python, Node.js, `qs`, Qt6 `qmllint`, Omarchy's validator and `jq`;
standalone Lua enables binding/focus tests. Native desktop suites in [tests/](tests/)
also use GTK4 introspection, `wtype`, `notify-send` and `grim`. Run them in an isolated
session. Follow [AGENTS.md](AGENTS.md): notify and wait five seconds before input
or desktop changes, preserve user state, and notify again after cleanup.
Bump [native/version.txt](native/version.txt) when native code changes.

Copyright © 2026 **artu-ole**. [AGPL-3.0-only](LICENSE).
[Third-party notices](THIRD_PARTY_NOTICES.md).

OpenAI Codex assisted extensively with implementation, tests, documentation and
debugging; the header image was AI-generated. The plugin makes no AI service calls
at runtime.
