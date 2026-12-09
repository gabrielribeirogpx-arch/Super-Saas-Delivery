const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const ts = require("typescript");

function renderPreview({ available, result, sendEnabled = false, sendResult, state, isError = false }) {
  const source = fs.readFileSync(new URL("../components/delivery/DelMatchPreview.tsx", `file://${__filename}`), "utf8");
  const code = ts.transpileModule(source, {
    compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS },
  }).outputText;
  const module = { exports: {} };
  let mutation = 0;
  const dependencies = {
    "@tanstack/react-query": {
      useQuery: () => ({ data: { preview_enabled: available, dispatch_enabled: sendEnabled }, isError }),
      useMutation: () => ({ data: mutation++ === 0 ? result : sendResult }),
      useQueryClient: () => ({}),
    },
    "@/components/ui/button": { Button: (props) => React.createElement("button", props) },
    "@/lib/api": { api: {}, ApiError: class extends Error {} },
  };
  new Function("require", "module", "exports", code)(
    (name) => dependencies[name] ?? require(name), module, module.exports,
  );
  return renderToStaticMarkup(React.createElement(module.exports.DelMatchPreview, { orderId: 101, tenantId: 1, state }));
}

test("the preview button is absent when disabled, unresolved or in error", () => {
  assert.equal(renderPreview({ available: false }), "");
  assert.equal(renderPreview({}), "");
  assert.equal(renderPreview({ available: true, isError: true }), "");
});

test("the enabled component only renders validation and a blocked dispatch status", () => {
  const markup = renderPreview({ available: true, result: { preview_valid: true } });
  assert.match(markup, /<button[^>]+type="button"/);
  assert.match(markup, /Validar prévia Del Match/);
  assert.match(markup, /Prévia validada. Nenhuma entrega foi enviada/);
  assert.equal((markup.match(/<button/g) ?? []).length, 1);
});


test("send is offered only after preview when separately enabled", () => {
  assert.doesNotMatch(renderPreview({ available: true, sendEnabled: true }), /Entrega com Del Match/);
  assert.doesNotMatch(renderPreview({ available: true, result: { preview_valid: true } }), /Entrega com Del Match/);
  assert.match(renderPreview({ available: true, sendEnabled: true, result: { preview_valid: true } }),
    /Entrega com Del Match/);
  assert.equal(renderPreview({ available: true, sendEnabled: true, state: "pending" }), "");
});

test("registration reports requested or pending without claiming driver acceptance", () => {
  assert.match(renderPreview({ available: true, sendResult: { state: "requested" } }),
    /Solicitação enviada à Del Match/);
  assert.match(renderPreview({ available: true, sendResult: { state: "pending", reference: "fixture-reference" } }),
    /fixture-reference.*mesma loja/);
});
