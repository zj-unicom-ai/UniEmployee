import { expect, test } from "bun:test";
import { t } from "../src/i18n";

test("local settings navigation has Chinese labels", () => {
  for (const key of [
    "settings.local.ai_providers", "settings.local.preferences", "settings.local.permissions",
    "settings.local.keyboard_shortcuts", "settings.local.computer_use",
    "settings.tab_environment", "settings.tab_import", "settings.appearance_title",
    "claude_import.choose_export", "updates.current_version",
    "extensions.filter_connections", "extensions.filter_skills", "extensions.section_mac", "extensions.status_ready", "extensions.search_placeholder",
  ]) expect(t(key, "zh")).toMatch(/[\u4e00-\u9fff]/);
});

test("settings status counts and permission names interpolate in Chinese", () => {
  expect(t("settings.local.provider_count", { lng: "zh", count: 3 })).toBe("3 个模型服务");
  expect(t("settings.local.permissions_count", { lng: "zh", count: 1, total: 2 })).toBe("已开启 1 / 2 项");
  expect(t("settings.local.permission_turn_on", { lng: "zh", permission: "屏幕录制" })).toBe("请开启下方的屏幕录制权限。");
  expect(t("extensions.status_ready", "zh")).toBe("已就绪");
  expect(t("model_behavior.label_none", "zh")).toBe("无");
  expect(t("model_behavior.label_high", "zh")).toBe("高");
  expect(t("extensions.search_placeholder", "zh")).toBe("按名称筛选");
  expect(t("settings.environment.empty_body", "zh")).toContain("智能体和 MCP 服务");
});

test("explicit English settings remain available", () => {
  expect(t("settings.local.provider_count", { lng: "en", count: 3 })).toBe("3 providers");
  expect(t("claude_import.choose_export", "en")).toBe("Choose Claude export");
});
