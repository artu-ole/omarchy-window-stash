"""Check the running settings panel after Omarchy reloads a plugin checkout."""
import json
import subprocess
import time


EXPECTED_CHOICES = {
    "presentation": [["dock", "Static dock"], ["bubbles", "Floating icons"], ["floating", "Floating dock"], ["previews", "Floating previews"]],
    "floatingPreviewInteraction": [["off", "Off"], ["on", "Manual"], ["always", "Always"]],
    "floatingPreviewKeyboardFocus": [["click", "On click"], ["hover", "Follow pointer"]],
    "floatingPreviewUpdate": [["still", "Snapshot"], ["hover", "Live on hover"], ["adaptive", "Adaptive"], ["live", "Always live"]],
    "floatingPreviewOverlap": [["prevent", "Prevent"], ["allow", "Allow"]],
}


def ui_state(owner):
    try:
        result = subprocess.run(["omarchy-shell", "window-stash", "status"], capture_output=True,
                                text=True, timeout=4, check=True)
        status = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return "waiting"
    if not isinstance(status, dict):
        return "waiting"
    life = status.get("lifecycle") or {}
    surfaces = status.get("surfaces") or []
    if life.get("owner") != owner or not life.get("ready") or not surfaces:
        return "waiting"
    # A closed settings panel omits its hit rectangles. Its popup models
    # remain available for the startup check.
    choices = status.get("settingsUi")
    if not (choices and all(choices)) and not all(surface.get("settingControls") for surface in surfaces):
        return "waiting"
    # Older services have no settingsUi field. Checking the actual popup models
    # also catches a fresh service with one or more cached StashSurface objects.
    return "current" if choices == [EXPECTED_CHOICES] * len(surfaces) else "stale"


def check_on_start(owner):
    stale = False
    for _ in range(20):
        state = ui_state(owner)
        if state == "current":
            return
        if state == "stale" and stale:
            break
        stale = state == "stale"
        time.sleep(1)
    else:
        return
    try:
        choice = subprocess.run(["notify-send", "--app-name=Window Stash", "--wait", "--expire-time=30000",
                                 "--action=reload=Reload shell", "--action=later=Later",
                                 "Window Stash settings need a shell reload",
                                 "Omarchy is displaying an older settings panel. Reload the shell to use the updated controls."],
                                capture_output=True, text=True, timeout=35, check=True)
        if choice.stdout.strip() == "reload" and ui_state(owner) == "stale":
            # The accepting shell and its plugin processes end during the reload.
            subprocess.Popen(["omarchy", "restart", "shell"], start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass
