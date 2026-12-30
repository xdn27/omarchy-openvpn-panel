.pragma library

var STATES = ["disconnected", "connecting", "connected", "disconnecting"]

function parse(text) {
  var data = null
  try { data = JSON.parse(text) } catch (error) { }
  if (!data || typeof data !== "object") return { ok: false, error: "failed", detail: "" }
  return data
}

function profiles(answer) {
  if (!answer.ok || !Array.isArray(answer.profiles)) return []
  return answer.profiles.filter(function(profile) {
    return profile && typeof profile.uuid === "string" && STATES.indexOf(profile.state) !== -1 && Array.isArray(profile.routes)
  })
}

function find(list, uuid) {
  for (var i = 0; i < list.length; i++) if (list[i].uuid === uuid) return list[i]
  return null
}

// The profile the card opens on: the one picked, else one in use, else the first.
function pick(list, uuid) {
  var chosen = find(list, uuid)
  for (var i = 0; !chosen && i < list.length; i++) if (list[i].state !== "disconnected") chosen = list[i]
  return chosen || list[0] || null
}

// One word for the bar: a tunnel that works outranks one still on its way.
function overall(list, busyUuid, busyAction) {
  var states = list.map(function(profile) { return stateOf(profile, busyUuid, busyAction) })
  if (states.indexOf("connected") !== -1) return "connected"
  if (states.indexOf("connecting") !== -1) return "connecting"
  return "disconnected"
}

// NetworkManager needs a moment to notice what was asked of it.
function stateOf(profile, busyUuid, busyAction) {
  if (!profile) return "disconnected"
  if (profile.uuid === busyUuid && busyAction === "connect") return "connecting"
  if (profile.uuid === busyUuid && busyAction === "disconnect") return "disconnecting"
  return profile.state
}

// How long, as the key of a string and what goes into it.
function duration(since, now) {
  var minutes = Math.floor((now - since) / 60)
  if (!since || minutes < 0) return null
  if (minutes < 1) return { key: "duration.now", values: [] }
  if (minutes < 60) return { key: "duration.minutes", values: [minutes] }
  return { key: "duration.hours", values: [Math.floor(minutes / 60), minutes % 60] }
}

// NetworkManager settings that only a new connection picks up.
var NEEDS_RECONNECT = ["mode", "mtu", "route-add", "route-remove"]

function needsReconnect(action, answer, state) {
  return NEEDS_RECONNECT.indexOf(action) !== -1 && answer.ok && answer.changed === true && state === "connected"
}
