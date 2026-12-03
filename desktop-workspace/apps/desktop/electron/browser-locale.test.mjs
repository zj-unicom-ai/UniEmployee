import assert from "node:assert/strict";
import test from "node:test";

import { browserAcceptLanguage, installBrowserAcceptLanguage } from "./browser-locale.mjs";

test("built-in browser requests prefer the app language and default to Simplified Chinese", () => {
  let listener;
  const setLocale = installBrowserAcceptLanguage({
    onBeforeSendHeaders(filter, nextListener) {
      assert.deepEqual(filter, { urls: ["http://*/*", "https://*/*"] });
      listener = nextListener;
    },
  });
  const requestHeaders = (headers = {}) => {
    let result;
    listener({ requestHeaders: headers }, (value) => { result = value.requestHeaders; });
    return result;
  };

  assert.equal(requestHeaders({ Accept: "text/html" })["Accept-Language"], "zh-CN,zh;q=0.9,en;q=0.8");
  assert.equal(setLocale("en"), true);
  assert.deepEqual(requestHeaders({ "accept-language": "fr", Accept: "text/html" }), {
    Accept: "text/html",
    "Accept-Language": "en-US,en;q=0.9",
  });
  assert.equal(setLocale("unsupported"), false);
  assert.equal(requestHeaders()["Accept-Language"], "en-US,en;q=0.9");
  assert.equal(browserAcceptLanguage("pt-BR"), "pt-BR,pt;q=0.9,en;q=0.8");
  assert.equal(browserAcceptLanguage("unsupported"), null);
});
