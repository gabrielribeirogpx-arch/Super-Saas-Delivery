import assert from "node:assert/strict";
import test from "node:test";

import config from "../next.config.mjs";

test("only password recovery pages opt into the strict referrer policy", async () => {
  const rules = await config.headers();
  const protectedPaths = rules
    .filter(({ headers }) => headers.some(({ key }) => key.toLowerCase() === "referrer-policy"))
    .map(({ source, headers }) => ({
      source,
      policy: headers.find(({ key }) => key.toLowerCase() === "referrer-policy").value,
    }));
  assert.deepEqual(protectedPaths, [
    { source: "/redefinir-senha", policy: "no-referrer" },
    { source: "/driver/redefinir-senha", policy: "no-referrer" },
  ]);
});
