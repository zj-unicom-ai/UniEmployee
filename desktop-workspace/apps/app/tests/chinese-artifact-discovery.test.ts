import { expect, test } from "bun:test";
import { deriveOpenTargets } from "../src/react-app/domains/session/artifacts/open-target";

test("Chinese file delivery replies enter artifact discovery with decoded local paths", () => {
  const targets = deriveOpenTargets([{
    id: "assistant-chinese-file",
    role: "assistant",
    parts: [{ type: "text", text: "已创建 [audit-sales.xlsx](/Users/wrg/UniEmployee%20Chat/audit-sales.xlsx)，包含销售额和合计公式。" }],
  }]);
  expect(targets).toContainEqual(expect.objectContaining({
    kind: "file", value: "/Users/wrg/UniEmployee Chat/audit-sales.xlsx", preview: "sheet",
  }));
});
