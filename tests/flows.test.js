const test = require("node:test")
const assert = require("node:assert/strict")
const fs = require("node:fs")
const path = require("node:path")
const vm = require("node:vm")

const context = {}
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "Flows.js"), "utf8").replace(/^\.pragma library$/m, ""), context)
const call = (name, ...args) => JSON.parse(JSON.stringify(context[name](...args) ?? null))
const flow = (app, path, address, up = 0, down = 0, over = {}) => ({ app, path, address, port: 443, proto: "tcp", name: "", up, down, ...over })
const sample = (...flows) => ({ ok: true, flows, paths: { vpn: { up: 1, down: 2 }, direct: { up: 3, down: 4 } } })
const ids = (nodes) => nodes.map((node) => node.id)

test("flows become apps, paths, destinations and the links between them", () => {
  const graph = call("build", sample(flow("ssh", "vpn", "10.0.0.1", 5, 7), flow("chrome", "direct", "8.8.8.8", 1, 1)), {}, null)
  assert.deepEqual(ids(graph.apps), ["a:ssh", "a:chrome"])
  assert.deepEqual(ids(graph.dests), ["d:vpn:10.0.0.1", "d:direct:8.8.8.8"])
  assert.deepEqual(ids(graph.links), ["a:ssh>p:vpn", "p:vpn>d:vpn:10.0.0.1", "a:chrome>p:direct", "p:direct>d:direct:8.8.8.8"])
  assert.deepEqual([graph.links[0].up, graph.links[0].down], [5, 7])
  assert.equal(graph.paths[0].down, 2)
})

test("a listed domain outranks the DNS name, which outranks the address", () => {
  const names = call("listedNames", [{ routes: [{ address: "10.0.0.1/32", name: "git.example.org" }, { address: "10.1.0.0/16", name: "" }] }])
  const graph = call("build", sample(flow("a", "vpn", "10.0.0.1", 0, 0, { name: "x.y" }), flow("a", "vpn", "10.0.0.2", 0, 0, { name: "x.y" }), flow("a", "vpn", "10.0.0.3")), names, null)
  assert.deepEqual(graph.dests.map((node) => node.label).sort(), ["10.0.0.3", "git.example.org", "x.y"])
})

test("the busiest stay and the rest are gathered", () => {
  const flows = []
  for (let i = 0; i < 12; i++) flows.push(flow("app" + i, i % 2 ? "vpn" : "direct", "10.0.0." + i, i * 1000, 0))
  const graph = call("build", sample(...flows), {}, null)
  assert.equal(graph.apps.length, 7)
  assert.equal(graph.apps[6].count, 6)
  assert.ok(ids(graph.apps).includes("a:app11") && !ids(graph.apps).includes("a:app0"))
  assert.equal(graph.dests.filter((node) => node.count === 0).length, 8)
  assert.equal(graph.dests.filter((node) => node.count > 0).reduce((sum, node) => sum + node.count, 0), 4)
  const seen = new Set([...ids(graph.apps), ...ids(graph.paths), ...ids(graph.dests)])
  for (const link of graph.links) assert.ok(seen.has(link.from) && seen.has(link.to))
})

test("rows keep their places while rates change", () => {
  const first = call("build", sample(flow("a", "vpn", "1", 900), flow("b", "vpn", "2", 10)), {}, null)
  const second = call("build", sample(flow("b", "vpn", "2", 9000), flow("a", "vpn", "1", 1)), {}, first)
  assert.deepEqual(ids(second.apps), ids(first.apps))
  assert.deepEqual(ids(second.dests), ids(first.dests))
})

test("a rate that cannot be measured is not zero", () => {
  const graph = call("build", sample(flow("a", "direct", "1", null, null, { proto: "udp" })), {}, null)
  assert.equal(graph.links[0].measured, false)
  const both = call("build", sample(flow("a", "direct", "1", null, null), flow("a", "direct", "2", 4, 0)), {}, null)
  assert.equal(both.links[0].measured, true)
})

