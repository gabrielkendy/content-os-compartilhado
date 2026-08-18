"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const source = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");
const helper = source.split(/\r?\n/).find((entry) => entry.startsWith("function expectedVersionForPatch"));
assert.ok(helper, "expectedVersionForPatch não encontrada");

const context = {
  state: {
    items: [{id: 7, updated_at: "v5"}],
    selected: {id: 7, updated_at: "v5"},
    drawerDirty: false,
    drawerBaseUpdatedAt: null,
  },
  Object,
};
vm.createContext(context);
vm.runInContext(helper, context);

assert.strictEqual(context.expectedVersionForPatch(7, {status: "approved"}), "v5");
assert.strictEqual(context.expectedVersionForPatch(7, {decision_notes: "nova"}), "v5");
assert.match(source, /expected_updated_at:expected/);
assert.match(source, /method:'PATCH'/);
assert.match(source, /editsNotes&&state\.drawerSavePending/);
assert.match(source, /fetchLatestItem\(id\)/);
