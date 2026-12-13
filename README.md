# Window Stash

![Window Stash with a static dock, floating dock, floating icons and floating previews.](preview.png)

Window Stash minimizes running windows to a private workspace on Omarchy's
**tiling layouts**. Restore them to the current or original workspace.
Floating windows retain their size and position. Scrolling layouts retain window width.

[Installation](#installation) · [Controls](#controls) · [Settings](#settings) ·
[Floating previews](#floating-previews) · [Native support](#native-preview-support) · [Development](#development)

| Mode | Behavior |
|---|---|
| Static dock | Use any screen edge, with bar clearance and overflow scrolling. Unlock to drag along the edge. |
| Floating dock | Drag the stack. Click to restore a single window or unfold several into a row or column. |
| Floating icons | Independent icons you can snap to a screen edge or place freely. |
| Floating previews | Resize or zoom a window, interact with the app, or fold it into an icon. Choose snapshots, live updates or Adaptive rendering. |

All modes follow Omarchy's theme, support individual windows or app groups, and
show the global stash or only the current workspace's entries. Positions persist
per monitor and, for the static dock, per edge. An empty stash occupies
no space. The default is a floating dock with edge gravity and hidden backgrounds.
Omarchy's floating workspace mode uses its native dock. Individual floating windows
on tiled workspaces work with Window Stash.

| Static dock with grouping and hover previews | Floating previews |
|---|---|
| ![Grouped Ghostty windows and a live Brave hover preview.](docs/media/static-dock.png) | ![Borderless Brave, Ghostty, PDF and Files previews.](docs/media/floating-previews.png) |

## Installation

Works on **Omarchy 4**, including **4.5 and 4.6**. Requires Python 3, Git, Hyprland Lua IPC
(`hyprctl eval`/`repl`) with runtime `hl.bind`/`hl.on`, and the shell modules
`qs.Commons`, `qs.Ui`, `Quickshell.Widgets`, `QtQuick.Effects` and `Quickshell.Wayland`.
The optional [native preview support](#native-preview-support) has additional build
requirements. Install and enable the plugin as your desktop user.

```sh
omarchy plugin add https://github.com/artu-ole/omarchy-window-stash --enable
```

Update an existing installation with the plugin manager.

```sh
omarchy plugin update community.window-stash
```

Use the remove command to uninstall Window Stash.

```sh
omarchy plugin remove community.window-stash
```

Disabling or removing Window Stash restores its stashed windows and releases
shortcuts. Updates and shell restarts retain the stash. Preferences
and positions survive removal. Occupied shortcuts stay inactive and report a
conflict in Settings without replacing personal bindings.

### First use

Press **Super+D** to stash the focused window. Click its icon or press
**Super+Z** to restore it. **Super+Shift+Z** searches titles and app names across
all workspaces. Use the arrow keys to select a result and Enter to restore it.

Right-click a stashed item and choose **Settings**. To try interactive previews,
choose **General → Display mode → Floating previews**, then **Interaction →
Interaction mode → Always**. Input starts in **Mouse only** mode. Enable
**Application input → Mouse and keyboard** to type in a preview.

### Upgrading from 1.39.0

- Floating previews and folded icons now follow the focused monitor by default.
  Choose **Layout → Preview monitor → All monitors** to keep a copy on each display,
  or choose a display by name to pin them. The workspace filter still applies.
- The new search shortcut respects existing bindings. If **Super+Shift+Z** is
  taken, choose another chord under **Shortcuts → Search stashed windows**.
- Interaction, snapping, the keyboard badge and Adaptive rendering are opt-in.
  Existing preferences carry over. Use **General → Reset positions** to clear
  placements independently of your preferences.
- If an old settings panel is still visible, choose **Reload shell** in the
  notification or run `omarchy restart shell`. A separate **Reload preview support**
  prompt updates the native bridge. It ends preview interaction and temporary
  fullscreen while keeping your windows stashed.

Older helper installations migrate automatically, preserving customized files
and backing up legacy integrations.

## Controls

| Input | Action |
|---|---|
| Super+D | Minimize the focused window. With the pointer over a floating preview, fold it into an icon. |
| Super+Z / Super+Alt+Z | Restore newest / oldest eligible window. Folded previews unfold first. |
| Super+Shift+Z | Search all stashed windows, including windows from other workspaces. |
| Click | Restore a window or expand a group/stack. Floating previews follow their click and interaction settings. |
| Right-click | Open window actions, Settings, the stash chooser, Restore all or Close all. During interaction, the app receives right-clicks. Use the toolbar menu in **Always** or stop a **Manual** session first. |
| Middle-click / title × | Close the represented windows. The × appears when titles are enabled. Interactive content receives application input. |
| Drag | Move floating items or an unlocked static dock. Drag a preview side to reshape it, a corner to scale it proportionally, or a corner with Super to reshape it freely. |
| Left-drag the preview toolbar | Move an unlocked preview from anywhere on the toolbar, including its buttons. A click still runs the button's action. |
| Right-drag the toolbar | Resize an unlocked preview with direct resizing enabled. The opposite corner stays fixed and the preview shows its dimensions. |
| Scroll on the toolbar | Zoom the content inside the frame. |
| Middle-click the toolbar | Fold the preview into an icon. |
| Super+left drag preview | Move an unlocked preview in Manual or Always mode. A stationary Super+left click activates a Manual preview. |
| Super+right drag preview | Resize freely from anywhere on the preview, using the starting quadrant as the dragged corner. |
| Super+scroll over preview | Scroll up to enlarge the app content or down to fit more inside the same frame. |
| Ctrl+Alt+Escape | Stop a Manual interaction or release keyboard focus in Always mode. |
| Scroll / arrows / Enter | Scroll overflowing collections and navigate choosers, unfolded docks and preview groups. |
| Escape / outside click | Dismiss menus and expanded views. During interaction, plain Escape reaches the app. |

**Restore all** uses the configured restore destination. Both **Restore all** and
**Close all** respect workspace visibility. Close all asks for confirmation
and excludes windows stashed after the confirmation appeared. Close requests
wait for the app. A save prompt brings the window back. Unstashed instances
are unaffected.

Restoration preserves floating geometry, fullscreen/pinned state and scrolling
width within the destination's bounds. Tiled windows rejoin the layout. Missing monitors fall
back to the current monitor's workspace bank and saved slot. Switcher activation
restores the selected window automatically.

These commands open Settings or the recovery chooser even with an empty stash.

```sh
omarchy-shell window-stash settings
omarchy-shell window-stash all
```

## Settings

Right-click a stashed item and choose **Settings**. Open a page from the sidebar
or the menu on narrow screens. The **?** beside each setting expands or
collapses an explanation of its options.

| [Layout](#floating-previews) with snapping enabled | [Interaction](#preview-interaction) with pointer focus |
|---|---|
| ![Layout settings with previews on the focused monitor and Responsive resize updates.](docs/media/settings-layout.png) | ![Interaction settings with Always mode, Follow pointer and the keyboard badge enabled.](docs/media/settings-interaction.png) |

| Page | Controls |
|---|---|
| General | Display mode, workspace visibility, grouping, restore destination, Reset positions and Reset to defaults. |
| Layout | Dock position, preview monitor, snapping, drag behavior, preview overlap and resizing. |
| Appearance | Icon size and shape, frames, opacity and animations. |
| Previews | Hover thumbnails, floating preview updates and rendering support. |
| Interaction | App input, focus, controls and fullscreen. Available in **Floating previews** mode. |
| Shortcuts | Minimize, restore newest or oldest, search all stashed windows and release preview focus. |

Settings apply immediately. For shortcuts, press Enter or choose **Apply**.
**General → Reset positions** asks before clearing dock, icon and preview placement on all displays.
It preserves preview sizes, proportions, shortcuts and other settings.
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
| `grouping` | `window` | `window`, `app` (groups show a count badge) |
| `dockSide` | `bottom` | `bottom`, `top`, `left`, `right` |
| `staticDockLock` | `locked` | `locked`, `unlocked` (drag along the edge) |
| `floatingDirection` | `vertical` | `vertical`, `horizontal` for the floating dock |
| `floatingPlacement` | `edges` | `edges`, `free` for floating icons, dock and previews |
| `iconShape` | `auto` | `auto`, `circle`, `square`, `rounded`, `squircle` |
| `sizePreset` | `100` | 50, 75, 100, 125, 150, 175, 200, 250 or 300 percent, bounded by screen area |
| `iconFrame` / `dockFrame` | `hidden` | `shown`, `hidden`. Hiding icon frames enlarges artwork |
| `iconOpacity` / `dockOpacity` | `100` | 0–100% for icons and previews / dock background |
| `dockCorners` | `theme` | `theme`, `custom`, independent of icon shape |
| `dockCornerRadius` | `12` | 0–64 px for custom corners, without clipping icons |

Hover restores full opacity and tints icons. Active interactive previews remain
opaque. Zero-opacity elements still accept input.

### Motion

| Key | Default | Options / meaning |
|---|---|---|
| `dragMotion` | `physics` | `physics` (flicks, coasting, collisions and trailing stack icons), `direct` |
| `floatingAnimation` | `arc` | `arc`, `glide`, `cascade`, `spring`, `swing`, `matryoshka`, `matryoshka-hop`, `jumping` |
| `animations` | `full` | `full`, `reduced` (fades/color), `off` |
| `animationSpeed` | `normal` | `slow` 0.5×, `relaxed` 0.75×, `normal` 1×, `fast` 1.5×, `ultrafast` 2.5× |

The floating dock unfolds from its fixed front icon and folds 800 ms after pointer
leave. Outside clicks fold it immediately and reach the underlying window. Speed
controls transitions and stack following. Hover delays and coasting are independent.

| Horizontal floating dock | Floating icons with edge gravity |
|---|---|
| ![Floating stack unfolding into a row and folding back.](docs/media/floating-dock.gif) | ![Floating icon snapping back to the edge after dragging.](docs/media/floating-icons-gravity.gif) |

### Floating previews

Previews start borderless and untitled. **Layout → Preview monitor** controls where
previews and folded icons appear. A pinned display falls back to the focused
monitor while disconnected. Moving focus during a drag keeps the preview on its
original display until release.

**Resize the frame** with the sides or corners. Super+right drag anywhere on the
preview or right-drag the toolbar to reshape it freely, even when interaction
hides the resize handles. The opposite corner stays fixed. **Layout → Resize
method → Resize directly** and **Preview placement → Unlocked** enable these
gestures. Position, size and proportions persist per monitor, separately from
icon positions.

**Change proportions** from the window menu. **Aspect ratio** offers 16:9, 4:3,
1:1, 9:16, 21:9 and 16:10. **Reset preview proportions** restores the original
ratio. Restoring the full window preserves its desktop geometry.

**Zoom the contents** with Super+scroll or the toolbar wheel. The frame stays
fixed while the hidden app changes its working size. Each wheel step changes the
scale by a factor of 1.05, subject to the app's minimum size. Super+scroll works
in Manual and Always, and on free, unlocked view-only previews.
The percentage shows the original window width divided by the current app width.
The shell remembers this scale for the same window across restores until the
window closes or the shell restarts. **Reset content zoom** returns to the
original width and keeps your chosen frame proportions.

Choose **Make click-through** on a single preview to pass clicks, scrolling and
drops to the window underneath. The preview stops accepting keyboard input.
Its toolbar stays visible. Choose **Window actions → Turn off click-through** to
interact again. Restoring the window also clears this option.

| Key | Default | Options / meaning |
|---|---|---|
| `floatingPreviewMonitor` | `focused` | Follow the focused monitor, use `output:DP-1` (replace DP-1 with a connected output name) to pin previews, or use `all` for one copy per monitor. Offline pins fall back to focus. |
| `floatingPreviewSizing` | `free` | `free` for direct resizing, `preset` for the size dropdown |
| `floatingPreviewScale` | `100` | Same nine percentages as `sizePreset`. At 100% a preview is 280 logical px wide, bounded by screen area |
| `floatingPreviewUpdate` | `hover` | `still` for a snapshot, `hover` for live on hover, `adaptive` for automatic idle suspension, `live` for always live |
| `floatingPreviewResizeRate` | `realtime` | `immediate`, `realtime` (Responsive), `balanced`, `efficient`, `release` (On release) |
| `floatingPreviewTitles` / `floatingPreviewFrame` | `hidden` | `hidden`, `shown` for the title and close button / background and border |
| `floatingPreviewLock` | `unlocked` | `unlocked`, `locked` for movement and resizing |
| `floatingPreviewOverlap` | `prevent` | Set **Layout → Preview overlap** to `allow` to drag previews over one another. Click an exposed part to bring that preview to the front. |
| `floatingPreviewSnap` | `off` | Turn **Layout → Snap previews** `on` to align neighboring edges, leave an 8 px gap and match nearby widths or heights when resizing. Screen-edge placement is independent. |

**Previews → Window updates → Adaptive** keeps changing windows live and stops
copying a still view after about 0.8 seconds. The first new surface commit,
hover or interaction resumes capture. Adaptive uses native preview support
while visible. Switching modes restores your previous rendering support choice.
If the bridge is unavailable, the preview continues with standard live capture.

**Layout → Resize updates** controls how often a reshape drag asks the app to change its
layout. **Immediate** sends the latest size as soon as the controller is free.
**Responsive**, **Balanced** and **Efficient** group moves over roughly 32, 80
and 200 ms respectively. These modes temporarily show live frames during the
drag, then resume the saved capture policy. **On release** waits until you let
go. Every mode sends the final size immediately on release. Both toolbar scrolling
and Super+scroll send zoom requests immediately, regardless of this setting.

Use **Fold into icon** in the window menu, middle-click the toolbar or press
the minimize shortcut over the preview. Choose **Show preview** to unfold it.
Clicking the icon or using a newest/oldest shortcut also unfolds it first.
The next restore shortcut brings the window back. Folding preserves stash order.
The menu's restore actions and direct CLI restore skip the intermediate step.
App groups fold together. Expanded thumbnails fold individually.

### Preview interaction

With **Floating previews** selected, open **Interaction → Interaction mode**.
Choose **Manual** to enter a window with **Interact** or **Super+left click**.
Choose **Always** to send the first click, scroll or drag directly to the app.
Expand an app group to select a specific window.

Hover over an interactive preview to reveal its **toolbar**. In Always mode the
toolbar sits flush against the preview when space permits. You have 350 ms to
return if the pointer slips off both. Choose **Interaction → Window controls →
Always shown** to keep it visible. **Previews → Preview hide delay (ms)** applies
only to thumbnails opened from icons and docks.

| Button | Action |
|---|---|
| Interact / Stop (triangle / square) | Start or end a Manual session. |
| Restore window (diagonal arrow) | Bring the full window back to the desktop. |
| Window actions (three lines) | Open the window menu and Settings. In an active Manual session this becomes a move symbol. Click it to stop interacting. |

You can [drag, scroll or middle-click](#controls) anywhere on the toolbar,
including on a button. Ordinary drags inside an interactive preview go to the app.

To prevent accidental restores, set **Click on an inactive preview** to **Do nothing**.
In Manual mode you can also choose **Start interacting**, which consumes the first
click.

![Using, resizing and scrolling a stashed Brave preview with optional resize handles enabled.](docs/media/interactive-preview.gif)

| Key | Default | Options / meaning |
|---|---|---|
| `floatingPreviewInteraction` | `off` | `off`, `on` (Manual), `always` |
| `floatingPreviewActivation` | `explicit` | For a passive preview, `explicit` restores, `ignore` does nothing, and `click` starts Manual interaction. Always sends clicks to the app. |
| `floatingPreviewKeyboard` | `mouse` | `mouse` enables pointer input only. `click` enables mouse and keyboard input. |
| `floatingPreviewFocusBadge` | `off` | Choose `on` to mark the keyboard target with a small keyboard symbol. |
| `floatingPreviewKeyboardFocus` | `click` | In **Always** with **Mouse and keyboard**, choose `click` (**On click**) or `hover` (**Follow pointer**) to decide which preview receives typing and app shortcuts. |
| `floatingPreviewFullscreen` | `preview` | `preview` keeps fullscreen inside the preview. `desktop` restores the window for fullscreen |
| `floatingPreviewInteractionFps` | `monitor` | `monitor`, `30`, `60`, `uncapped` |
| `floatingPreviewControls` | `hover` | `hover`, `always`. A Manual session keeps the controls visible |
| `floatingPreviewInteractionResize` | `off` | `off`, `on` for resize handles during interaction |
| `floatingPreviewExitShortcut` | `CTRL + ALT + Escape` | Active during interaction. Leave empty to disable it. Occupied bindings are rejected |

An accent-colored edge marks the preview receiving keyboard input. To add a
keyboard symbol, select **Interaction → Application input → Mouse and keyboard**
and turn on **Keyboard badge**. **On click**
keeps typing in that window while you scroll another preview. **Follow pointer**
sends keys to the preview under the pointer and releases focus when you leave.
Hovering and scrolling preserve the stacking order. A held drag stays with its
source through release. The active preview renders live. Idle previews
follow the saved update policy. Selection, clipboard, app shortcuts and browser
tabs work inside the miniature.

With the default fullscreen policy, a video's fullscreen button, F11 or Super+F
fills the miniature. Keyboard commands require keyboard focus. Fullscreen remains
after stopping input. For continuous picture-in-picture, choose **Always live**
and **Enhanced** support.

File drag-and-drop works between normal windows and previews, including two
previews. Manual requires activating the preview source. Always lets you drag
directly. Destinations accept drops in either mode. Expand grouped previews to
choose a window. Drops briefly refresh snapshots before restoring the saved
update policy. File drops have been tested with native Wayland Flea and Brave.
Applications decide which files and drop actions they accept.
Restore XWayland windows to receive file drops.

An outside click or the exit shortcut releases app focus. In Manual, **Stop**
also ends the session. In Always, click to interact again. With **Follow pointer**,
leaving and re-entering the preview also resumes keyboard input.

Wayland app menus can flip or slide to fit inside the preview. Menus that still
cannot fit, modal dialogs and external activation/window-management requests
restore the full window. Pointer-locked apps and input-method popup positioning
require restoration. Interaction respects `no_screen_share`. Keyboard input also
respects `no_focus`.

### Hover previews

Icon/dock modes support individual thumbnails for grouped windows, with overflow
scrolling. Click restores, middle-click closes and right-click opens the menu.

| Key | Default | Options / meaning |
|---|---|---|
| `hoverPreview` | `off` | `off`, `still`, `live` |
| `livePreviewCompatibility` | `standard` | `standard` for app-supplied frames, `enhanced` for native rendering support |
| `previewSize` | `medium` | `small`, `medium`, `large` with maximum widths of 200, 280 and 380 logical px |
| `previewPlacement` | `auto` | `auto`, `above`, `below`, `left`, `right`. Placement adjusts to available space |
| `previewTitles` | `shown` | `shown`, `hidden`. Title strips include close buttons |
| `previewDelay` | `400` | 0–1500 ms before opening |
| `previewHideDelay` | `200` | 0–1000 ms pointer-transfer grace |

### Native preview support

Standard capture uses the frames an app supplies. If a hidden app stops drawing,
choose **Previews → Rendering support → Enhanced**. For dock and icon thumbnails,
select **Hover preview → Live** first. Floating previews use **Window updates**.
**Adaptive** manages rendering support automatically and hides the separate
selector while active.

Enhanced and Adaptive rendering, custom proportions, zoom, Super gestures and
interaction use a local Hyprland bridge. Window Stash builds the shared library
from the [bundled source](native/preview.cpp) and loads it into the running
compositor as needed. This requires x86-64, Python 3.11+, a C++26 compiler, `pkg-config` and
development headers matching the running compositor.

The bridge cache must belong to your account. Window Stash checks ownership,
permissions, build metadata and the binary's SHA-256 digest before reuse.
If Settings reports an unsafe cache, choose a private `XDG_CACHE_HOME` and let
Window Stash build a fresh copy. Setup errors appear in Settings. Ordinary
stashing and Standard previews still work.

The bridge requests up to 15 frames per second for passive Enhanced previews.
During Manual or Always interaction, **Match monitor** uses the refresh rate of the
output showing the preview to fill gaps in capture feedback. **Uncapped** follows
that output’s compositor frames. Both modes let a healthy capture stream supply
its own feedback. **30 FPS** and **60 FPS** limit the bridge’s extra requests.
The visible frame rate also depends on the application, capture and display.
Hidden previews release capture resources. Capture pauses on lock or display sleep.
Apps may still throttle their own drawing.

Choose **Reload preview support** when prompted, or choose **Later** and return to
Settings when ready. The earliest experimental interactive bridge requires one
logout/login. After a compositor upgrade, restart the session to run the build
that matches the installed headers.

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

Run `omarchy-shell window-stash` with one of these methods.

| Methods | Purpose |
|---|---|
| `settings`, `all`, `dismiss` | Open Settings, search the entire stash or dismiss open views. |
| `minimize`, `minimizeAt X Y` | Fold the preview under the pointer or at the supplied screen coordinates. Otherwise minimize the focused window. |
| `restoreLast`, `restoreOldest` | Unfold or restore the newest or oldest eligible window. |
| `configure KEY VALUE`, `status`, `refresh` | Change a setting, inspect the running service or refresh the snapshot. |
| `checkPreviewSupport`, `reloadPreviewSupport`, `deferPreviewSupport` | Check the native bridge, reload an available update or defer the prompt. |

Run `./window-stash --help` for controller commands. For example,
`./window-stash search` opens the same chooser as Super+Shift+Z.
[Service.qml](Service.qml) and [ui/](ui/) provide the frontend. The
[controller](controller/) manages the locked ledger, runtime shortcuts and
cleanup. It manages only windows tagged by Window Stash on `special:window-stash`.
Logging out or restarting the compositor ends application sessions.

| Local data | Location |
|---|---|
| Settings | `$XDG_CONFIG_HOME/omarchy/shell.json` |
| Session ledger/locks | `$XDG_RUNTIME_DIR/omarchy-window-stash/<compositor signature>/` |
| Positions, preference checkpoint, recovery errors, migration backups | `$XDG_STATE_HOME/omarchy/window-stash/` |
| Native bridge cache | `$XDG_CACHE_HOME/omarchy/window-stash/preview-bridge/` |

Data can include window titles, app IDs, monitor identifiers and geometry. It stays
local. Preview frames remain in memory. The plugin sends no telemetry and makes
no network requests at runtime. Keep runtime data and raw recordings out of commits.

Run the project checks from the repository root.

```sh
python3 tools/check.py
```

To compile the optional bridge against the installed headers without loading it,
use a private build directory.

```sh
build_dir=$(mktemp -d) && python3 tools/build-preview-bridge.py --cache-dir "$build_dir"
```

Checks require Python, Node.js, `qs`, Qt6 `qmllint`, Omarchy's validator and `jq`.
Standalone Lua enables binding and focus tests. A C++ compiler with sanitizers
enables native regression tests. Desktop suites in [tests/](tests/) also use GTK4
introspection, `wtype`, `notify-send` and `grim`. Run them in an isolated session.
Follow [AGENTS.md](AGENTS.md) by notifying the user and waiting five seconds before
input or desktop changes. Preserve user state and notify again after cleanup.
Bump [native/version.txt](native/version.txt) when native code changes.

Copyright © 2026 **artu-ole**. [AGPL-3.0-only](LICENSE).
[Third-party notices](THIRD_PARTY_NOTICES.md).

OpenAI Codex assisted extensively with implementation, tests, documentation and
debugging. The header image was AI-generated. The plugin makes no AI service calls
at runtime.