test("pointing at a node lights its flows only", () => {
  const graph = call("build", sample(flow("a", "vpn", "1"), flow("b", "vpn", "2"), flow("a", "direct", "3")), {}, null)
  assert.deepEqual(Object.keys(call("lit", graph, "a:b")).sort(), ["a:b", "a:b>p:vpn", "d:vpn:2", "p:vpn", "p:vpn>d:vpn:2"])
  assert.equal(call("lit", graph, ""), null)
  assert.equal(call("lit", graph, "a:gone"), null)
})

test("a broken sample draws nothing", () => {
  for (const bad of [null, { ok: false }, { ok: true }, { ok: true, flows: [null, { app: 3 }] }])
    assert.deepEqual(call("build", bad, {}, null).links, [])
})

test("rates are read in steps a person knows", () => {
  assert.deepEqual(call("rate", 999), { value: 999, decimals: 0, unit: "B/s" })
  assert.deepEqual(call("rate", 80400), { value: 80.4, decimals: 0, unit: "KB/s" })
  assert.deepEqual(call("rate", 1240000), { value: 1.24, decimals: 1, unit: "MB/s" })
  assert.equal(call("level", 0), 0)
  assert.ok(call("level", 1e6) > call("level", 1e4) && call("level", 1e12) === 1)
})

test("a small picture shows fewer rows and loses no flow", () => {
  const flows = []
  for (let i = 0; i < 12; i++) flows.push(flow("app" + i, i % 2 ? "vpn" : "direct", "10.0.0." + i, i * 1000, 0))
  const graph = call("build", sample(...flows), {}, null, { apps: 5, dests: 6 })
  assert.equal(graph.apps.length, 6)
  assert.equal(graph.dests.length, 8)
  assert.equal(graph.flows.length, 12)
})

test("motion is needed only while something moves", () => {
  assert.equal(call("busy", call("build", sample(flow("a", "vpn", "1", 0, 0)), {}, null)), false)
  assert.equal(call("busy", call("build", sample(flow("a", "vpn", "1", 0, 9)), {}, null)), true)
})

test("a flow that ended stays for five seconds, marked and at rest", () => {
  const kept = flow("a", "vpn", "1", 900, 900), gone = flow("b", "vpn", "2", 5, 5)
  const first = call("build", sample(kept, gone), {}, null, null, 1000)
  assert.ok(first.apps.every((node) => !node.ended))
  const second = call("build", sample(kept), {}, first, null, 2000)
  const third = call("build", sample(kept), {}, second, null, 5900)
  for (const graph of [second, third]) {
    assert.deepEqual(graph.apps.map((node) => [node.id, node.ended]), [["a:a", false], ["a:b", true]])
    assert.deepEqual(graph.links.map((link) => [link.id, link.ended]),
      [["a:a>p:vpn", false], ["p:vpn>d:vpn:1", false], ["a:b>p:vpn", true], ["p:vpn>d:vpn:2", true]])
    assert.equal(graph.links[2].up, 0)
  }
  assert.deepEqual(ids(call("build", sample(kept), {}, third, null, 6000).apps), ["a:a"])
})

test("a flow that comes back is live again", () => {
  const first = call("build", sample(flow("a", "vpn", "1", 5, 5)), {}, null, null, 1000)
  const second = call("build", sample(), {}, first, null, 2000)
  const third = call("build", sample(flow("a", "vpn", "1", 7, 0)), {}, second, null, 3000)
  assert.equal(third.flows.length, 1)
  assert.equal(third.apps[0].ended, false)
  assert.equal(call("build", sample(), {}, third, null, 7000).apps[0].ended, true)
})

test("a flow that ended is not crowded out by connections at rest", () => {
  const idle = []
  for (let i = 0; i < 12; i++) idle.push(flow("app" + i, "direct", "10.0.0." + i))
  const first = call("build", sample(...idle, flow("curl", "vpn", "1", 1, 0)), {}, null, null, 1000)
  assert.ok(ids(call("build", sample(...idle), {}, first, null, 5000).dests).includes("d:vpn:1"))
})
