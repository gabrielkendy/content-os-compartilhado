"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const source = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");

function extractFunction(name) {
  const functionStart = source.indexOf(`function ${name}(`);
  assert.notStrictEqual(functionStart, -1, `${name} não encontrada`);
  const start = source.slice(Math.max(0, functionStart - 6), functionStart) === "async " ? functionStart - 6 : functionStart;
  const open = source.indexOf("{", functionStart);
  let depth = 0;
  for (let index = open; index < source.length; index += 1) {
    if (source[index] === "{") depth += 1;
    if (source[index] === "}") {
      depth -= 1;
      if (depth === 0) return source.slice(start, index + 1);
    }
  }
  throw new Error(`fim de ${name} não encontrado`);
}

function helperLine(name) {
  const line = source.split(/\r?\n/).find((entry) => entry.startsWith(`function ${name}`));
  assert.ok(line, `${name} não encontrada`);
  return line;
}

function patchContext(apiImpl, latestImpl) {
  const notes = {value: "nota enviada", disabled: false};
  const save = {disabled: false};
  const state = {
    items: [{id: 7, updated_at: "v1", decision_notes: "antiga"}],
    selected: {id: 7, updated_at: "v1", decision_notes: "antiga"},
    drawerDirty: true,
    drawerBaseUpdatedAt: "v1",
    drawerConflict: false,
    drawerConflictLatest: null,
    drawerSavePending: false,
  };
  const metrics = {apiCalls: 0, refreshes: 0, conflicts: 0, toasts: []};
  const context = {
    state,
    Object,
    JSON,
    $: (selector) => selector === "#drawer-notes" ? notes : selector === "#save-notes" ? save : null,
    api: async (...args) => { metrics.apiCalls += 1; return apiImpl(...args); },
    fetchLatestItem: latestImpl || (async () => null),
    replaceLatestItem: (latest) => {
      state.items = state.items.map((item) => item.id === latest.id ? latest : item);
      state.selected = latest;
      state.drawerConflictLatest = latest;
    },
    setDrawerSavePending: (pending) => {
      state.drawerSavePending = pending;
      notes.disabled = pending;
      save.disabled = pending;
    },
    showDrawerConflict: () => { metrics.conflicts += 1; },
    refresh: async () => { metrics.refreshes += 1; },
    toast: (message, error) => { metrics.toasts.push({message, error}); },
  };
  vm.createContext(context);
  vm.runInContext(`${helperLine("expectedVersionForPatch")}\n${extractFunction("patchItem")}`, context);
  return {context, state, notes, save, metrics};
}

async function testPendingStateAndDoubleSave() {
  let release;
  const deferred = new Promise((resolve) => { release = resolve; });
  const fixture = patchContext(() => deferred);
  const first = fixture.context.patchItem(7, {decision_notes: "nota enviada"});
  assert.strictEqual(fixture.state.drawerSavePending, true);
  assert.strictEqual(fixture.notes.disabled, true);

  await fixture.context.patchItem(7, {decision_notes: "segundo save"});
  assert.strictEqual(fixture.metrics.apiCalls, 1, "save concorrente não deve iniciar outro PATCH");

  release({id: 7, updated_at: "v2", decision_notes: "nota enviada"});
  await first;

  assert.strictEqual(fixture.state.drawerDirty, false, "save confirmado deve limpar dirty");
  assert.strictEqual(fixture.state.drawerBaseUpdatedAt, "v2");
  assert.strictEqual(fixture.state.drawerSavePending, false);
  assert.strictEqual(fixture.notes.disabled, false);
  assert.strictEqual(fixture.metrics.refreshes, 1);
}

async function testSuccessfulPatchUsesTopLevelApiVersionWhenRefreshFails() {
  const fixture = patchContext(async () => ({
    id: 7, updated_at: "v2", decision_notes: "nota enviada",
  }));
  let refreshCalls = 0;
  fixture.context.refresh = async () => {
    refreshCalls += 1;
    if (refreshCalls === 1) throw new Error("refresh indisponível");
  };

  await fixture.context.patchItem(7, {decision_notes: "nota enviada"});

  assert.strictEqual(fixture.state.drawerBaseUpdatedAt, "v2", "a resposta PATCH real deve avançar a versão CAS");
  assert.strictEqual(fixture.context.expectedVersionForPatch(7, {decision_notes: "segunda nota"}), "v2");
}

async function testConflictUsesDedicatedLatestFetch() {
  const error = new Error("conflito");
  error.status = 409;
  const latest = {id: 7, updated_at: "v2", decision_notes: "nota do servidor"};
  const fixture = patchContext(async () => { throw error; }, async () => latest);

  await fixture.context.patchItem(7, {decision_notes: "nota enviada"});

  assert.strictEqual(fixture.state.drawerDirty, true);
  assert.strictEqual(fixture.state.drawerConflict, true);
  assert.strictEqual(fixture.state.drawerConflictLatest.updated_at, "v2");
  assert.strictEqual(fixture.state.selected.updated_at, "v2");
  assert.strictEqual(fixture.metrics.conflicts, 1);
  assert.strictEqual(fixture.metrics.refreshes, 0, "409 deve usar fetch dedicado, não refresh cancelável");
}

async function testConflictFetchFailureDoesNotShowStaleComparison() {
  const conflict = new Error("conflito");
  conflict.status = 409;
  const fixture = patchContext(
    async () => { throw conflict; },
    async () => { throw new Error("rede indisponível"); },
  );

  await fixture.context.patchItem(7, {decision_notes: "nota enviada"});

  assert.strictEqual(fixture.state.drawerConflict, true);
  assert.strictEqual(fixture.state.drawerConflictLatest, null);
  assert.strictEqual(fixture.metrics.conflicts, 0, "comparação velha não pode ser exibida");
}

async function testOutOfOrderRefresh() {
  const pending = [];
  const state = {items: [], sources: [], stats: {counts: {}}, selected: null, view: "news", refreshGeneration: 0};
  const context = {
    state,
    api: (route) => new Promise((resolve) => pending.push({route, resolve})),
    renderStats: () => {},
    renderBoard: () => {},
    renderNews: () => {},
    renderLabOptions: () => {},
    renderReferences: () => {},
    renderDrawer: () => {},
    shouldRefreshDrawer: () => true,
    toast: () => {},
  };
  vm.createContext(context);
  vm.runInContext(`${helperLine("shouldApplyRefresh")}\n${extractFunction("refresh")}`, context);

  const older = context.refresh();
  const newer = context.refresh();
  assert.strictEqual(pending.length, 6);

  pending[3].resolve([{id: 7, updated_at: "v2"}]);
  pending[4].resolve({counts: {}});
  pending[5].resolve([]);
  await newer;
  assert.strictEqual(state.items[0].updated_at, "v2");

  pending[0].resolve([{id: 7, updated_at: "v1"}]);
  pending[1].resolve({counts: {}});
  pending[2].resolve([]);
  await older;
  assert.strictEqual(state.items[0].updated_at, "v2", "resposta antiga não pode sobrescrever a nova");
}

(async () => {
  await testPendingStateAndDoubleSave();
  await testSuccessfulPatchUsesTopLevelApiVersionWhenRefreshFails();
  await testConflictUsesDedicatedLatestFetch();
  await testConflictFetchFailureDoesNotShowStaleComparison();
  await testOutOfOrderRefresh();
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
