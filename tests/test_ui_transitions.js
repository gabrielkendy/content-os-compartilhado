"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const source = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");
const line = source.split(/\r?\n/).find((entry) => entry.startsWith("function touchTransitions"));
assert.ok(line, "touchTransitions não encontrada no app.js");
const context = {};
vm.createContext(context);
vm.runInContext(line, context);
const targets = (status) => JSON.parse(JSON.stringify(context.touchTransitions(status))).map((entry) => entry.target);
assert.deepStrictEqual(targets("approved"), ["inbox", "rejected"]);
assert.deepStrictEqual(targets("ready_review"), ["ready_record", "approved", "rejected"]);
assert.deepStrictEqual(targets("ready_record"), ["published", "ready_review"]);
assert.deepStrictEqual(targets("published"), ["ready_record"]);
assert.deepStrictEqual(targets("inbox"), ["approved", "rejected"]);
assert.match(source, /data-action="to:\$\{entry\.target\}"/);
const perDayLine = source.split(/\r?\n/).find((entry) => entry.startsWith("function fmtViewsPerDay"));
const perDayContext = {safeNumber: (value) => Number.isFinite(Number(value)) && Number(value) >= 0 ? Number(value) : null, fmtViews: (value) => `${value} views`};
vm.createContext(perDayContext);
vm.runInContext(perDayLine, perDayContext);
assert.strictEqual(perDayContext.fmtViewsPerDay(0), "0/dia");
