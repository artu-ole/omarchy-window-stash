#!/usr/bin/env python3
"""Exercise settings disclosures with real Qt input in an offscreen shell."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='stash-settings-help-') as directory:
    folder = Path(directory)
    shutil.copytree(ROOT/'ui', folder/'ui')
    for name in ('Commons', 'Ui'):
        (folder/name).symlink_to('/usr/share/omarchy/shell/'+name, target_is_directory=True)
    for name in ('runtime', 'cache', 'config'):
        (folder/name).mkdir(mode=0o700)
    (folder/'shell.qml').write_text('''pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtTest
import Quickshell
import qs.Commons
import "ui"

ShellRoot {
  id: root
  property string helpKey: ""
  property int phase: 0
  Window {
    id: win
    visible: true; width: 560; height: 480
    TestEvent { id: events }
    Item { id: focusStart; activeFocusOnTab: true }
    Flickable {
      id: viewport; anchors.fill: parent; contentHeight: form.implicitHeight; clip: true
      ColumnLayout {
        id: form; width: viewport.width
        GridLayout {
          id: row; Layout.fillWidth: true; Layout.minimumWidth: 0
          columns: width < Style.space(400) ? 1 : 2
          StashSettingLabel {
            id: label; title: "Display mode"; settingKey: "presentation"; config: ({})
            expanded: root.helpKey === settingKey
            onToggle: root.helpKey = expanded ? "" : settingKey
          }
          Rectangle { Layout.preferredHeight: 24; Layout.fillWidth: true }
          StashSettingDescription { id: answer; label: label; Layout.columnSpan: row.columns }
        }
        StashShortcutField {
          id: shortcut
          stash: QtObject {
            property var snapshot: ({settings:{}})
            property bool resetConfirmation: false
            property bool resetBusy: false
            property string lastError: ""
          }
          settingKey: "minimizeShortcut"; label: "Minimize focused window"
          binding: "SUPER + D"; defaultBinding: "SUPER + D"
          openHelpKey: root.helpKey
          onHelpToggled: key => root.helpKey = key
        }
      }
    }
  }
  function check(condition, message) { if (!condition) throw new Error(message) }
  Timer {
    repeat: true; interval: 80; running: true
    onTriggered: try {
      switch (root.phase++) {
      case 0:
        root.check(!answer.visible && !label.button.Accessible.expanded, "Help started open")
        root.check(label.button.activeFocusOnTab && label.button.Accessible.name.includes(label.title), "Help lacks a named tab stop")
        win.requestActivate()
        shortcut.field.text = "CTRL + F12"; shortcut.field.textEdited()
        focusStart.forceActiveFocus(Qt.TabFocusReason)
        break
      case 1:
        root.check(events.keyClick(Qt.Key_Tab, Qt.NoModifier, 0) && label.button.activeFocus, "Tab did not reach help")
        root.check(events.keyClick(Qt.Key_Space, Qt.NoModifier, 0), "Cannot press Space on help")
        break
      case 2:
        root.check(answer.visible && answer.text.length > 0 && label.button.Accessible.expanded, "Space did not open help")
        root.check(label.button.Accessible.description === answer.text, "Assistive technology cannot read the option explanations")
        root.check(Math.abs(answer.width - row.width) < 2, "Help did not span both columns")
        win.width = 320; win.height = 240; Style.fontBaseSize = 18
        break
      case 3:
        root.check(row.columns === 1 && answer.lineCount > 1 && answer.paintedWidth <= answer.width + 1, "Scaled help did not wrap")
        root.check(label.button.x + label.button.width <= label.width + 1, "Help button clipped on a narrow panel")
        viewport.contentY = Math.min(shortcut.y, Math.max(0, viewport.contentHeight - viewport.height))
        break
      case 4:
        root.check(events.mouseClick(shortcut.helpButton, 12, 12, Qt.LeftButton, Qt.NoModifier, 0), "Mouse failed to reach shortcut help")
        break
      case 5:
        root.check(!answer.visible && shortcut.helpDescription.visible && shortcut.helpButton.Accessible.expanded, "Mouse failed to switch help")
        root.check(shortcut.field.text === "CTRL + F12" && shortcut.dirty, "Opening help discarded a shortcut draft")
        root.check(events.keyClick(Qt.Key_Return, Qt.NoModifier, 0), "Cannot press Enter on help")
        break
      default:
        root.check(root.helpKey === "" && !shortcut.helpDescription.visible && !shortcut.helpButton.Accessible.expanded, "Enter did not close help")
        console.log("SETTINGS_HELP_QT_PASS"); Qt.quit()
      }
    } catch (error) { console.error("SETTINGS_HELP_QT_FAIL", error); Qt.exit(1) }
  }
}
''')
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_QPA_PLATFORMTHEME='generic',
               QT_QUICK_CONTROLS_STYLE='Basic', QSG_RHI_BACKEND='software',
               XDG_RUNTIME_DIR=str(folder/'runtime'), XDG_CACHE_HOME=str(folder/'cache'),
               XDG_CONFIG_HOME=str(folder/'config'), DBUS_SESSION_BUS_ADDRESS='unix:path=/dev/null')
    for key in ('WAYLAND_DISPLAY', 'DISPLAY', 'HYPRLAND_INSTANCE_SIGNATURE'):
        env.pop(key, None)
    result = subprocess.run(['qs', '-p', str(folder/'shell.qml')], env=env, capture_output=True, text=True, timeout=10)
    output = result.stdout+result.stderr
    assert result.returncode == 0 and 'SETTINGS_HELP_QT_PASS' in output, output
    assert not any(warning in output for warning in ('Binding loop', 'recursive rearrange', 'TypeError', 'ReferenceError', 'Cannot assign')), output
    print('Settings help accepts keyboard and pointer input, wraps at 320×240 with large text, and preserves shortcut drafts.')
