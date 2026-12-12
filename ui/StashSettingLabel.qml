pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui as Ui
import "SettingHelp.js" as SettingHelp

Item {
  id: label
  required property string title
  required property string settingKey
  required property var config
  required property bool expanded
  property color foreground: Commons.Color.popups.text
  readonly property alias button: helpButton
  readonly property string explanation: expanded ? SettingHelp.text(settingKey, config) : ""
  signal toggle()

  Layout.fillWidth: true
  Layout.minimumWidth: 0
  implicitWidth: titleText.implicitWidth + Style.spacing.xxs + helpButton.implicitWidth
  implicitHeight: Math.max(titleText.implicitHeight, helpButton.implicitHeight)
  Text {
    id: titleText
    anchors.left: parent.left
    anchors.verticalCenter: parent.verticalCenter
    width: Math.min(implicitWidth, Math.max(0, label.width - helpButton.width - Style.spacing.xxs))
    text: label.title
    textFormat: Text.PlainText
    wrapMode: Text.Wrap
    color: label.foreground
    font.family: Style.font.family
    font.pixelSize: Style.font.body
  }
  Ui.PanelActionButton {
    id: helpButton
    anchors.left: titleText.right
    anchors.leftMargin: Style.spacing.xxs
    anchors.verticalCenter: parent.verticalCenter
    iconText: "?"
    fontSize: Style.font.bodySmall
    size: Style.space(24)
    focusable: true
    foreground: label.expanded ? Commons.Color.accent : label.foreground
    hoverColor: Commons.Color.accent
    opacity: label.expanded || activeFocus || mouseHover.hovered ? 1 : .72
    tooltipText: label.expanded ? "" : "Show help"
    Accessible.role: Accessible.Button
    Accessible.name: "Help for " + label.title
    Accessible.description: label.explanation
    Accessible.expandable: true
    Accessible.expanded: label.expanded
    Accessible.onPressAction: clicked()
    onClicked: label.toggle()
    HoverHandler { id: mouseHover }
  }
}
