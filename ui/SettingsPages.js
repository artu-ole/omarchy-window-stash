.pragma library

// Keep the option models stable when the display mode changes under keyboard focus.
var groups = {
    generalRows: [
        {key: "presentation", label: "Display mode", values: ["dock", "bubbles", "floating", "previews"], labels: ["Static dock", "Floating icons", "Floating dock", "Floating previews"]},
        {key: "scope", label: "Stash visibility", values: ["global", "workspace"], labels: ["Global", "Current workspace"]},
        {key: "grouping", label: "Grouping", values: ["window", "app"], labels: ["One per window", "One per app"]},
        {key: "restoreDestination", label: "Restore windows to", values: ["current", "original"], labels: ["Current workspace", "Original workspace"]}
    ],
    placementRows: [
        {key: "floatingPreviewMonitor", label: "Preview monitor", values: ["focused", "all"], labels: ["Focused monitor", "All monitors"]},
        {key: "dockSide", label: "Dock side", values: ["bottom", "top", "left", "right"], labels: ["Bottom", "Top", "Left", "Right"]},
        {key: "staticDockLock", label: "Dock position", values: ["locked", "unlocked"], labels: ["Locked", "Unlocked"]},
        {key: "floatingDirection", label: "Unfold direction", values: ["vertical", "horizontal"], labels: ["Vertical", "Horizontal"]},
        {key: "floatingPlacement", label: "Placement after dragging", values: ["edges", "free"], labels: ["Snap to edges", "Free placement"]},
        {key: "floatingPreviewSnap", label: "Snap previews", values: ["off", "on"], labels: ["Off", "On"]},
        {key: "floatingPreviewOverlap", label: "Preview overlap", values: ["prevent", "allow"], labels: ["Prevent", "Allow"]},
        {key: "floatingPreviewLock", label: "Preview placement", values: ["unlocked", "locked"], labels: ["Unlocked", "Locked"]},
        {key: "dragMotion", label: "Drag motion", values: ["physics", "direct"], labels: ["Physics", "Direct"]}
    ],
    sizingRows: [
        {key: "floatingPreviewSizing", label: "Resize method", values: ["free", "preset"], labels: ["Resize directly", "Size presets"]},
        {key: "floatingPreviewScale", label: "Preview scale", values: ["50", "75", "100", "125", "150", "175", "200", "250", "300"], labels: ["50%", "75%", "100%", "125%", "150%", "175%", "200%", "250%", "300%"]},
        {key: "floatingPreviewResizeRate", label: "Resize updates", values: ["immediate", "realtime", "balanced", "efficient", "release"], labels: ["Immediate", "Responsive", "Balanced", "Efficient", "On release"]}
    ],
    iconRows: [
        {key: "sizePreset", label: "Icon and dock size", previewLabel: "Folded icon size", values: ["50", "75", "100", "125", "150", "175", "200", "250", "300"], labels: ["50%", "75%", "100% (Default)", "125%", "150%", "175%", "200%", "250%", "300%"]},
        {key: "iconFrame", label: "Icon background and border", previewLabel: "Folded icon background and border", values: ["shown", "hidden"], labels: ["Shown", "Hidden (larger icons)"]},
        {key: "iconShape", label: "Icon shape", previewLabel: "Folded icon shape", values: ["auto", "circle", "square", "rounded", "squircle"], labels: ["Automatic", "Circle", "Square", "Rounded square", "Squircle"]}
    ],
    dockRows: [
        {key: "dockFrame", label: "Dock background and border", values: ["shown", "hidden"], labels: ["Shown", "Hidden"]},
        {key: "dockCorners", label: "Dock corners", values: ["theme", "custom"], labels: ["Follow desktop", "Custom"]}
    ],
    previewChromeRows: [
        {key: "floatingPreviewTitles", label: "Preview title strip", values: ["hidden", "shown"], labels: ["Hidden", "Shown"]},
        {key: "floatingPreviewFrame", label: "Preview background and border", values: ["hidden", "shown"], labels: ["Hidden", "Shown"]}
    ],
    motionRows: [
        {key: "animations", label: "Animations", values: ["full", "reduced", "off"], labels: ["Full", "Reduced", "Off"]},
        {key: "animationSpeed", label: "Animation speed", values: ["slow", "relaxed", "normal", "fast", "ultrafast"], labels: ["Slow (0.5×)", "Relaxed (0.75×)", "Normal", "Fast (1.5×)", "Ultrafast (2.5×)"]},
        {key: "floatingAnimation", label: "Unfold animation", values: ["arc", "glide", "cascade", "spring", "swing", "matryoshka", "matryoshka-hop", "jumping"], labels: ["Arc", "Glide", "Cascade", "Spring", "Swing", "Matryoshka", "Matryoshka hops", "Jumping"]}
    ],
    previewRows: [
        {key: "hoverPreview", label: "Hover preview", values: ["off", "still", "live"], labels: ["Off", "Still image", "Live"]},
        {key: "previewSize", label: "Preview size", values: ["small", "medium", "large"], labels: ["Small", "Medium", "Large"]},
        {key: "previewPlacement", label: "Preview position", values: ["auto", "above", "below", "left", "right"], labels: ["Automatic", "Above", "Below", "Left", "Right"]},
        {key: "previewTitles", label: "Preview titles", values: ["shown", "hidden"], labels: ["Shown", "Hidden"]}
    ],
    floatingUpdateRows: [
        {key: "floatingPreviewUpdate", label: "Window updates", values: ["still", "hover", "adaptive", "live"], labels: ["Snapshot", "Live on hover", "Adaptive", "Always live"]}
    ],
    renderingRows: [
        {key: "livePreviewCompatibility", label: "Rendering support", values: ["standard", "enhanced"], labels: ["Standard", "Enhanced"]}
    ],
    interactionRows: [
        {key: "floatingPreviewInteraction", label: "Interaction mode", values: ["off", "on", "always"], labels: ["Off", "Manual", "Always"]},
        {key: "floatingPreviewActivation", label: "Click on an inactive preview", values: ["explicit", "ignore", "click"], labels: ["Restore window", "Do nothing", "Start interacting"]},
        {key: "floatingPreviewKeyboard", label: "Application input", values: ["mouse", "click"], labels: ["Mouse only", "Mouse and keyboard"]},
        {key: "floatingPreviewKeyboardFocus", label: "Keyboard focus", values: ["click", "hover"], labels: ["On click", "Follow pointer"]},
        {key: "floatingPreviewFocusBadge", label: "Keyboard badge", values: ["off", "on"], labels: ["Off", "On"]},
        {key: "floatingPreviewControls", label: "Window controls", values: ["hover", "always"], labels: ["On hover", "Always shown"]},
        {key: "floatingPreviewInteractionResize", label: "Show resize handles", values: ["off", "on"], labels: ["Off", "On"]},
        {key: "floatingPreviewFullscreen", label: "Fullscreen", values: ["preview", "desktop"], labels: ["Inside preview", "On desktop"]},
        {key: "floatingPreviewInteractionFps", label: "Active frame rate", values: ["monitor", "30", "60", "uncapped"], labels: ["Match monitor", "Up to 30 FPS", "Up to 60 FPS", "Uncapped"]}
    ]
}
