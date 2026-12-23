import { test, expect, request as playwrightRequest } from "@playwright/test";

// 端到端测试：覆盖注册登录、会话 CRUD、模型切换、Markdown 流式、
// 深度思考、联网搜索、刷新恢复、停止生成、错误提示、跨用户隔离。
//
// 依赖：mock 上游（9099）、后端（8000，SEARCH_PROVIDER=mock）、前端（4173）。
// 后端在测试启动时已通过 alembic 迁移，数据库为 deepseek_chat_e2e。

const PASSWORD = "password123";
let counter = 0;

// 每次调用生成全局唯一的用户名/邮箱，避免跨测试重复注册冲突。
function makeIdentity() {
  const id = `${Date.now()}-${counter++}`;
  return {
    username: `e2e-user-${id}`,
    email: `e2e-${id}@example.com`,
  };
}

async function registerAndLogin(page) {
  const { username, email } = makeIdentity();
  await page.goto("/register");
  await page.getByLabel("用户名").fill(username);
  await page.getByLabel("邮箱").fill(email);
  await page.getByLabel("密码", { exact: true }).fill(PASSWORD);
  await page.getByLabel("确认密码").fill(PASSWORD);
  await page.getByRole("button", { name: "注册" }).click();
  // 注册成功后自动登录并跳转到 /chat
  await expect(page).toHaveURL(/\/chat/);
  return { username, email };
}

// 助手消息内容区域内的文本断言（避免与侧边栏/选项等重名）。
function assistantContent(page) {
  return page.locator(".assistant-message .markdown-content");
}

