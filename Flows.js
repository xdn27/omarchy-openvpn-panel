.pragma library

// Turns samples from flows.py into a picture: apps, paths, destinations, and links between them.
var MAX_APPS = 6
var MAX_DESTS = 8
// How long a flow that ended stays in the picture, in milliseconds.
var LINGER = 5000
var PATHS = ["vpn", "direct"]
// Enough to stand above a connection at rest: UDP may be busy, but nobody can tell. Also for what just ended.
var UNKNOWN_SCORE = 500

function empty() { return { ok: false, apps: [], paths: [], dests: [], links: [], flows: [], scores: {}, seen: {} } }

function usable(flow) {
  return flow && typeof flow.app === "string" && typeof flow.address === "string" && PATHS.indexOf(flow.path) !== -1
}

// The domains the user listed, by address.
function listedNames(profiles) {
  var names = {}
  profiles.forEach(function(profile) {
    profile.routes.forEach(function(route) { if (route.name) names[route.address.replace(/\/(32|128)$/, "")] = route.name })
  })
  return names
}

// The flows of this sample and those that ended a moment ago, each with when it was last there.
function remember(flows, seen, now) {
  var next = {}
  flows.forEach(function(flow) {
    next[[flow.app, flow.path, flow.address, flow.port, flow.proto].join("|")] = { flow: Object.assign({}, flow, { ended: false }), at: now }
  })
  for (var key in seen) {
    if (next[key] || now - seen[key].at >= LINGER) continue
    var last = seen[key].flow, rest = typeof last.up === "number" ? 0 : null
    next[key] = { flow: Object.assign({}, last, { ended: true, up: rest, down: rest }), at: seen[key].at }
  }
  return next
}

function add(into, flow) {
  // A node or link has ended when all that goes through it has.
  into.ended = into.ended !== false && flow.ended
  if (typeof flow.up !== "number" || typeof flow.down !== "number") return
  into.up += flow.up
  into.down += flow.down
  into.measured = true
}

// The busiest nodes, with those already shown favoured so that rows do not flicker in and out.
function choose(nodes, shown, scores, max) {
  var ranked = nodes.slice().sort(function(a, b) {
    function weight(node) { return scores[node.id] * (shown[node.id] !== undefined ? 2 : 1) + (shown[node.id] !== undefined ? 1 : 0) }
    return weight(b) - weight(a) || (a.id < b.id ? -1 : 1)
  })
  return ranked.slice(0, max)
}

function arrange(nodes, shown, group) {
  return nodes.map(function(node, index) {
    return { node: node, group: group(node), place: shown[node.id] !== undefined ? shown[node.id] : 1000 + index }
  }).sort(function(a, b) { return a.group - b.group || a.place - b.place }).map(function(item) { return item.node })
}

function places(nodes) {
  var found = {}
  nodes.forEach(function(node, index) { found[node.id] = index })
  return found
}

