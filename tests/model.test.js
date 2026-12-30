const test = require("node:test")
const assert = require("node:assert/strict")
const fs = require("node:fs")
const path = require("node:path")
const vm = require("node:vm")

const dir = path.join(__dirname, "..")
const read = (file) => fs.readFileSync(path.join(dir, file), "utf8")
const context = {}
vm.runInNewContext(read("Model.js").replace(/^\.pragma library$/m, ""), context)
const call = (name, ...args) => JSON.parse(JSON.stringify(context[name](...args) ?? null))
const profile = (uuid, state) => ({ uuid, state, routes: [] })

test("an answer that is no JSON is a failure", () => {
  for (const text of ["", "Traceback", "null", "3"]) assert.equal(call("parse", text).ok, false)
})

test("malformed profiles are left out", () => {
  const good = profile("a", "connected")
  assert.deepEqual(call("profiles", { ok: true, profiles: [good, null, { uuid: "b" }, profile("c", "odd")] }), [good])
  assert.deepEqual(call("profiles", { ok: false }), [])
})

test("the card opens on the picked profile, then on one in use", () => {
  const list = [profile("a", "disconnected"), profile("b", "connected")]
  assert.equal(call("pick", list, "a").uuid, "a")
  assert.equal(call("pick", list, "gone").uuid, "b")
  assert.equal(call("pick", [], "a"), null)
})

test("only NetworkManager can say connected", () => {
  const list = [profile("a", "disconnected")]
  assert.equal(call("overall", list, "a", "connect"), "connecting")
  assert.equal(call("overall", list, "", ""), "disconnected")
  assert.equal(call("overall", [profile("a", "connecting"), profile("b", "connected")], "", ""), "connected")
})

test("durations", () => {
  assert.equal(call("duration", 0, 100), null)
  assert.equal(call("duration", 200, 100), null)
  assert.deepEqual(call("duration", 100, 130), { key: "duration.now", values: [] })
  assert.deepEqual(call("duration", 100, 100 + 59 * 60), { key: "duration.minutes", values: [59] })
  assert.deepEqual(call("duration", 100, 100 + 125 * 60), { key: "duration.hours", values: [2, 5] })
})

test("a reconnect is offered only when a change waits for one", () => {
  assert.equal(call("needsReconnect", "mtu", { ok: true, changed: true }, "connected"), true)
  assert.equal(call("needsReconnect", "mtu", { ok: true, changed: true }, "disconnected"), false)
  assert.equal(call("needsReconnect", "route-add", { ok: true, changed: false }, "connected"), false)
  assert.equal(call("needsReconnect", "forget", { ok: true }, "connected"), false)
})

test("both languages have the same strings, and every string that is used", () => {
  const en = JSON.parse(read("i18n/en.json")), id = JSON.parse(read("i18n/id.json"))
  assert.deepEqual(Object.keys(id), Object.keys(en))
  // Plural entries hold one text per category; each has to take the same values.
  const forms = (text) => typeof text === "string" ? [text] : Object.values(text)
  for (const key of Object.keys(en))
    for (const text of [...forms(id[key]), ...forms(en[key])]) assert.deepEqual(text.match(/%\d/g), forms(en[key])[0].match(/%\d/g), key)
  const codes = [...read("bin/vpn.py").matchAll(/Failure\("([a-z0-9-]+)"/g), ...read("bin/vpn.py").matchAll(/return "([a-z-]+)"$/gm)].map((m) => m[1])
  for (const code of codes) if (!["login", "cancelled"].includes(code)) assert.ok(en["error." + code], code)
  for (const file of ["Card.qml", "Service.qml", "BarWidget.qml", "FlowView.qml", "FlowPip.qml"])
    for (const [call] of read(file).matchAll(/strings\.tn?\((?:[^()]|\([^()]*\))*\)/g))
      for (const [, key] of call.matchAll(/"([a-z][A-Za-z.]*[A-Za-z])"/g))
        if (key.includes(".") || /^strings\.tn?\("/.test(call) && call.includes(`("${key}"`)) assert.ok(en[key] || /^(state|error|flows)$/.test(key), `${file}: ${key}`)
})
