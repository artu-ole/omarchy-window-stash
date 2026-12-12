pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import qs.Commons

Text {
  required property StashSettingLabel label
  Layout.fillWidth: true
  Layout.minimumWidth: 0
  Layout.bottomMargin: Style.spacing.xs
  visible: label.expanded
  text: label.explanation
  textFormat: Text.PlainText
  wrapMode: Text.Wrap
  color: label.foreground
  opacity: .84
  font.family: Style.font.family
  font.pixelSize: Style.font.bodySmall
}
