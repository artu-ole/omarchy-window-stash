.pragma library

var descriptions = {
  floatingPreviewMonitor: "Show previews and folded icons on the focused monitor, on all monitors, or on one display. If that display disconnects, previews follow focus until it returns. Workspace filtering still applies.",
  searchShortcut: "Search the whole stash by title or application. Use the arrow keys to select a window and Enter to restore it.",
  presentation: "Static dock puts icons along a screen edge. Floating icons move separately. Floating dock gathers them into a stack that opens on click. Floating previews show the windows themselves as miniatures.",
  scope: "Global shows the whole stash on every workspace. Current workspace shows only windows stashed from the active workspace on that monitor. Restore shortcuts and Close all use the same filter.",
  grouping: "One per window gives each window its own entry. One per app combines windows from the same app. Open the group to choose a window.",
  restoreDestination: "Current workspace brings the window to the workspace you’re using. Original workspace returns it to the workspace it came from.",

  dockSide: "Attach the static dock to the bottom, top, left or right edge. The dock leaves space for the desktop bar.",
  staticDockLock: "Unlocked lets you drag the dock along its edge. Locked holds it in place. Each edge remembers its position on each monitor.",
  floatingDirection: "Vertical unfolds the stack into a column. Horizontal unfolds it into a row. The front icon stays in place.",
  floatingPlacement: "Snap to edges draws a floating item toward a screen edge after a drag. Free placement lets it settle anywhere in the available screen area.",
  floatingPreviewLock: "Unlocked lets you move previews and resize them when direct resizing is enabled. Locked keeps their positions and sizes fixed.",
  floatingPreviewSnap: "Align nearby preview edges and leave an eight-pixel gap when dragging. Resize near another preview to match its width or height. Placement after dragging still controls screen edges.",
  floatingPreviewOverlap: "Prevent keeps previews apart. Allow lets you place them on top of each other. Click the exposed part of a preview to bring it to the front.",

  sizePreset: "Scale the icons and dock from 50% to 300%. At 100% they use their standard size.",
  iconShape: "Automatic uses the desktop’s corners in the static dock and circles for floating icons. Choose Circle or Square for a round or sharp outline. Rounded square curves just the corners. Squircle curves smoothly along the whole outline.",
  iconFrame: "Shown draws a background and border around each icon. Hidden gives the app artwork more room and leaves its own outline visible.",
  iconOpacity: "Set how opaque icons look at rest, from 0% (invisible) to 100% (solid). Hover reveals the icon at full opacity, even at 0%.",
  dockFrame: "Shown draws a border and background behind the icons. Hidden leaves the icons visible on their own.",
  dockCorners: "Follow desktop uses the desktop’s corner radius for the dock. Custom lets you set the radius in pixels.",
  dockCornerRadius: "Set how rounded the dock’s corners look. Choose 0 px for square corners or increase the radius up to 64 px.",
  dockOpacity: "Set the dock background and border from 0% (invisible) to 100% (solid). Hover brings them to full opacity. Icon opacity is set separately.",

  dragMotion: "Physics gives a flick momentum and lets items coast after release. Direct tracks the pointer while you drag and skips the coast.",
  animations: "Full animates movement, unfolding and fades. Reduced keeps short fades and color changes. Off makes transitions immediate.",
  animationSpeed: "Slow plays at half speed, Relaxed at 0.75×, Normal at 1×, Fast at 1.5× and Ultrafast at 2.5×. Hover delays use their own settings.",
  floatingAnimation: "Arc follows a curve. Glide slides the icons out together. Cascade slides them out one after another. Spring overshoots, Swing tilts and Jumping bounces on landing. Matryoshka moves the stack one position at a time, leaving an icon behind at each stop. Choose Matryoshka hops for the same sequence in arcs.",

  hoverPreview: "Off leaves only the icon when you hover. Still image opens a snapshot. Live keeps the thumbnail updating while it’s open.",
  livePreviewCompatibility: "Standard shows the frames the app supplies. If a hidden app stops updating, Enhanced uses the optional Hyprland bridge to keep it rendering while its live preview is visible.",
  previewSize: "Small, Medium and Large give each thumbnail up to 200, 280 or 380 logical pixels of width respectively. The thumbnail scales down to fit the screen.",
  previewPlacement: "Automatic picks a side with room. Above, Below, Left and Right prefer that side of the icon and adjust near screen edges.",
  previewTitles: "Shown adds the window title and a close button to each thumbnail. Hidden shows just the image.",
  previewDelay: "How long the pointer must rest on an icon before its preview opens. Choose 0 ms to open immediately or up to 1,500 ms to avoid opening previews as you pass.",
  previewHideDelay: "How long the preview stays open after the pointer leaves. A longer delay gives you time to move from the icon to its preview. Choose between 0 and 1,000 ms.",

  floatingPreviewSizing: "With Resize directly, drag a side to change proportions or a corner to scale an unlocked preview. Choose Size presets to set one scale for all previews and disable drag resizing.",
  floatingPreviewScale: "Choose a preview width from 50% to 300% of the standard 280 logical pixels. Each preview scales down if needed to fit the screen.",
  floatingPreviewResizeRate: "Immediate sends the latest size without waiting. Responsive, Balanced and Efficient update about every 32, 80 and 200 ms. On release waits until you let go.",
  floatingPreviewUpdate: "Snapshot keeps a still image. Live on hover updates while the pointer is over the preview. Adaptive uses native preview support to pause capture when the app is idle and resume as soon as it draws or you hover. Always live updates whenever the preview is visible. An active interactive preview always updates.",
  floatingPreviewTitles: "Shown adds a title strip with the window name and a close button. Hidden leaves more space for the app.",
  floatingPreviewFrame: "Shown draws a background and border around the miniature. Hidden shows the app content edge to edge.",

  floatingPreviewInteraction: "Off keeps the preview passive. Manual lets you enter it with Interact or Super+left click. Always sends clicks, scrolling and drags straight to the app. Super+scroll zooms the content inside the frame.",
  floatingPreviewActivation: "Restore window brings it back to full size. Do nothing leaves it stashed when you click.",
  floatingPreviewKeyboard: "Mouse only sends clicks, scrolling and drags to the preview. Mouse and keyboard also lets the app receive typing and keyboard shortcuts.",
  floatingPreviewFocusBadge: "Show a small keyboard badge on the preview receiving keyboard input. The focus border remains visible in either mode.",
  floatingPreviewKeyboardFocus: "On click sends keys to the last preview you clicked, even while you scroll another. Follow pointer sends keys to the preview you hover and releases focus when you leave. An accent border marks the keyboard target.",
  floatingPreviewInteractionResize: "On keeps the edge and corner resize handles available while you use the app. Off hides them. Super+right drag can still resize an unlocked preview with direct resizing enabled.",
  floatingPreviewFullscreen: "Inside preview fills the miniature when the app enters fullscreen, useful for videos. On desktop restores the window and makes it fullscreen on the monitor.",
  floatingPreviewInteractionFps: "Match monitor follows the refresh rate of the screen showing the preview. Choose 30 or 60 FPS to limit extra frame requests on fast screens. Uncapped follows compositor frames as they arrive.",
  floatingPreviewControls: "Show the toolbar on hover or keep it visible. Left-drag to move, right-drag to resize, scroll to zoom, or middle-click to fold. The toolbar stays visible during Manual input and on click-through previews.",

  minimizeShortcut: "Stash the focused window. Over a floating preview, this shortcut folds the miniature into an icon.",
  restoreLastShortcut: "Restore the most recently stashed window in the current visibility scope. If it’s folded into an icon, the first press unfolds the preview.",
  restoreOldestShortcut: "Restore the window that has been stashed the longest in the current visibility scope. If it’s folded into an icon, the first press unfolds the preview.",
  floatingPreviewExitShortcut: "Leave a Manual interaction or release keyboard focus from an Always preview while keeping the window stashed. The shortcut is active only during interaction."
}

function text(key, config) {
  var help = descriptions[key] || ""
  var settings = config || {}
  if (settings.presentation === "previews") {
    if (key === "sizePreset")
      return "Scale folded preview icons from 50% to 300%. At 100% they use their standard size. Expanded miniatures use the preview sizing controls."
    if (key === "iconOpacity")
      return "Set idle previews and folded icons from 0% (invisible) to 100% (solid). Hover reveals them at full opacity. An active interactive preview stays opaque."
  }
  if (key === "floatingPreviewActivation" && settings.floatingPreviewInteraction === "on")
    return help + " Start interacting uses the first click to enter the preview and sends subsequent clicks to the app."
  if (["minimizeShortcut", "restoreLastShortcut", "restoreOldestShortcut", "searchShortcut", "floatingPreviewExitShortcut"].indexOf(key) >= 0)
    return help + " Type an unused chord, then press Enter or choose Apply. Use × to disable it or ↺ to restore its default."
  return help
}
