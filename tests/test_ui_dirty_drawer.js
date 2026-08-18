"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const source = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");
const lines = source.split(/\r?\n/);
const functionLine = (name) => {
  const line = lines.find((entry) => entry.startsWith(`function ${name}`));
  assert.ok(line, `${name} não encontrada no app.js`);
  return line;
};

let closeCalls = 0;
const context = {
  state: {
    items: [{id: 7, updated_at: "v2"}],
    selected: {id: 7, updated_at: "v2"},
    drawerDirty: false,
    drawerBaseUpdatedAt: "v1",
    refreshGeneration: 4,
  },
  closeDrawer: () => { closeCalls += 1; },
  window: {confirm: () => false},
};
vm.createContext(context);
for (const name of ["shouldRefreshDrawer", "expectedVersionForPatch", "shouldApplyRefresh", "requestCloseDrawer"]) {
  vm.runInContext(functionLine(name), context);
}

assert.strictEqual(context.shouldRefreshDrawer(), true);
context.state.drawerDirty = true;
assert.strictEqual(context.shouldRefreshDrawer(), false);
assert.strictEqual(
  context.expectedVersionForPatch(7, {decision_notes: "minha nota local"}),
  "v1",
  "nota dirty deve usar a versão-base congelada, não a versão recebida no refresh",
);
assert.strictEqual(context.expectedVersionForPatch(7, {status: "approved"}), "v2");
assert.strictEqual(context.shouldApplyRefresh(4), true);
assert.strictEqual(context.shouldApplyRefresh(3), false);
assert.strictEqual(context.requestCloseDrawer(), false);
assert.strictEqual(closeCalls, 0, "fechamento cancelado não pode descartar texto");
context.window.confirm = () => true;
assert.strictEqual(context.requestCloseDrawer(), true);
assert.strictEqual(closeCalls, 1);
assert.match(source, /if\(!shouldApplyRefresh\(generation\)\)return;/, "refresh antigo deve ser ignorado");
assert.match(source, /addEventListener\('input'.*drawerDirty=true/, "textarea deve marcar o drawer como dirty");
assert.match(source, /drawerBaseUpdatedAt=i\.updated_at/, "render deve capturar a versão-base");