// now is in milliseconds. limits, when given, holds how many apps and destinations there is room for.
function build(sample, names, previous, limits, now) {
  if (!sample || !sample.ok || !Array.isArray(sample.flows)) return empty()
  var old = previous || empty(), scores = {}, apps = {}, dests = {}
  var seen = remember(sample.flows.filter(usable), old.seen, now || 0)
  var flows = Object.keys(seen).map(function(key) {
    var flow = seen[key].flow
    return Object.assign({}, flow, { from: "a:" + flow.app, to: "d:" + flow.path + ":" + flow.address })
  })

  flows.forEach(function(flow) {
    if (!apps[flow.from]) apps[flow.from] = { id: flow.from, label: flow.app, count: 0, up: 0, down: 0, measured: false, vpn: false, direct: false }
    if (!dests[flow.to]) dests[flow.to] = { id: flow.to, label: names[flow.address] || flow.name || flow.address,
      address: flow.address, path: flow.path, count: 0, up: 0, down: 0, measured: false, ports: [] }
    var app = apps[flow.from], dest = dests[flow.to], port = flow.proto + " " + flow.port
    app[flow.path] = true
    if (dest.ports.indexOf(port) === -1) dest.ports.push(port)
    ;[app, dest].forEach(function(node) {
      add(node, flow)
      var rate = !flow.ended && typeof flow.up === "number" ? flow.up + flow.down : UNKNOWN_SCORE
      scores[node.id] = (scores[node.id] || 0) + rate
    })
  })
  for (var id in scores) scores[id] += 0.8 * (old.scores[id] || 0)

  function list(nodes) { return Object.keys(nodes).map(function(key) { return nodes[key] }) }
  function side(app) { return app.vpn ? (app.direct ? 1 : 0) : 2 }
  function pathIndex(dest) { return PATHS.indexOf(dest.path) }
  var appPlaces = places(old.apps), destPlaces = places(old.dests)
  var shownApps = arrange(choose(list(apps), appPlaces, scores, limits ? limits.apps : MAX_APPS), appPlaces, side)
  var shownDests = arrange(choose(list(dests), destPlaces, scores, limits ? limits.dests : MAX_DESTS), destPlaces, pathIndex)

  // What does not fit is gathered at the foot of its group, so every flow still has somewhere to go.
  var keptApps = places(shownApps), keptDests = places(shownDests), moreApps = null, moreDests = {}
  var counted = {}
  flows.forEach(function(flow) {
    if (keptApps[flow.from] === undefined) {
      if (!moreApps) moreApps = { id: "a*", label: "", count: 0, up: 0, down: 0, measured: false }
      if (!counted[flow.from]) { counted[flow.from] = true; moreApps.count++ }
      add(moreApps, flow)
      flow.from = moreApps.id
    }
    if (keptDests[flow.to] === undefined) {
      var more = moreDests[flow.path]
      if (!more) more = moreDests[flow.path] = { id: "d*" + flow.path, label: "", address: "", path: flow.path, count: 0, up: 0, down: 0, measured: false, ports: [] }
      if (!counted[flow.to]) { counted[flow.to] = true; more.count++ }
      add(more, flow)
      flow.to = more.id
    }
  })
  if (moreApps) shownApps.push(moreApps)
  var destNodes = []
  PATHS.forEach(function(path) {
    destNodes = destNodes.concat(shownDests.filter(function(dest) { return dest.path === path }))
    if (moreDests[path]) destNodes.push(moreDests[path])
  })

  var links = [], byId = {}
  function link(from, to, path, flow) {
    var id = from + ">" + to
    if (!byId[id]) links.push(byId[id] = { id: id, from: from, to: to, path: path, up: 0, down: 0, measured: false })
    add(byId[id], flow)
  }
  flows.forEach(function(flow) {
    link(flow.from, "p:" + flow.path, flow.path, flow)
    link("p:" + flow.path, flow.to, flow.path, flow)
  })

  var totals = sample.paths || {}
  var paths = PATHS.map(function(path) {
    var total = totals[path] || {}
    return { id: "p:" + path, path: path, up: Number(total.up) || 0, down: Number(total.down) || 0, measured: true }
  })
  return { ok: true, apps: shownApps, paths: paths, dests: destNodes, links: links, flows: flows, scores: scores, seen: seen }
}

// What lights up with a node: null when nothing is picked out.
function lit(graph, id) {
  var found = {}
  graph.flows.forEach(function(flow) {
    var path = "p:" + flow.path
    if ([flow.from, path, flow.to].indexOf(id) === -1) return
    ;[flow.from, path, flow.to, flow.from + ">" + path, path + ">" + flow.to].forEach(function(part) { found[part] = true })
  })
  return Object.keys(found).length > 0 ? found : null
}

function busy(graph) { return graph.links.some(function(link) { return link.up + link.down > 0 }) }

function byId(list, id) {
  for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i]
  return null
}

function rate(bytes) {
  var units = ["B/s", "KB/s", "MB/s", "GB/s"], step = 0
  while (bytes >= 1000 && step < units.length - 1) { bytes /= 1000; step++ }
  return { value: bytes, decimals: step > 1 && bytes < 100 ? 1 : 0, unit: units[step] }
}

// 0 to 1 for thickness and speed: 100 B/s barely moves, 10 MB/s is full.
function level(bytes) {
  return bytes <= 0 ? 0 : Math.min(1, Math.max(0.05, Math.log(bytes / 100) / Math.LN10 / 5))
}
