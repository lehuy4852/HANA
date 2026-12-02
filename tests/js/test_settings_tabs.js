/* Old navigation targets must select the right Settings tab, including while already
   on Settings. Moving between tabs must preserve the static controls and their handlers. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const src = fs.readFileSync(path.join(__dirname, "../../dashboard/console.js"), "utf8");
const railCtx = { ICON: {}, GICON: {}, t: k => k };
vm.createContext(railCtx);
vm.runInContext(src.slice(src.indexOf("  const RAIL_ITEMS ="), src.indexOf("  // Nhãn nhóm chứa")) + "\nglobalThis.groups = railGroups();", railCtx);
// HANA (01/12/2026): the rail is five standalone rows plus ONE folded "Advanced" group; the pinned System (foot)
// group is gone. Models still leads the folded group and Settings, Share, Account still close it, in that order.
const ids = g => Array.from(g.items, i => i.id);
assert.equal(railCtx.groups.length, 2, "five standalone rows and one folded group, nothing else");
assert.ok(!railCtx.groups.some(g => g.foot), "no group is pinned to the foot of the rail any more");
assert.deepEqual(ids(railCtx.groups[0]), ["start", "chat", "workspace", "tasks", "mcp"]);
assert.ok(railCtx.groups[0].solo, "the top rows are a headerless block");
const advanced = railCtx.groups[1];
assert.equal(advanced.label, "nav.group.nang_cao");
assert.equal(ids(advanced)[0], "models");
assert.deepEqual(ids(advanced).slice(-4), ["settings", "share", "staff", "account"]);   // 2026-12-02: Staff permissions sit next to Account
// The pages behind the AI team tab strip are reached from its tabs, not from the folded group.
assert.ok(!ids(advanced).some(id => ["teams", "skills", "conversations"].includes(id)), "AI team tabs must not repeat in the folded group");
const shown = railCtx.groups.flatMap(ids);
assert.equal(new Set(shown).size, shown.length, "no page is listed twice on the rail");
assert.ok(!railCtx.groups.flatMap(g => g.items).some(i => ["pet", "usage", "logs", "chatbots"].includes(i.id)),
  "legacy targets must not reappear through the ungrouped-items fallback");
function fn(name) {
  const start = src.search(new RegExp("  (?:async )?function " + name + "\\("));
  assert.ok(start >= 0, "missing " + name);
  return src.slice(start, src.indexOf("\n  }", start) + 4);
}
const nav = { active: "home", settingsTab: "general" };
const rendered = [];
const ctx = {
  Alpine: { store: () => nav }, TRANG_GOP: { runtime: "usage" },
  TRANG_CUOI_KEY: "javis_last_page", localStorage: { setItem() {} },
  window: {}, document: { body: { classList: { toggle() {} } } },
  _pageLeave: null, renderPage: id => rendered.push([id, nav.settingsTab]),
  refreshModelUi() {}, parkQuickSet() {}, recomputeGraph() {}, _tabHoiThoaiCho: "",
};
vm.createContext(ctx);
vm.runInContext(fn("navigateTo"), ctx);
for (const [target, tab] of [["usage", "usage"], ["pet", "pet"], ["logs", "updates"], ["runtime", "usage"]]) {
  ctx.navigateTo(target);
  assert.equal(nav.active, "settings", target + " must highlight Settings in the sidebar");
  assert.equal(nav.settingsTab, tab);
  assert.deepEqual(rendered.at(-1), ["settings", tab]);
}
ctx.navigateTo("settings", true, "voice");
assert.equal(nav.settingsTab, "voice");
const count = rendered.length;
ctx.navigateTo("settings", true, "voice");
assert.equal(rendered.length, count, "clicking the current tab must not reset its form");
ctx.navigateTo("settings");
assert.equal(nav.settingsTab, "general", "sidebar Settings opens General");
ctx.navigateTo("settings", true, "invalid");
assert.equal(nav.settingsTab, "general", "unknown tab falls back to General");
for (const target of ["share", "account"]) {
  ctx.navigateTo(target);
  assert.equal(nav.active, target, target + " stays a separate page");
}

// Clone-and-replace of cviewBody must first return borrowed controls to their holder.
// Otherwise a same-page tab switch detaches #quickSet and future visits cannot find it.
const holder = { appendChild(node) { node.parentNode = this; } };
let oldBody;
const controls = { parentNode: null, value: "unchanged", onchange: () => "still wired" };
const parent = { replaceChild(fresh) {
  assert.equal(controls.parentNode, holder, "controls were detached before being parked");
  oldBody = fresh;
} };
oldBody = { cloneNode: () => ({ parentNode: parent, removeAttribute() {} }), parentNode: parent };
controls.parentNode = oldBody;
const renderCtx = {
  body: () => oldBody, _renderGen: 0, STUDIO_PAGES: [],
  NHOM_TRANG: {}, window: {},   // 0.417.0: renderPage first looks up the page's lazy code group (nap-cham.js)
  document: { getElementById: id => id === "quickSet" ? controls : id === "quickSetHolder" ? holder : null },
  renderSettingsPage() {}, renderSettings() {},
};
vm.createContext(renderCtx);
vm.runInContext(fn("parkQuickSet") + "\n" + fn("renderPage"), renderCtx);
(async () => {
  await renderCtx.renderPage("settings");
  assert.equal(controls.value, "unchanged");
  assert.equal(controls.onchange(), "still wired");
  // 0.65.19: the voice card no longer has its own OpenAI key field (the key lives on the Models
  // page) nor a Save button; every field saves on change (test_voice_settings_simple.js).
  assert.ok(!src.includes('getElementById("vpOaKey")') && !src.includes('getElementById("vpSave")'),
    "voice card must not keep a second OpenAI key field");
  console.log("OK - settings aliases, same-page tab navigation, and preserved controls");
})().catch(e => { console.error(e); process.exitCode = 1; });
