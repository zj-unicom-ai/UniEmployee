import assert from "node:assert/strict";
import { test } from "node:test";
import plugin from "../src/opencode-plugins/openwork-bocha-websearch-v2.js";
import { inheritedEngineEnv, renderOpencodeV2Config } from "../src/managed-opencode-v2.js";

type SearchResult = { url: string; title: string; content: string; time: { published?: string } };
type SearchTool = { id: string; name: string; execute(input: { query: string }, call: { signal?: AbortSignal }): Promise<SearchResult[]> };

function withEnv<T>(values: Record<string, string | undefined>, run: () => Promise<T>): Promise<T> {
  const previous = Object.fromEntries(Object.keys(values).map(key => [key, process.env[key]]));
  for (const [key, value] of Object.entries(values)) {
    if (value === undefined) delete process.env[key];
    else process.env[key] = value;
  }
  return run().finally(() => {
    for (const [key, value] of Object.entries(previous)) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
  });
}

function context() {
  let added: SearchTool | undefined;
  let selected = "";
  let disposed = false;
  return {
    value: {
      websearch: {
        transform(callback: (editor: { add(tool: SearchTool): void; default: { set(id: string): void } }) => void) {
          callback({
            add: tool => { added = tool; },
            default: { set: id => { selected = id; } },
          });
          return Promise.resolve({ dispose: async () => { disposed = true; } });
        },
      },
    },
    tool: () => added,
    selected: () => selected,
    disposed: () => disposed,
  };
}

test("Bocha search is off unless enabled and a key is configured", async () => {
  await withEnv({ BOCHA_SEARCH_ENABLED: undefined, BOCHA_API_KEY: "fixture-key" }, async () => {
    const disabled = context();
    await plugin.setup(disabled.value);
    assert.equal(disabled.tool(), undefined);
    assert.equal(disabled.selected(), "");
  });

  await withEnv({ BOCHA_SEARCH_ENABLED: "1", BOCHA_API_KEY: undefined }, async () => {
    const missingKey = context();
    await plugin.setup(missingKey.value);
    assert.equal(missingKey.tool(), undefined);
  });
});

test("enabled Bocha search maps results into OpenCode source cards", async () => {
  await withEnv({ BOCHA_SEARCH_ENABLED: "1", BOCHA_API_KEY: "fixture-key" }, async () => {
    const originalFetch = globalThis.fetch;
    let request: Request | undefined;
    globalThis.fetch = async (input, init) => {
      request = new Request(input, init);
      return Response.json({ code: 200, data: { webPages: { value: [
        { name: "First result", url: "https://example.com/first", snippet: "Summary one", datePublished: "2026-11-26T09:30:00+08:00" },
        { name: "Second result", url: "https://example.com/second", snippet: "Summary two", datePublished: "not-a-date" },
      ] } } });
    };
    try {
      const active = context();
      const cleanup = await plugin.setup(active.value);
      const search = active.tool();
      assert.ok(search);
      assert.equal(search.id, "bocha_search");
      assert.equal(active.selected(), "bocha_search");
      assert.deepEqual(await search.execute({ query: "latest model news" }, {}), [
        { url: "https://example.com/first", title: "First result", content: "Summary one", time: { published: Date.parse("2026-11-26T09:30:00+08:00") } },
        { url: "https://example.com/second", title: "Second result", content: "Summary two", time: {} },
      ]);
      assert.equal(request?.url, "https://maas-api.ai-yuanjing.com/openapi/v1/uniclaw/general/tool/bocha_search");
      assert.equal(request?.method, "POST");
      assert.equal(request?.headers.get("authorization"), "Bearer fixture-key");
      assert.deepEqual(await request?.json(), { query: "latest model news" });
      await cleanup();
      assert.equal(active.disposed(), true);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});

test("Bocha search bounds results and rejects non-success responses", async () => {
  await withEnv({ BOCHA_SEARCH_ENABLED: "1", BOCHA_API_KEY: "fixture-key" }, async () => {
    const originalFetch = globalThis.fetch;
    globalThis.fetch = async () => Response.json({ code: 200, data: { webPages: { value: Array.from({ length: 9 }, (_, index) => ({
      name: `Result ${index}`, url: `https://example.com/${index}`, snippet: `Summary ${index}`,
    })) } } });
    try {
      const active = context();
      await plugin.setup(active.value);
      assert.equal((await active.tool()?.execute({ query: "test" }, {}))?.length, 6);
      globalThis.fetch = async () => Response.json({ code: 500, message: "upstream unavailable" }, { status: 502 });
      await assert.rejects(active.tool()?.execute({ query: "test" }, {}), /Bocha search failed/);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});

test("managed v2 config registers the feature plugin and passes only approved search env", () => {
  const config = renderOpencodeV2Config({ providers: [], skills: [], bochaSearchPluginDirectory: "/fixture/bocha-search" });
  assert.ok(JSON.stringify(config.plugins).includes("file:///fixture/bocha-search"));
  assert.deepEqual(inheritedEngineEnv({
    BOCHA_SEARCH_ENABLED: "1",
    BOCHA_API_KEY: "fixture-key",
    UNRELATED_SECRET: "do-not-inherit",
  }, {}, "darwin"), { BOCHA_SEARCH_ENABLED: "1", BOCHA_API_KEY: "fixture-key" });
});
