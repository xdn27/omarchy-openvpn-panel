import QtQuick
import Quickshell
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// The flows in a small window that stays on screen, like a video's picture-in-picture.
FloatingWindow {
  id: root

  property var service: null
  signal closeRequested()

  // Omarchy floats and pins every window with exactly this title, on all workspaces. Not to be translated.
  title: "Picture-in-Picture"
  color: Commons.Color.popups.background
  implicitWidth: 600
  implicitHeight: 338
  minimumSize: Qt.size(320, 180)
  onClosed: closeRequested()

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  Item {
    anchors.fill: parent
    HoverHandler { id: pointer }
    DragHandler {
      target: null
      onActiveChanged: if (active) root.startSystemMove()
    }

    // Drawn at one size and scaled, so resizing the window works as it does for a video.
    Item {
      id: canvas
      width: Style.space(640)
      height: Style.space(360)
      anchors.centerIn: parent
      scale: Math.min(parent.width / width, parent.height / height)

      Text {
        id: heading
        x: Style.space(14)
        y: Style.space(8)
        width: parent.width - 2 * x - close.width
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: Commons.Color.popups.text
        opacity: 0.7
        font.family: Style.font.family
        font.pixelSize: Style.font.caption
        text: {
          var used = root.service ? root.service.profiles.filter(function(profile) { return profile.state === "connected" }) : []
          return used.length > 0 ? used.map(function(profile) { return profile.name }).join(", ") + " · " + strings.t("state.connected")
            : strings.t("state." + (root.service ? root.service.overall : "disconnected"))
        }
      }
      PanelActionButton {
        id: close
        anchors.right: parent.right
        anchors.rightMargin: Style.space(8)
        y: Style.space(4)
        iconText: "󰅖"
        foreground: Commons.Color.popups.text
        fontSize: Style.font.body
        opacity: pointer.hovered ? 1 : 0
        onClicked: root.closeRequested()
      }
      FlowView {
        x: Style.space(14)
        width: parent.width - 2 * x
        anchors.verticalCenter: parent.verticalCenter
        anchors.verticalCenterOffset: Style.space(12)
        compact: true
        service: root.service
        active: root.visible
      }
    }
  }

  // The picture-in-picture rule takes the window's own border away; this is the one panels have.
  BorderSurface {
    anchors.fill: parent
    color: "transparent"
    radius: Style.cornerRadius
    borderSpec: Border.surfaceSpec("popups", "border", Commons.Color.popups.border, Math.max(1, Style.space(2)))
  }
}
