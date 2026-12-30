import QtQuick
import Quickshell
import qs.Commons as Commons

ShellRoot {
  id: root
  readonly property var office: ({ uuid: "1", name: "office-vpn", state: "connected", ip: "10.8.0.6", since: Math.floor(Date.now() / 1000) - 755,
    remote: "vpn.example.org:1194", username: "sam", needsPassword: true, needsKeyPassword: false, split: true, mtu: 1300,
    routes: [{ address: "192.0.2.0/24", name: "" }, { address: "198.51.100.20/32", name: "git.example.org" }] })
  function flow(app, path, address, name, up, down) {
    return { app: app, path: path, address: address, name: name, port: 443, proto: up === null ? "udp" : "tcp", up: up, down: down }
  }
  readonly property var traffic: ({ ok: true, paths: { vpn: { up: 42000, down: 1240000 }, direct: { up: 9000, down: 83000 } }, flows: [
    flow("chrome", "vpn", "198.51.100.20", "", 30000, 1200000), flow("ssh", "vpn", "192.0.2.7", "", 12000, 40000),
    flow("chrome", "direct", "203.0.113.4", "<b>cdn</b>.a-rather-long-host-name.example.net", null, null),
    flow("spotify", "direct", "203.0.113.9", "audio.example.com", 900, 80000), flow("", "direct", "203.0.113.53", "dns.example.com", 0, 0),
    flow("mail", "direct", "203.0.113.25", "imap.example.com", 0, 0)
  ].concat([1, 2, 3, 4, 5].map(function(n) { return flow("tool" + n, "direct", "203.0.113.10" + n, "", 0, 0) })) })
  function other(over) { return Object.assign({}, office, over) }
  readonly property var scenes: [
    { name: "connected", profiles: [office] },
    { name: "changed", profiles: [office], changed: { "1": true } },
    { name: "rejected", profiles: [other({ state: "disconnected", ip: "" })], error: "auth", errorUuid: "1" },
    { name: "connecting", profiles: [other({ state: "connecting", ip: "", split: false }), other({ uuid: "2", name: "<b>campus</b> vpn with quite a long name", state: "disconnected" })], busyUuid: "1", busyAction: "connect" },
    { name: "login", profiles: [other({ state: "disconnected", needsKeyPassword: true })], login: true },
    { name: "empty", profiles: [] },
    { name: "install", profiles: [], installed: false },
    { name: "delete", profiles: [office], remove: true },
    { name: "flows", profiles: [office], flows: traffic, wide: true },
    { name: "flows-lit", profiles: [office], flows: traffic, wide: true, point: "a:ssh" },
    { name: "flows-ended", profiles: [office], flows: traffic, wide: true, after: { ok: true, paths: traffic.paths, flows: traffic.flows.filter(function(flow) { return flow.app !== "ssh" && flow.app !== "spotify" }) } },
    { name: "flows-off", profiles: [other({ state: "disconnected" })], flows: { ok: true, flows: traffic.flows.filter(function(flow) { return flow.path === "direct" }), paths: traffic.paths }, wide: true },
    { name: "flows-failed", profiles: [office], flows: { ok: false }, wide: true }
  ]
  property int index: -1
  property var card: null

  component StandIn: QtObject {
    property bool loaded: true
    property bool installed: true
    property var profiles: []
    property string busyUuid: ""
    property string busyAction: ""
    readonly property bool busy: busyAction !== ""
    property string errorUuid: ""
    property string error: ""
    property string errorDetail: ""
    property var changed: ({})
    property var flows: null
    property bool pip: false
    function watchFlows(watching) {}
    signal loginNeeded(string uuid)
    signal imported(string uuid)
    signal done(string action)
  }
  Component { id: standIn; StandIn {} }

  FloatingWindow {
    implicitWidth: 760
    implicitHeight: 900
    Rectangle {
      id: frame
      width: host.width + 32
      height: root.card ? root.card.implicitHeight + 32 : 100
      color: Commons.Color.popups.background
      Item { id: host; x: 16; y: 16; width: root.card ? root.card.width : 400; height: parent.height - 32 }
    }
  }

  Timer {
    interval: 700
    repeat: true
    running: true
    triggeredOnStart: true
    property bool drawn: true
    onTriggered: {
      if (!drawn) {
        drawn = true
        var name = root.scenes[root.index].name
        frame.grabToImage(function(result) { result.saveToFile("@OUT@/" + name + ".png") })
        return
      }
      drawn = false
      root.index++
      if (root.card) root.card.destroy()
      if (root.index >= root.scenes.length) { Qt.quit(); return }
      var scene = root.scenes[root.index], service = standIn.createObject(root)
      for (var key in scene) if (key in service) service[key] = scene[key]
      var component = Qt.createComponent("file://@PLUGIN@/Card.qml")
      if (component.status !== Component.Ready) { console.log("PREVIEW " + component.errorString() + Qt.createComponent("file://@PLUGIN@/FlowView.qml").errorString()); Qt.quit(); return }
      root.card = component.createObject(host, { service: service, width: scene.wide ? 700 : 400 })
      root.card.height = Qt.binding(function() { return root.card ? root.card.implicitHeight : 0 })
      if (scene.login) root.card.openLogin()
      if (scene.wide) {
        root.card.page = "flows"
        service.flowsChanged()
        if (scene.after) service.flows = scene.after
        if (scene.point) root.card.pointAt(scene.point)
      }
      if (scene.remove) root.card.askRemoval()
    }
  }
}
