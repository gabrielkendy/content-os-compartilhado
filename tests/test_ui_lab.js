"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const appPath = path.join(__dirname, "..", "static", "app.js");
const source = fs.readFileSync(appPath, "utf8");
const lines = source.split(/\r?\n/);
const functionLine = (name) => {
  const line = lines.find((entry) => entry.startsWith(`function ${name}`));
  assert.ok(line, `${name} não encontrada no app.js`);
  return line;
};
const context = {
  esc: (value = "") => String(value).replace(/[&<>]/g, (char) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;"}[char])),
};
vm.createContext(context);
for (const name of ["labEvidenceNotice", "labScoreLabel", "labMethodLabel"]) {
  vm.runInContext(functionLine(name), context);
}
const noEvidence = {evidence: {available: false, message: "Evidência <insuficiente>"}, corpus_size: 99, method: "radar"};
const warning = context.labEvidenceNotice(noEvidence);
assert.match(warning, /lab-evidence warning/);
assert.match(warning, /Evidência &lt;insuficiente&gt;/);
assert.strictEqual(context.labEvidenceNotice({evidence: {available: true}}), "");
assert.strictEqual(context.labScoreLabel(noEvidence), "Heurística estrutural");
assert.match(context.labMethodLabel(noEvidence), /não usa sinais do radar/i);
assert.strictEqual(context.labScoreLabel({evidence: {available: true}}), "Pacote geral");
assert.match(context.labMethodLabel({evidence: {available: true}, corpus_size: 9, method: "método real"}), /9 vídeos.*método real/);
