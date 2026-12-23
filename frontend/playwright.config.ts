import { defineConfig, devices } from "@playwright/test";

// 端口约定：mock 上游 9099，后端 8000，前端 4173（vite preview）。
const FRONTEND_PORT = 4173;

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: `http://localhost:${FRONTEND_PORT}`,
    trace: "on-first-retry",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: [
    {
      // 1. Mock 上游模型服务
      command: "node ./e2e/mock-upstream.mjs",
      url: "http://localhost:9099/health",
      reuseExistingServer: !process.env.CI,
      timeout: 30_000,
    },
    {
      // 2. 后端（准备数据库 + 迁移 + uvicorn）
      command: "bash ./e2e/start-backend.sh",
      url: "http://localhost:8000/api/health",
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
    {
      // 3. 前端（vite preview，需先 build）
      command: `npm run build && npm run preview -- --port ${FRONTEND_PORT} --strictPort`,
      url: `http://localhost:${FRONTEND_PORT}`,
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
  ],
});
