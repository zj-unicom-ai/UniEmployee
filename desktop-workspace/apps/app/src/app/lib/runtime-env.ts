export function isElectronRuntime() {
  return typeof window !== "undefined" && (window as Window).__OPENWORK_ELECTRON__ != null;
}

export function isDesktopRuntime() {
  return isElectronRuntime();
}

export const CLOUD_FEATURES_ENABLED = import.meta.env.VITE_ENABLE_CLOUD_FEATURES === "true";
