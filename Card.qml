import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Model.js" as Model
import "Flows.js" as Flows

// What the panel shows. The service is handed in, so it can be drawn with a stand-in.
FocusScope {
  id: root

  property var service: null
  property string pickedUuid: ""
  property string page: "main"
  property int now: Math.floor(Date.now() / 1000)
  property color foreground: Commons.Color.popups.text

  readonly property var profiles: service ? service.profiles : []
  readonly property var profile: Model.pick(profiles, pickedUuid)
  readonly property string uuid: profile ? profile.uuid : ""
  readonly property string phase: service ? Model.stateOf(profile, service.busyUuid, service.busyAction) : "disconnected"
  readonly property bool busy: service ? service.busy : false
  readonly property bool failed: service !== null && service.error !== "" && (service.errorUuid === "" || service.errorUuid === uuid)
  readonly property bool waitsForReconnect: service !== null && phase === "connected" && service.changed[uuid] === true

  // Sampling runs only while the flows are on screen.
  readonly property bool watching: visible && page === "flows" && service !== null
  property var watched: null
  property var graph: Flows.empty()

  signal closeRequested()
  signal leaveRequested()

  implicitHeight: column.implicitHeight

  function openLogin() {
    usernameField.text = profile ? profile.username : ""
    passwordField.text = ""
    keyPasswordField.text = ""
    page = "login"
    Qt.callLater(function() {
      if (!root.profile) return
      var first = !root.profile.needsPassword ? keyPasswordField : (usernameField.text === "" ? usernameField : passwordField)
      first.forceActiveFocus()
    })
  }

  function leaveLogin() {
    passwordField.text = ""
    keyPasswordField.text = ""
    page = "main"
    root.forceActiveFocus()
  }

  function submitLogin() {
    if (!loginButton.enabled) return
    var given = { username: usernameField.text, password: passwordField.text, "cert-pass": keyPasswordField.text, remember: remember.checked }
    var target = uuid
    leaveLogin()
    service.connect(target, given)
  }

  function askRemoval() {
    removal.selectedIndex = 0
    removal.opened = true
    root.forceActiveFocus()
  }

  function leaveFlows() {
    page = "main"
    root.forceActiveFocus()
  }

  function pointAt(id) { flowView.hovered = id }

  function follow() {
    if (watched) watched.watchFlows(false)
    watched = watching ? service : null
    if (watched) watched.watchFlows(true)
    graph = Flows.empty()
  }

  onWatchingChanged: follow()
  onServiceChanged: if (watched !== (watching ? service : null)) follow()
  Component.onDestruction: if (watched) watched.watchFlows(false)

  function goBack() {
    if (removal.opened) removal.opened = false
    else if (page === "login") leaveLogin()
    else if (page === "flows") leaveFlows()
    else closeRequested()
  }

  function reset() {
    removal.opened = false
    leaveLogin()
    addressField.text = ""
    mtuField.restore()
  }

  onUuidChanged: {
    if (page === "login") leaveLogin()
    if (page === "flows" && uuid === "") leaveFlows()
    removal.opened = false
  }
  Keys.onEscapePressed: goBack()
  Keys.onPressed: function(event) { if (removal.handleKey(event)) event.accepted = true }

  Connections {
    target: root.service
    function onLoginNeeded(uuid) {
      if (!root.visible) return
      root.pickedUuid = uuid
      root.openLogin()
    }
    function onImported(uuid) { root.pickedUuid = uuid }
    function onFlowsChanged() {
      if (root.watching && root.service.flows) root.graph = Flows.build(root.service.flows, Flows.listedNames(root.profiles), root.graph)
    }
    function onDone(action) { if (action === "route-add") addressField.text = "" }
  }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  Timer {
    interval: 10000
    repeat: true
    running: root.visible
    triggeredOnStart: true
    onTriggered: root.now = Math.floor(Date.now() / 1000)
  }

  component Label: Text {
    textFormat: Text.PlainText
    color: root.foreground
    font.family: Style.font.family
    font.pixelSize: Style.font.body
    elide: Text.ElideRight
  }
  component Hint: Label {
    Layout.fillWidth: true
    font.pixelSize: Style.font.caption
    opacity: 0.7
    wrapMode: Text.Wrap
    elide: Text.ElideNone
  }
  component Problem: Hint {
    opacity: 1
    color: Commons.Color.urgent
  }
  component Action: Button {
    bordered: true
    focusable: true
    foreground: root.foreground
  }
  component Field: TextField {
    Layout.fillWidth: true
    foreground: root.foreground
    activeFocusOnTab: true
    Keys.onEscapePressed: root.goBack()
  }

  ColumnLayout {
    id: column
    width: parent.width
    spacing: Style.space(10)

    // --- which profile, and how it is doing ---

    Flow {
      Layout.fillWidth: true
      visible: root.profiles.length > 1 && root.page === "main"
      spacing: Style.space(6)
      Repeater {
        model: root.profiles
        Action {
          required property var modelData
          width: Math.min(implicitWidth, column.width)
          text: modelData.name
          iconText: modelData.state === "connected" ? "󰦝" : ""
          selected: modelData.uuid === root.uuid
          onClicked: root.pickedUuid = modelData.uuid
        }
      }
    }

    RowLayout {
      Layout.fillWidth: true
      visible: root.profile !== null
      spacing: Style.space(10)

      Label {
        text: root.phase === "connected" ? "󰦝" : (root.failed ? "󰻍" : (root.phase === "disconnected" ? "󰦜" : "󱆣"))
        font.pixelSize: Style.font.display
        color: root.failed && root.phase !== "connected" ? Commons.Color.urgent : root.foreground
        opacity: root.phase === "connected" || root.failed ? 1 : 0.6
      }
      ColumnLayout {
        Layout.fillWidth: true
        spacing: Style.space(2)
        Label {
          Layout.fillWidth: true
          text: root.profile ? root.profile.name : ""
          font.pixelSize: Style.font.subtitle
          font.bold: true
        }
        Label {
          Layout.fillWidth: true
          opacity: 0.8
          text: {
            if (!root.profile) return ""
            var parts = [strings.t(root.failed && root.phase === "disconnected" ? "state.failed" : "state." + root.phase)]
            if (root.phase === "connected") {
              if (root.profile.ip !== "") parts.push(root.profile.ip)
              var time = Model.duration(root.profile.since, root.now)
              if (time) parts.push(time.values.reduce(function(text, value) {
                return text.arg(Commons.I18n.formatNumber(value))
              }, strings.t(time.key)))
            } else if (root.profile.remote !== "") parts.push(root.profile.remote)
            return parts.join(" · ")
          }
        }
      }
      Action {
        visible: root.page === "flows"
        text: strings.t("back")
        onClicked: root.leaveFlows()
      }
      Action {
        visible: root.page === "main"
        enabled: root.phase !== "disconnecting" && (!root.busy || root.phase === "connecting")
        opacity: enabled ? 1 : 0.5
        text: strings.t(root.phase === "connected" ? "disconnect" : (root.phase === "connecting" ? "cancel" : "connect"))
        onClicked: {
          if (root.phase === "disconnected") root.service.connect(root.uuid)
          else root.service.disconnect(root.uuid)
        }
      }
    }

    // --- what is connected right now ---

    FlowView {
      id: flowView
      Layout.fillWidth: true
      visible: root.page === "flows"
      graph: root.graph
      failed: root.service !== null && root.service.flows !== null && root.service.flows.ok !== true
      tunnel: root.profiles.some(function(profile) { return profile.state === "connected" })
        || root.graph.flows.some(function(flow) { return flow.path === "vpn" })
      foreground: root.foreground
    }

    Problem {
      visible: root.failed
      text: root.failed ? strings.t("error." + root.service.error) : ""
    }
    Hint {
      visible: root.failed && root.service.errorDetail !== ""
      text: root.failed ? root.service.errorDetail : ""
      maximumLineCount: 3
      elide: Text.ElideRight
    }

    // --- nothing to connect with yet ---

    Label {
      Layout.fillWidth: true
      visible: root.profile === null
      text: strings.t("title")
      font.pixelSize: Style.font.subtitle
      font.bold: true
    }
    Hint {
      visible: root.profile === null && root.service !== null && root.service.loaded && root.service.installed
      text: strings.t("empty")
    }
    Hint {
      visible: root.service !== null && !root.service.installed
      text: strings.t("install.hint")
    }
    Action {
      visible: root.service !== null && !root.service.installed
      enabled: !root.busy
      text: strings.t(root.service !== null && root.service.busyAction === "install" ? "install.running" : "install")
      onClicked: { root.leaveRequested(); root.service.install() }
    }

    // --- logging in ---

    ColumnLayout {
      Layout.fillWidth: true
      visible: root.page === "login" && root.profile !== null
      spacing: Style.space(8)

      Field {
        id: usernameField
        visible: root.profile !== null && root.profile.needsPassword
        placeholderText: strings.t("login.username")
        onAccepted: passwordField.forceActiveFocus()
      }
      Field {
        id: passwordField
        visible: root.profile !== null && root.profile.needsPassword
        password: true
        placeholderText: strings.t("login.password")
        onAccepted: keyPasswordField.visible ? keyPasswordField.forceActiveFocus() : root.submitLogin()
      }
      Field {
        id: keyPasswordField
        visible: root.profile !== null && root.profile.needsKeyPassword
        password: true
        placeholderText: strings.t("login.keyPassword")
        onAccepted: root.submitLogin()
      }
      RowLayout {
        Layout.fillWidth: true
        Label { Layout.fillWidth: true; text: strings.t("login.remember") }
        ToggleSwitch {
          id: remember
          checked: true
          activeFocusOnTab: true
          hasCursor: activeFocus
          foreground: root.foreground
          onToggled: checked = !checked
          Keys.onSpacePressed: checked = !checked
        }
      }
      Hint { text: strings.t(remember.checked ? "login.saved" : "login.notSaved") }
      RowLayout {
        Layout.fillWidth: true
        Action {
          id: loginButton
          enabled: !root.busy && root.profile !== null
            && (!root.profile.needsPassword || (usernameField.text.trim() !== "" && passwordField.text !== ""))
            && (!root.profile.needsKeyPassword || keyPasswordField.text !== "")
          opacity: enabled ? 1 : 0.5
          text: strings.t(root.phase === "connected" ? "reconnect" : "connect")
          onClicked: root.submitLogin()
        }
        Action { text: strings.t("cancel"); onClicked: root.leaveLogin() }
        Item { Layout.fillWidth: true }
        Action {
          text: strings.t("login.forget")
          enabled: !root.busy
          onClicked: { root.service.change("forget", root.uuid); root.leaveLogin() }
        }
      }
    }

    // --- settings ---

    ColumnLayout {
      Layout.fillWidth: true
      visible: root.page === "main" && root.profile !== null
      spacing: Style.space(8)

      RowLayout {
        Layout.fillWidth: true
        visible: root.waitsForReconnect
        Hint { text: strings.t("changed") }
        Action {
          enabled: !root.busy
          text: strings.t("reconnect")
          onClicked: root.service.connect(root.uuid)
        }
      }

      PanelSeparator { Layout.fillWidth: true; foreground: root.foreground }
      PanelSectionHeader { text: strings.t("routes"); foreground: root.foreground }
      ButtonGroup {
        options: [{ value: "split", label: strings.t("routes.listed") }, { value: "all", label: strings.t("routes.all") }]
        value: root.profile && root.profile.split ? "split" : "all"
        foreground: root.foreground
        enabled: !root.busy
        onChanged: function(value) { if (root.profile && (value === "split") !== root.profile.split) root.service.change("mode", root.uuid, value) }
      }
      Hint {
        text: !root.profile || !root.profile.split ? strings.t("routes.all.hint")
          : strings.t(root.profile.routes.length === 0 ? "routes.none.hint" : "routes.listed.hint")
      }

      ListView {
        id: routeList
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(contentHeight, Style.space(170))
        visible: root.profile !== null && root.profile.split && count > 0
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: root.profile && root.profile.split ? root.profile.routes : []
        delegate: RowLayout {
          id: routeRow
          required property var modelData
          width: routeList.width
          Label { text: routeRow.modelData.address.replace(/\/32$/, "") }
          Label { Layout.fillWidth: true; text: routeRow.modelData.name; opacity: 0.6 }
          PanelActionButton {
            iconText: "󰅖"
            focusable: true
            enabled: !root.busy
            tooltipText: strings.t("routes.remove")
            foreground: root.foreground
            fontSize: Style.font.body
            onClicked: root.service.change("route-remove", root.uuid, routeRow.modelData.address)
          }
        }
      }
      RowLayout {
        Layout.fillWidth: true
        visible: root.profile !== null && root.profile.split
        Field {
          id: addressField
          placeholderText: strings.t("routes.placeholder")
          onAccepted: if (text.trim() !== "") root.service.change("route-add", root.uuid, text.trim())
        }
        Action {
          text: strings.t("routes.add")
          enabled: !root.busy && addressField.text.trim() !== ""
          opacity: enabled ? 1 : 0.5
          onClicked: addressField.accepted()
        }
      }

      PanelSeparator { Layout.fillWidth: true; foreground: root.foreground }
      RowLayout {
        Layout.fillWidth: true
        ColumnLayout {
          Layout.fillWidth: true
          spacing: Style.space(2)
          Label { Layout.fillWidth: true; text: strings.t("mtu") }
          Hint { text: strings.t("mtu.hint") }
        }
        Field {
          id: mtuField
          readonly property string saved: root.profile && root.profile.mtu ? String(root.profile.mtu) : ""
          Layout.fillWidth: false
          Layout.preferredWidth: Style.space(90)
          horizontalAlignment: TextInput.AlignHCenter
          placeholderText: strings.t("mtu.default")
          inputMethodHints: Qt.ImhDigitsOnly
          validator: RegularExpressionValidator { regularExpression: /[0-9]{0,4}/ }
          property bool edited: false
          function restore() { text = saved; edited = false }
          onSavedChanged: restore()
          Component.onCompleted: restore()
          onTextEdited: edited = text !== saved
          onAccepted: if (edited) root.service.change("mtu", root.uuid, text)
        }
        Action {
          visible: mtuField.edited
          enabled: !root.busy
          text: strings.t("save")
          onClicked: mtuField.accepted()
        }
      }
      PanelSeparator { Layout.fillWidth: true; foreground: root.foreground }
    }

    RowLayout {
      Layout.fillWidth: true
      visible: root.page === "main" && (root.profile !== null || (root.service !== null && root.service.installed))
      Action {
        visible: root.service !== null && root.service.installed
        enabled: !root.busy
        text: strings.t("import")
        onClicked: { root.leaveRequested(); root.service.chooseFile() }
      }
      Action {
        visible: root.profile !== null && (root.profile.needsPassword || root.profile.needsKeyPassword)
        enabled: !root.busy
        text: strings.t("account")
        onClicked: root.openLogin()
      }
      Action {
        visible: root.profile !== null
        text: strings.t("flows")
        onClicked: root.page = "flows"
      }
      Item { Layout.fillWidth: true }
      Action {
        visible: root.profile !== null
        enabled: !root.busy
        text: strings.t("delete")
        onClicked: root.askRemoval()
      }
    }
  }

  ConfirmDialog {
    id: removal
    anchors.fill: parent
    message: strings.t("delete.confirm").replace("%1", function() { return root.profile ? root.profile.name : "" })
    confirmText: strings.t("delete")
    cancelText: strings.t("cancel")
    background: Commons.Color.popups.background
    foreground: root.foreground
    onCanceled: opened = false
    onConfirmed: { opened = false; root.service.change("delete", root.uuid) }
  }
}
