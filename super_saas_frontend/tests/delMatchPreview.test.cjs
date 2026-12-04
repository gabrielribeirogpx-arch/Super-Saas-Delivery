const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const ts = require("typescript");

function renderPreview({ available, result, isError = false }) {
  const source = fs.readFileSync(new URL("../components/delivery/DelMatchPreview.tsx", `file://${__filename}`), "utf8");
  const code = ts.transpileModule(source, {
    compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS },
  }).outputText;
  const module = { exports: {} };
  const dependencies = {
    "@tanstack/react-query": {
      useQuery: () => ({ data: { preview_enabled: available }, isError }),
      useMutation: () => ({ data: result }),
    },
    "@/components/ui/button": { Button: (props) => React.createElement("button", props) },
    "@/lib/api": { api: {}, ApiError: class extends Error {} },
  };
  new Function("require", "module", "exports", code)(
    (name) => dependencies[name] ?? require(name), module, module.exports,
  );
  return renderToStaticMarkup(React.createElement(module.exports.DelMatchPreview, { orderId: 101, tenantId: 1 }));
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