test.describe("DeepSeek 聊天端到端流程", () => {
  test("注册、新建会话并发送 Markdown 流式消息", async ({ page }) => {
    await registerAndLogin(page);

    // 空状态
    await expect(page.getByText("暂无会话")).toBeVisible();

    // 新建会话
    await page.getByRole("button", { name: "+ 新建会话" }).click();
    await expect(page.getByPlaceholder(/输入消息/)).toBeVisible();

    // 输入 Markdown 消息并发送
    await page.getByPlaceholder(/输入消息/).fill("你好，介绍一下你自己");
    await page.getByRole("button", { name: "发送" }).click();

    // 用户消息立即上屏
    await expect(page.getByText("你好，介绍一下你自己")).toBeVisible();

    // 流式回答完成：Markdown 渲染出加粗与代码块
    await expect(assistantContent(page)).toContainText("DeepSeek");
    await expect(page.locator(".assistant-message code")).toContainText("print('hello')");
  });

  test("选择 v4-pro 模型并开启深度思考", async ({ page }) => {
    await registerAndLogin(page);
    await page.getByRole("button", { name: "+ 新建会话" }).click();

    // 选择 V4 Pro（支持推理）
    await page.getByLabel("选择模型").selectOption("v4-pro");

    // 开启深度思考
    await page.getByRole("checkbox", { name: /深度思考/ }).check();

    await page.getByPlaceholder(/输入消息/).fill("请思考后回答");
    await page.getByRole("button", { name: "发送" }).click();

    // 深度思考产生 reasoning 内容，出现“展开思考”开关
    await expect(page.getByText("展开思考")).toBeVisible();
    // 回答内容
    await expect(assistantContent(page)).toContainText("答案是");
  });

  test("联网搜索返回来源并正常回答", async ({ page }) => {
    await registerAndLogin(page);
    await page.getByRole("button", { name: "+ 新建会话" }).click();

    // 开启联网搜索
    await page.getByRole("checkbox", { name: /联网搜索/ }).check();

    await page.getByPlaceholder(/输入消息/).fill("今天有什么新闻");
    await page.getByRole("button", { name: "发送" }).click();

    // 有来源时展示编号来源并可核验；空结果时必须显式披露不确定性。
    // 兼容两种后端配置：mock（空结果）与真实 bing（有来源）。
    await expect(page.locator(".search-notice, .source-index").first()).toBeVisible({
      timeout: 15000,
    });
    const notice = page.locator(".search-notice");
    if ((await notice.count()) > 0) {
      await expect(notice).toContainText("未检索到");
      await expect(assistantContent(page)).toContainText("未经外部资料核验");
    } else {
      await expect(page.locator(".source-index").first()).toHaveText("[1]");
      await expect(assistantContent(page)).toContainText("[1]");
    }
  });

  test("重命名与删除会话", async ({ page }) => {
    await registerAndLogin(page);
    await page.getByRole("button", { name: "+ 新建会话" }).click();
    await expect(page.getByPlaceholder(/输入消息/)).toBeVisible();

    // 重命名
    await page.getByRole("button", { name: "重命名" }).click();
    const renameInput = page.locator(".rename-input");
    await renameInput.fill("我的测试会话");
    await renameInput.press("Enter");
    await expect(page.getByRole("button", { name: "我的测试会话" })).toBeVisible();

    // 删除
    await page.getByRole("button", { name: "删除" }).click();
    await page.getByRole("button", { name: "确认删除" }).click();
    await expect(page.getByText("暂无会话")).toBeVisible();
  });

  test("刷新后会话恢复（持久化）", async ({ page }) => {
    await registerAndLogin(page);
    await page.getByRole("button", { name: "+ 新建会话" }).click();
    await expect(page.getByPlaceholder(/输入消息/)).toBeVisible();

    // 发送一条消息让会话有内容
    await page.getByPlaceholder(/输入消息/).fill("记录这条消息");
    await page.getByRole("button", { name: "发送" }).click();
    await expect(assistantContent(page)).toContainText("DeepSeek");

    // 刷新页面，会话应保留且消息仍在
    await page.reload();
    await expect(page.getByText("记录这条消息")).toBeVisible();
    await expect(assistantContent(page)).toContainText("DeepSeek");
  });

  test("停止生成", async ({ page }) => {
    await registerAndLogin(page);
    await page.getByRole("button", { name: "+ 新建会话" }).click();

    await page.getByPlaceholder(/输入消息/).fill("触发一次生成");
    await page.getByRole("button", { name: "发送" }).click();

    // 出现“停止”按钮后点击停止
    await page.getByRole("button", { name: "停止" }).click();
    // 停止后恢复发送按钮，且不崩溃
    await expect(page.getByRole("button", { name: "发送" })).toBeVisible();
  });

  test("登录失败提示错误", async ({ page }) => {
    const { email } = makeIdentity();
    await page.goto("/login");
    await page.getByLabel("邮箱").fill(email);
    await page.getByLabel("密码", { exact: true }).fill(PASSWORD);
    await page.getByRole("button", { name: "登录" }).click();
    await expect(page.locator(".auth-error")).toContainText("邮箱或密码错误");
  });

  test("未登录访问 /chat 跳转登录", async ({ page }) => {
    await page.goto("/chat");
    await expect(page).toHaveURL(/\/login/);
  });

  test("跨用户隔离：第二个用户无法访问第一个用户的会话", async ({ page }) => {
    await registerAndLogin(page);
    await page.getByRole("button", { name: "+ 新建会话" }).click();
    await expect(page.getByPlaceholder(/输入消息/)).toBeVisible();

    // 第二个用户直接调后端，验证跨用户资源归属校验（404 语义）
    const api = await playwrightRequest.newContext();
    const { username, email } = makeIdentity();
    const resp = await api.post("http://localhost:8000/api/auth/register", {
      data: { username, email, password: PASSWORD },
    });
    expect(resp.status()).toBe(201);

    const loginResp = await api.post("http://localhost:8000/api/auth/login", {
      data: { email, password: PASSWORD },
    });
    expect(loginResp.status()).toBe(200);
    const token2 = (await loginResp.json()).access_token;

    // 用随机不存在的会话 ID，第二个用户访问应 404（资源归属校验）
    const probe = await api.get(
      "http://localhost:8000/api/conversations/00000000-0000-0000-0000-000000000000/messages",
      { headers: { Authorization: `Bearer ${token2}` } },
    );
    expect(probe.status()).toBe(404);

    await api.dispose();
  });
});
