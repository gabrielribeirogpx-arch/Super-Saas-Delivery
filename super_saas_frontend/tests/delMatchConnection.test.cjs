const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const ts = require("typescript");

const delMatchPath = "/minha-loja/integracoes/del-match";

function fixture(user, query) {
  const element = (tag) => ({ children, ...props }) => React.createElement(tag, props, children);
  const dependencies = {
    "next/link": { default: element("a") },
    "next/navigation": { usePathname: () => "/minha-loja/integracoes/ifood" },
    "@tanstack/react-query": { useQuery: () => query },
    "@/lib/api": { api: { get: () => assert.fail("network in connection screen") } },
    "@/lib/utils": { cn: (...args) => args.join(" ") },
    "@/hooks/use-session": { useSession: () => ({ data: user }) },
    "@/components/access-denied": { AccessDenied: () => "Acesso negado" },
    "@/components/ui/badge": { Badge: ({ children }) => React.createElement("span", null, children) },
    "@/components/ui/button": {
      Button: ({ asChild, variant, ...props }) => asChild ? props.children : React.createElement("button", props),
    },
    "@/components/ui/card": { Card: element("div"), CardContent: element("div") },
  };
  function load(relativePath) {
    const source = fs.readFileSync(path.join(__dirname, "..", relativePath), "utf8");
    const code = ts.transpileModule(source, {
      compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS },
    }).outputText;
    const module = { exports: {} };
    new Function("require", "module", "exports", code)(
      (name) => dependencies[name] ?? require(name), module, module.exports,
    );
    return module.exports;
  }
  dependencies["@/lib/authorization"] = load("lib/authorization.ts");
  dependencies["@/hooks/use-ifood-integration"] = load("hooks/use-ifood-integration.ts");
  dependencies["@/components/delmatch-code-enrollment"] = load("components/delmatch-code-enrollment.tsx");
  dependencies["@/components/integration-catalog"] = load("components/integration-catalog.tsx");
  const route = (segment) => renderToStaticMarkup(React.createElement(
    load(`app/(admin)/minha-loja/integracoes/${segment}page.tsx`).default,
  ));
  return {
    catalog: renderToStaticMarkup(React.createElement(dependencies["@/components/integration-catalog"].IntegrationCatalog)),
    details: route("del-match/"),
    sidebar: renderToStaticMarkup(React.createElement(
      load("components/integration-shortcuts.tsx").IntegrationShortcuts,
    )),
  };
}

test("catalog and direct route fail closed across stores even when another provider is connected", () => {
  const first = fixture({ id: 1, tenant_id: 10, role: "owner", active: true }, {
    isSuccess: true, data: { connection_status: "linked", merchant_id: "fixture-merchant" },
  });
  const second = fixture({ id: 2, tenant_id: 20, role: "admin", active: true }, { isError: true });
  for (const view of [first, second]) {
    assert.ok(view.catalog.includes(`href="${delMatchPath}"`));
    assert.match(view.details, /Salvar, trocar ou remover o código não envia entregas/);
    assert.doesNotMatch(view.details, /<(input|form)\b|Desconectar|fixture-merchant/);
    assert.doesNotMatch(view.sidebar, /Del Match|del-match/);
  }
  assert.match(first.sidebar, /aria-current="page".*iFood/);
  assert.match(second.catalog, /Não foi possível consultar/);
  assert.equal(second.sidebar, "");
});

test("restricted, inactive and unscoped users cannot open the catalog or the Del Match route", () => {
  for (const user of [
    undefined,
    { role: "operator", active: true, tenant_id: 10 },
    { role: "owner", active: false, tenant_id: 10 },
    { role: "admin", active: true },
  ]) {
    const view = fixture(user, {});
    assert.equal(view.catalog, "Acesso negado");
    assert.equal(view.details, "Acesso negado");
    assert.equal(view.sidebar, "");
  }
});
