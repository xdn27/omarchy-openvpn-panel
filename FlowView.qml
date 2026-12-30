import QtQuick
import QtQuick.Shapes
import Quickshell
import qs.Commons
import qs.Commons as Commons
import "Flows.js" as Flows

// Apps on the left, the two paths in the middle, destinations on the right, and dots that move with the data.
Item {
  id: root

  property var service: null
  // Sampling runs only while this is on screen.
  property bool active: false
  // For the small window: fewer rows, no headings, and half the frames.
  property bool compact: false
  property var watched: null
  property var graph: Flows.empty()
  readonly property bool failed: service !== null && service.flows !== null && service.flows.ok !== true
  readonly property bool tunnel: (service !== null && service.profiles.some(function(profile) { return profile.state === "connected" }))
    || graph.flows.some(function(flow) { return flow.path === "vpn" && !flow.ended })
  readonly property bool moving: active && !Style.reduceMotion && Flows.busy(graph)
  property color foreground: Commons.Color.popups.text

  // The pointer decides; without one, the keyboard.
  property string hovered: ""
  property string focused: ""
  readonly property string chosen: hovered !== "" ? hovered : focused
  readonly property var lit: Flows.lit(graph, chosen)

  readonly property int rowHeight: Style.space(38)
  readonly property int side: Math.round(width * 0.29)
  readonly property int middle: Style.space(120)
  readonly property int rows: Math.max(4, graph.apps.length, graph.dests.length)
  readonly property int glide: Style.duration(250)

  implicitHeight: column.implicitHeight

  function follow() {
    var next = active ? service : null
    if (watched === next) return
    if (watched) watched.watchFlows(false)
    watched = next
    graph = Flows.empty()
    if (watched) watched.watchFlows(true)
  }
  function advance(seconds) {
    for (var i = 0; i < wires.count; i++) {
      var wire = wires.itemAt(i)
      if (wire) wire.advance(Math.min(0.1, seconds))
    }
  }

  onActiveChanged: follow()
  onServiceChanged: follow()
  Component.onCompleted: follow()
  Component.onDestruction: if (watched) watched.watchFlows(false)

  Connections {
    target: root.watched
    function onFlowsChanged() {
      if (root.watched.flows) root.graph = Flows.build(root.watched.flows, Flows.listedNames(root.watched.profiles), root.graph,
        root.compact ? { apps: 5, dests: 6 } : null, Date.now())
    }
  }

  function ids(nodes) { return nodes.map(function(node) { return node.id }) }
  function rowOf(nodes, id) { return nodes.findIndex(function(node) { return node.id === id }) }
  // Each column is centred on the same line.
  function yOf(id) {
    var middleLine = rows * rowHeight / 2
    if (id.indexOf("p:") === 0) return middleLine + (id === "p:vpn" ? -1 : 1) * rows * rowHeight / 4
    var nodes = id.charAt(0) === "a" ? graph.apps : graph.dests
    return middleLine + (Math.max(0, rowOf(nodes, id)) + 0.5 - nodes.length / 2) * rowHeight
  }
  // What just ended stays for a moment, faint.
  function fade(info, base) { return info && info.ended ? 0.45 : base }
  function shade(id, base) { return lit === null ? base : (lit[id] ? 1 : 0.12) }
  function rateText(bytes) {
    var parts = Flows.rate(bytes)
    return Commons.I18n.formatNumber(parts.value, parts.decimals) + " " + parts.unit
  }
  function nameOf(node) {
    if (!node) return ""
    if (node.path && node.id.charAt(0) === "p") return strings.t("flows." + node.path)
    if (node.count > 0) return strings.tn("flows.others", node.count).arg(Commons.I18n.formatNumber(node.count))
    return node.label !== "" ? node.label : strings.t("flows.system")
  }
  function details(node) {
    var parts = [nameOf(node)]
    if (node.address && node.address !== node.label) parts.push(node.address)
    if (node.ports && node.ports.length > 0) parts.push(node.ports.slice(0, 3).join(", "))
    if (node.id.charAt(0) === "d") parts.push(strings.t("flows." + node.path))
    parts.push(node.ended ? strings.t("flows.ended") : node.measured ? "↑ " + rateText(node.up) + "  ↓ " + rateText(node.down) : strings.t("flows.unknown"))
    return parts.join(" · ")
  }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  component Label: Text {
    textFormat: Text.PlainText
    color: root.foreground
    font.family: Style.font.family
    font.pixelSize: Style.font.body
    elide: Text.ElideRight
  }

  component Heading: Label { font.pixelSize: Style.font.caption; font.bold: true; opacity: 0.6 }

  component Node: Item {
    id: node
    required property string modelData
    property var nodes: []
    property bool leading: false
    readonly property var info: Flows.byId(nodes, modelData)
    readonly property color tint: info && info.path === "vpn" || info && info.vpn ? Commons.Color.accent : root.foreground

    width: root.side
    height: root.rowHeight
    x: leading ? 0 : root.width - width
    y: root.yOf(modelData) - height / 2
    opacity: root.shade(modelData, root.fade(info, 1))
    activeFocusOnTab: true
    onActiveFocusChanged: {
      if (activeFocus) root.focused = modelData
      else if (root.focused === modelData) root.focused = ""
    }
    Component.onDestruction: {
      if (root.hovered === modelData) root.hovered = ""
      if (root.focused === modelData) root.focused = ""
    }
    Behavior on y { NumberAnimation { duration: root.glide; easing.type: Easing.OutCubic } }
    Behavior on opacity { NumberAnimation { duration: Style.duration(120) } }

    Rectangle {
      id: dot
      width: Style.space(10)
      height: width
      radius: width / 2
      x: node.leading ? node.width - width : 0
      anchors.verticalCenter: parent.verticalCenter
      color: node.tint
      border.width: node.activeFocus ? 2 : 0
      border.color: root.foreground
    }
    Column {
      x: node.leading ? 0 : dot.width + Style.space(8)
      width: node.width - dot.width - Style.space(8)
      anchors.verticalCenter: parent.verticalCenter
      Label {
        width: parent.width
        horizontalAlignment: node.leading ? Text.AlignRight : Text.AlignLeft
        // The end of a host name says whose it is.
        elide: node.leading ? Text.ElideRight : Text.ElideMiddle
        text: root.nameOf(node.info)
      }
      Label {
        width: parent.width
        visible: node.info !== null && (node.info.ended || node.info.up + node.info.down > 0)
        horizontalAlignment: node.leading ? Text.AlignRight : Text.AlignLeft
        font.pixelSize: Style.font.caption
        opacity: 0.7
        text: !visible ? "" : node.info.ended ? strings.t("flows.ended") : "↑ " + root.rateText(node.info.up) + "  ↓ " + root.rateText(node.info.down)
      }
    }
    HoverHandler {
      onHoveredChanged: {
        if (hovered) root.hovered = node.modelData
        else if (root.hovered === node.modelData) root.hovered = ""
      }
    }
  }

  // Upload runs along the upper edge to the right, download along the lower edge to the left.
  component Spark: Rectangle {
    id: spark
    required property Item wire
    property real phase: 0
    property bool back: false
    readonly property real t: back ? 1 - phase : phase
    width: Style.space(5)
    height: width
    radius: width / 2
    color: spark.wire.tint
    opacity: Math.min(1, 8 * Math.min(t, 1 - t))
    x: {
      var s = 1 - t, mid = (spark.wire.x1 + spark.wire.x2) / 2
      return s * s * s * spark.wire.x1 + 3 * s * t * mid + t * t * t * spark.wire.x2 - width / 2
    }
    y: spark.wire.y1 + (spark.wire.y2 - spark.wire.y1) * t * t * (3 - 2 * t) - height / 2 + (back ? 1 : -1) * Style.space(3)
  }
  component Wire: Item {
    id: wireItem
    required property string modelData
    readonly property var info: Flows.byId(root.graph.links, modelData)
    readonly property string from: modelData.split(">")[0]
    readonly property string to: modelData.split(">")[1]
    readonly property bool first: to.indexOf("p:") === 0
    readonly property bool vpn: (first ? to : from).indexOf("vpn") !== -1
    readonly property real up: info ? Flows.level(info.up) : 0
    readonly property real down: info ? Flows.level(info.down) : 0
    readonly property color tint: vpn ? Commons.Color.accent : root.foreground
    readonly property real x1: first ? root.side - Style.space(4) : (root.width + root.middle) / 2
    readonly property real x2: first ? (root.width - root.middle) / 2 : root.width - root.side + Style.space(4)
    property real y1: root.yOf(from)
    property real y2: root.yOf(to)
    property real upPhase: 0.2
    property real downPhase: 0.6

    anchors.fill: parent
    opacity: root.shade(modelData, root.fade(info, vpn ? 1 : 0.7))
    Behavior on y1 { NumberAnimation { duration: root.glide; easing.type: Easing.OutCubic } }
    Behavior on y2 { NumberAnimation { duration: root.glide; easing.type: Easing.OutCubic } }
    Behavior on opacity { NumberAnimation { duration: Style.duration(120) } }

    function advance(seconds) {
      if (up > 0) upPhase = (upPhase + seconds * (0.2 + up)) % 1
      if (down > 0) downPhase = (downPhase + seconds * (0.2 + down)) % 1
    }

    Shape {
      anchors.fill: parent
      ShapePath {
        strokeColor: Util.alpha(wireItem.tint, 0.45)
        strokeWidth: (wireItem.vpn ? 2 : 1) + 4 * Math.max(wireItem.up, wireItem.down)
        // Dashes: something is connected, but how much it moves is unknown.
        strokeStyle: wireItem.info && !wireItem.info.measured ? ShapePath.DashLine : ShapePath.SolidLine
        dashPattern: [3, 3]
        fillColor: "transparent"
        startX: wireItem.x1
        startY: wireItem.y1
        PathCubic {
          x: wireItem.x2; y: wireItem.y2
          control1X: (wireItem.x1 + wireItem.x2) / 2; control1Y: wireItem.y1
          control2X: (wireItem.x1 + wireItem.x2) / 2; control2Y: wireItem.y2
        }
      }
    }

    Repeater {
      model: wireItem.up > 0 ? 1 + Math.round(2 * wireItem.up) : 0
      Spark { required property int index; wire: wireItem; phase: (wireItem.upPhase + index / (1 + Math.round(2 * wireItem.up))) % 1 }
    }
    Repeater {
      model: wireItem.down > 0 ? 1 + Math.round(2 * wireItem.down) : 0
      Spark { required property int index; wire: wireItem; back: true; phase: (wireItem.downPhase + index / (1 + Math.round(2 * wireItem.down))) % 1 }
    }
  }

  FrameAnimation { running: root.moving && !root.compact; onTriggered: root.advance(frameTime) }
  Timer { running: root.moving && root.compact; interval: 33; repeat: true; onTriggered: root.advance(interval / 1000) }

  Column {
    id: column
    width: parent.width
    spacing: Style.space(8)

    Item {
      width: parent.width
      visible: !root.compact
      height: heading.implicitHeight
      Heading { id: heading; width: root.side - Style.space(18); horizontalAlignment: Text.AlignRight; text: strings.t("flows.apps") }
      Heading { anchors.horizontalCenter: parent.horizontalCenter; text: strings.t("flows.path") }
      Heading { x: root.width - root.side + Style.space(18); text: strings.t("flows.destinations") }
    }

    Item {
      width: parent.width
      height: root.rows * root.rowHeight
      // Left to right is the direction of upload here, in every language.
      LayoutMirroring.enabled: false
      LayoutMirroring.childrenInherit: true

      Repeater { id: wires; model: ScriptModel { values: root.ids(root.graph.links) } Wire {} }
      Repeater { model: ScriptModel { values: root.ids(root.graph.apps) } Node { nodes: root.graph.apps; leading: true } }
      Repeater { model: ScriptModel { values: root.ids(root.graph.dests) } Node { nodes: root.graph.dests } }

      Repeater {
        model: ["p:vpn", "p:direct"]
        Rectangle {
          id: gate
          required property string modelData
          readonly property bool vpn: modelData === "p:vpn"
          readonly property var info: Flows.byId(root.graph.paths, modelData)
          readonly property bool off: vpn && !root.tunnel
          readonly property color tint: vpn ? Commons.Color.accent : root.foreground
          width: root.middle
          height: Style.space(58)
          x: (root.width - width) / 2
          y: root.yOf(modelData) - height / 2
          radius: Style.cornerRadius
          color: Commons.Color.popups.background
          border.width: vpn && !off ? 2 : 1
          border.color: Util.alpha(tint, off ? 0.3 : (vpn ? 1 : 0.5))
          opacity: root.shade(modelData, 1)
          activeFocusOnTab: true
          onActiveFocusChanged: {
            if (activeFocus) root.focused = modelData
            else if (root.focused === modelData) root.focused = ""
          }
          Behavior on y { NumberAnimation { duration: root.glide; easing.type: Easing.OutCubic } }
          Behavior on opacity { NumberAnimation { duration: Style.duration(120) } }

          Column {
            anchors.centerIn: parent
            width: parent.width - Style.space(8)
            opacity: gate.off ? 0.5 : 1
            Label {
              width: parent.width
              horizontalAlignment: Text.AlignHCenter
              font.bold: true
              color: gate.tint
              text: (gate.vpn ? (gate.off ? "󰦜 " : "󰦝 ") : "󰖟 ") + strings.t("flows." + (gate.vpn ? "vpn" : "direct"))
            }
            Label {
              width: parent.width
              horizontalAlignment: Text.AlignHCenter
              font.pixelSize: Style.font.caption
              text: gate.off ? strings.t("flows.off") : "↑ " + (gate.info ? root.rateText(gate.info.up) : "–")
            }
            Label {
              width: parent.width
              visible: !gate.off
              horizontalAlignment: Text.AlignHCenter
              font.pixelSize: Style.font.caption
              text: "↓ " + (gate.info ? root.rateText(gate.info.down) : "–")
            }
          }
          HoverHandler {
            onHoveredChanged: {
              if (hovered) root.hovered = gate.modelData
              else if (root.hovered === gate.modelData) root.hovered = ""
            }
          }
        }
      }
    }

    // Always two lines high, so pointing at something moves nothing.
    Label {
      visible: !root.compact || root.failed || root.graph.flows.length === 0
      width: parent.width
      height: Math.ceil(2 * lineMetrics.height)
      font.pixelSize: Style.font.caption
      wrapMode: Text.Wrap
      maximumLineCount: 2
      opacity: root.lit ? 1 : 0.7
      text: {
        if (root.failed) return strings.t("error.flows")
        if (!root.graph.ok) return strings.t("flows.waiting")
        if (root.lit) {
          var node = Flows.byId(root.graph.apps.concat(root.graph.paths, root.graph.dests), root.chosen)
          if (node) return root.details(node)
        }
        return strings.t(root.graph.flows.length === 0 ? "flows.none" : "flows.hint")
      }
      FontMetrics { id: lineMetrics; font.family: Style.font.family; font.pixelSize: Style.font.caption }
    }
  }
}
