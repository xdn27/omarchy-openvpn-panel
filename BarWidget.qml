import QtQuick
import QtQuick.Controls
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "ServiceLink.js" as ServiceLink

Panel {
  id: root
  moduleName: "xdn27.openvpn-panel"
  ipcTarget: "xdn27.openvpn-panel"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  property var service: null
  // The file chooser and the password dialog cover the panel, so it leaves and comes back.
  property bool comingBack: false
  readonly property string overall: service ? service.overall : "disconnected"
  readonly property bool alert: service !== null && service.error !== "" && overall === "disconnected"

  function follow(next) { root.service = next }
  function comeBack() {
    if (!comingBack) return
    comingBack = false
    open()
  }

  // Straight to the flows, or away when they are already showing.
  function toggleFlows() {
    if (opened && card.page === "flows") { close(); return }
    if (!opened) open()
    card.openFlows()
  }

  onOpenedChanged: {
    if (!service) return
    if (opened) service.cardOpened()
    else service.cardClosed()
  }
  Component.onCompleted: ServiceLink.subscribe(follow)
  Component.onDestruction: {
    ServiceLink.unsubscribe(follow)
    if (opened && service) service.cardClosed()
  }

  Connections {
    target: root.service
    function onDone(action) { root.comeBack() }
    function onErrorChanged() { if (root.service.error !== "") root.comeBack() }
  }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: root.alert ? "󰻌" : (root.overall === "connected" ? "󰦝" : (root.overall === "connecting" ? "󱆣" : "󰦜"))
    active: root.alert
    dimmed: root.overall !== "connected" && !root.alert
    tooltipText: strings.t("tooltip").arg(strings.t(root.alert ? "state.failed" : "state." + root.overall))
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) root.toggleFlows()
      else root.toggle()
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: card
    contentWidth: panel.fittedContentWidth(Style.space(card.page === "flows" ? 700 : 400))
    contentHeight: panel.fittedContentHeight(card.implicitHeight)
    onVisibleChanged: if (!visible) card.reset()

    Flickable {
      anchors.fill: parent
      contentHeight: card.implicitHeight
      clip: true
      boundsBehavior: Flickable.StopAtBounds
      interactive: contentHeight > height
      ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

      Card {
        id: card
        width: parent.width
        height: implicitHeight
        service: root.service
        onCloseRequested: root.close()
        onLeaveRequested: { root.comingBack = true; root.close() }
      }
    }
  }
}
