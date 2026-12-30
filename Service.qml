import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons
import "Model.js" as Model
import "ServiceLink.js" as ServiceLink

// All the state, once, however many monitors draw a widget. vpn.py does the work.
Scope {
  id: root

  property var shell: null
  readonly property string helper: decodeURIComponent(String(Qt.resolvedUrl("bin/vpn.py")).replace(/^file:\/\//, ""))

  property bool loaded: false
  property bool installed: true
  property var profiles: []
  property int openCards: 0
  // The newest sample of what is connected, kept only while someone looks.
  property int flowViewers: 0
  property var flows: null
  // Whether the flows stay on screen in a window of their own.
  property bool pip: false

  // What is under way. Leaving is allowed while connecting, so it has a process of its own.
  property string busyUuid: ""
  property string busyAction: ""
  readonly property bool busy: busyAction !== ""
  readonly property string overall: Model.overall(profiles, busyUuid, busyAction)

  property string errorUuid: ""
  property string error: ""
  property string errorDetail: ""
  // The profiles whose new settings wait for a reconnect.
  property var changed: ({})
  property bool cancelled: false

  signal loginNeeded(string uuid)
  signal imported(string uuid)
  signal done(string action)

  function clearError() { error = ""; errorDetail = ""; errorUuid = "" }

  function fail(uuid, answer) {
    errorUuid = uuid
    error = answer.error || "failed"
    errorDetail = answer.detail || ""
  }

  function refresh() {
    if (reader.running) reader.again = true
    else reader.running = true
  }

  function setChanged(uuid, value) {
    var next = Object.assign({}, changed)
    if (value) next[uuid] = true
    else delete next[uuid]
    changed = next
  }

  // given holds what was typed in the login form, and travels over stdin.
  function connect(uuid, given) {
    if (busy) return
    cancelled = false
    start("connect", uuid, [], JSON.stringify(given || {}) + "\n")
  }

  function disconnect(uuid) {
    if (leaver.running) return
    clearError()
    cancelled = true
    leaver.command = ["/usr/bin/python3", "-I", helper, "disconnect", uuid]
    leaver.running = true
  }

  function change(action, uuid, value) { if (!busy) start(action, uuid, value === undefined ? [] : [String(value)]) }
  function install() { if (!busy) start("install", strings.t("install.reason"), []) }

  function chooseFile() {
    if (picker.running || busy) return
    clearError()
    picker.command = ["omarchy-file-select", "--title", strings.t("import.choose"), "--extensions", "ovpn conf"]
    picker.running = true
  }

  function start(action, subject, values, input) {
    clearError()
    busyAction = action
    busyUuid = action === "install" || action === "import" ? "" : subject
    worker.input = input || ""
    worker.command = ["/usr/bin/python3", "-I", helper, action, subject].concat(values)
    worker.running = true
  }

  function finish(text) {
    var action = busyAction, uuid = busyUuid, answer = Model.parse(text)
    var state = Model.stateOf(Model.find(profiles, uuid), "", "")
    busyAction = ""
    busyUuid = ""
    if (Model.needsReconnect(action, answer, state)) setChanged(uuid, true)
    if (action === "connect") setChanged(uuid, false)
    if (answer.ok) {
      if (answer.warning) fail(uuid, { error: answer.warning })
      if (action === "import") imported(answer.uuid)
      done(action)
    } else if (action === "connect" && answer.error === "login") {
      loginNeeded(uuid)
    } else if (answer.error !== "cancelled" && !(action === "connect" && cancelled)) {
      fail(uuid, answer)
      if (openCards === 0)
        Quickshell.execDetached(["omarchy-notification-send", "-g", "󰻌", strings.t("title"), strings.t("error." + error)])
    }
    refresh()
  }

  function cardOpened() { openCards++; refresh() }
  function watchFlows(watching) {
    flowViewers = Math.max(0, flowViewers + (watching ? 1 : -1))
    if (flowViewers === 0) flows = null
  }
  function cardClosed() { openCards = Math.max(0, openCards - 1) }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  Process {
    id: reader
    property bool again: false
    command: ["/usr/bin/python3", "-I", root.helper, "status"]
    stdout: StdioCollector {
      onStreamFinished: {
        var answer = Model.parse(text)
        // A NetworkManager that does not answer leaves nothing to call connected.
        var next = Model.profiles(answer)
        // The same list again would redraw every row under the pointer.
        if (JSON.stringify(next) !== JSON.stringify(root.profiles)) root.profiles = next
        if (answer.ok) root.installed = answer.installed === true
        else if (!root.busy) root.fail("", answer)
        root.loaded = true
      }
    }
    onExited: {
      if (!again) return
      again = false
      Qt.callLater(root.refresh)
    }
  }

  Process {
    id: worker
    property string input: ""
    stdinEnabled: true
    onStarted: {
      if (input !== "") write(input)
      input = ""
    }
    stdout: StdioCollector { id: workerOutput; waitForEnd: true }
    onExited: root.finish(workerOutput.text)
  }

  Process {
    id: leaver
    stdout: StdioCollector { id: leaverOutput; waitForEnd: true }
    onExited: {
      var answer = Model.parse(leaverOutput.text)
      if (!answer.ok && !root.busy) root.fail("", answer)
      root.refresh()
    }
  }

  Process {
    id: picker
    stdout: StdioCollector { id: pickerOutput; waitForEnd: true }
    onExited: function(exitCode) {
      var path = pickerOutput.text.split("\n")[0]
      if (exitCode === 0 && path !== "") root.start("import", path, [])
      else {
        if (exitCode > 1) root.fail("", { error: "chooser" })
        root.done("choose")
      }
    }
  }

  Process {
    id: sampler
    running: root.flowViewers > 0
    command: ["/usr/bin/python3", "-I", root.helper.replace(/vpn\.py$/, "flows.py")]
    stdout: SplitParser { onRead: function(line) { if (root.flowViewers > 0) root.flows = Model.parse(line) } }
    onExited: if (root.flowViewers > 0) { root.flows = { ok: false }; resample.start() }
  }
  Timer { id: resample; interval: 3000; onTriggered: sampler.running = Qt.binding(function() { return root.flowViewers > 0 }) }

  LazyLoader {
    active: root.pip
    FlowPip { service: root; onCloseRequested: root.pip = false }
  }

  // NetworkManager says when something changed, so nothing polls while all is quiet.
  Process {
    id: monitor
    running: true
    command: ["nmcli", "monitor"]
    stdout: SplitParser { onRead: settle.restart() }
    onExited: revive.start()
  }
  Timer { id: settle; interval: 300; onTriggered: root.refresh() }
  Timer { id: revive; interval: 15000; onTriggered: { monitor.running = true; root.refresh() } }
  Timer {
    interval: 2000
    repeat: true
    running: root.busyAction === "connect" || root.openCards > 0 || root.overall === "connecting"
    onTriggered: root.refresh()
  }

  Component.onCompleted: {
    ServiceLink.register(root)
    refresh()
  }
  Component.onDestruction: ServiceLink.unregister(root)
}
