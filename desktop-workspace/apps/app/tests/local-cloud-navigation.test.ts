import { expect, test } from "bun:test";
import { isSettingsTabAllowed } from "../src/app/cloud/desktop-app-restrictions";
import type { SettingsTab } from "../src/app/types";
import { isLibrarySectionVisible } from "../src/react-app/domains/settings/library-sharing";

test("local release hides cloud settings while keeping local model and file settings", () => {
  const cloud: SettingsTab[] = ["cloud-account", "usage", "devices", "connect", "cloud-marketplaces", "cloud-providers"];
  const local: SettingsTab[] = ["ai", "permissions", "environment", "appearance", "general"];
  for (const tab of cloud) expect(isSettingsTabAllowed({ tab, checkRestriction: () => false })).toBe(false);
  for (const tab of local) expect(isSettingsTabAllowed({ tab, checkRestriction: () => false })).toBe(true);
});

test("local release keeps local library rows and hides cloud-backed library sections", () => {
  expect(isLibrarySectionVisible("mac", false)).toBe(true);
  expect(isLibrarySectionVisible("mine", false)).toBe(false);
  expect(isLibrarySectionVisible("openwork", false)).toBe(false);
  for (const section of ["mac", "mine", "openwork"] as const) {
    expect(isLibrarySectionVisible(section, true)).toBe(true);
  }
});
