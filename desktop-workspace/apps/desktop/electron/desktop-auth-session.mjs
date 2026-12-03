import { randomUUID } from "node:crypto";
import { chmod, mkdir, readFile, rename, rm, writeFile } from "node:fs/promises";
import path from "node:path";

async function writeProtected(filePath, encrypted) {
  await mkdir(path.dirname(filePath), { recursive: true });
  const temporary = `${filePath}.${process.pid}.${randomUUID()}.tmp`;
  try {
    await writeFile(temporary, encrypted, { mode: 0o600 });
    await chmod(temporary, 0o600).catch(() => undefined);
    await rename(temporary, filePath);
    await chmod(filePath, 0o600).catch(() => undefined);
  } finally {
    await rm(temporary, { force: true }).catch(() => undefined);
  }
}

export function createDesktopAuthSessionStore({ filePath, loadSafeStorage, platform = process.platform }) {
  async function storage() {
    const safeStorage = loadSafeStorage();
    if (!safeStorage || !(await safeStorage.isAsyncEncryptionAvailable())) {
      throw new Error("Operating-system secure storage is unavailable for UniEmployee sign-in.");
    }
    if (platform === "linux" && safeStorage.getSelectedStorageBackend() === "basic_text") {
      throw new Error("A secure Linux password store is required for UniEmployee sign-in.");
    }
    return safeStorage;
  }

  return {
    async read() {
      const safeStorage = await storage();
      try {
        const encrypted = await readFile(filePath);
        const decrypted = await safeStorage.decryptStringAsync(encrypted);
        return JSON.parse(decrypted.result);
      } catch (error) {
        if (error?.code === "ENOENT") return null;
        if (error instanceof SyntaxError) return null;
        throw error;
      }
    },
    async write(value) {
      const safeStorage = await storage();
      const serialized = JSON.stringify(value);
      await writeProtected(filePath, await safeStorage.encryptStringAsync(serialized));
      return true;
    },
    async clear() {
      await rm(filePath, { force: true });
      return true;
    },
  };
}
