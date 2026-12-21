import { defineConfig } from "@playwright/test";

// The page talks to llama-server on the O1; tests mock that server, so no board is needed.
export default defineConfig({
  testDir: "tests",
  timeout: 20_000,
  fullyParallel: true,
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:8766",
    trace: "retain-on-failure",
    // Installed Google Chrome: no browser download needed (GitHub runners ship it too).
    channel: "chrome",
  },
  projects: [
    { name: "desktop", use: { viewport: { width: 1280, height: 800 } } },
    { name: "mobile", use: { viewport: { width: 390, height: 800 }, hasTouch: true } },
  ],
  webServer: {
    command: "python -m http.server 8766 --bind 127.0.0.1",
    url: "http://127.0.0.1:8766/chat.html",
    reuseExistingServer: false,
  },
});
