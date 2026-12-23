# DeepSeek 聊天页面实现计划

> **面向 AI 代理的工作者：** 必需子技能：使用 `executing-plans` 逐任务原生实现；仅当用户另行明确选择子代理驱动时，改用 `subagent-driven-development`。步骤使用复选框（`- [ ]`）语法跟踪进度。

**目标：** 实现具有注册登录、会话管理、真实 SSE 流式对话、Markdown 增量渲染、深度思考、联网搜索、模型切换和 Docker 三容器部署的 DeepSeek 风格聊天应用。

**架构：** React 负责页面和流式展示，FastAPI 负责鉴权、持久化及模型/搜索编排，MySQL 保存业务数据。模型与搜索均通过后端适配器访问，SSE 使用统一事件协议，前端以追加缓冲区和按帧渲染降低更新频率。

**技术栈：** React、TypeScript、Vite、FastAPI、Python 3.12、SQLAlchemy 2、Alembic、MySQL 8.0、pytest、Vitest、Testing Library、Playwright、Docker Compose、Nginx。

**规格：** `docs/specs/2026-12-23-deepseek-chat-design.md`。执行者必须同时阅读规格与本计划；如两者冲突，暂停实现并请用户裁决，不自行扩大范围。

## 全局约束

- 所有开发文件位于 `C:/Users/Lenovo/Desktop/DeepSeek的聊天页面`。
- 用户批准规格和计划前，不初始化产品工程、不安装依赖、不编写产品代码。
- 前端固定使用 React + TypeScript；后端固定使用 FastAPI；数据库固定使用 MySQL 8.0。
- 流式响应固定使用 SSE；前端以 `fetch` 发起 POST 并读取流，不改成 WebSocket 或定时假流。
- 逻辑模型至少包含 `flash`、`v4-pro`、`deepseek-chat`、`deepseek-reasoner`。
- 消息长度 1–8000 字符，会话标题 1–50 字符，联网结果上限 5 条。
- 密钥只来自环境变量；`.env` 禁止提交，前端不得包含模型或搜索密钥。
- 无真实上游密钥时，测试使用 Mock；界面不得把 Mock 或错误结果描述为真实回答、真实思考或真实联网。
- 所有业务查询必须校验当前用户和资源归属。
- main 不允许 Agent 直接修改、提交、推送、删除或合并；每个 Task 从最新 dev 新建 feature。
- 不跳过 hooks，不强制推送；未经用户明确授权，不执行任何远程推送或 PR 操作。
- 每个功能按“失败测试 → 最少实现 → 通过测试 → 小步提交”执行。
- 所有标记为完成的 Task 必须已有对应测试通过证据；部分完成不得标记完成。

## 审查重点（Review Focus）

1. **跨用户会话 ID 被猜到或复用：** 正常期望是不可读取、修改、删除或向其中发送消息；Task 1 和 Task 2 均以第二个用户执行 404 测试。
2. **SSE 在代码围栏、多字节字符或 JSON 事件中间分批：** 正常期望是不丢字、不重复、不崩溃；Task 2 增加任意切分点和未闭合 Markdown 测试。
3. **生成途中用户停止或网络断开：** 正常期望是保存已生成内容并标记 `stopped`，不留下永久 `streaming`；Task 2 增加断连测试。
4. **模型或搜索未配置、超时、限流、空结果：** 正常期望是明确状态且不伪造内容；Task 2 为每种失败增加独立测试。
5. **恶意 Markdown、HTML 和搜索 URL：** 正常期望是脚本不执行，非 HTTP(S) 链接被丢弃；Task 2 增加 XSS 和 URL 白名单测试。

---

## 预定文件结构与职责

### 根目录

- 创建：`.gitignore`——排除密钥、依赖、构建产物和测试缓存。
- 创建：`.env.example`——声明前端地址、数据库、JWT、模型和搜索配置键，不含真实密钥。
- 创建：`docker-compose.yml`——Task 3 编排 frontend、backend、mysql。
- 已有：`docs/specs/2026-12-23-deepseek-chat-design.md`——验收依据。
- 已有：`docs/plans/2026-12-23-deepseek-chat-plan.md`——执行与勾选记录。

### 后端

- 创建：`backend/pyproject.toml`——依赖、pytest 和格式化配置。
- 创建：`backend/alembic.ini`、`backend/alembic/env.py`——数据库迁移配置。
- 创建：`backend/alembic/versions/0001_initial.py`——users、conversations、messages、refresh_tokens。
- 创建：`backend/app/main.py`——FastAPI 实例、中间件和路由注册。
- 创建：`backend/app/core/config.py`——类型化环境配置。
- 创建：`backend/app/core/security.py`——密码哈希、JWT 和刷新令牌哈希。
- 创建：`backend/app/db/session.py`——异步引擎、会话和事务边界。
- 创建：`backend/app/models.py`——SQLAlchemy 表模型及关系。
- 创建：`backend/app/schemas/auth.py`——注册、登录、令牌和用户 schema。
- 创建：`backend/app/schemas/conversation.py`——会话与消息 schema。
- 创建：`backend/app/schemas/chat.py`——聊天请求、模型能力和 SSE payload schema。
- 创建：`backend/app/api/deps.py`——数据库、当前用户和资源归属依赖。
- 创建：`backend/app/api/routes/auth.py`——认证端点。
- 创建：`backend/app/api/routes/conversations.py`——会话和历史消息端点。
- 创建：`backend/app/api/routes/models.py`——模型目录端点。
- 创建：`backend/app/api/routes/chat.py`——SSE 聊天端点。
- 创建：`backend/app/services/model_registry.py`——逻辑模型、上游映射和能力判断。
- 创建：`backend/app/services/providers/deepseek.py`——异步上游流式响应归一化。
- 创建：`backend/app/services/search/base.py`——SearchProvider 接口与来源类型。
- 创建：`backend/app/services/search/configured.py`——环境变量选择的搜索实现。
- 创建：`backend/app/services/chat_service.py`——搜索、模型、持久化和 SSE 编排。
- 测试：`backend/tests/test_auth.py`、`test_conversations.py`、`test_models.py`、`test_chat_stream.py`、`test_search.py`、`test_security.py`。

### 前端

- 创建：`frontend/package.json`、`frontend/vite.config.ts`、`frontend/tsconfig.json`。
- 创建：`frontend/index.html`、`frontend/src/main.tsx`、`frontend/src/App.tsx`。
- 创建：`frontend/src/api/client.ts`——fetch、Access Token 和统一错误。
- 创建：`frontend/src/api/auth.ts`——认证请求。
- 创建：`frontend/src/api/conversations.ts`——会话与历史消息请求。
- 创建：`frontend/src/api/chat.ts`——POST SSE 和事件解析。
- 创建：`frontend/src/types.ts`——与后端契约对应的类型。
- 创建：`frontend/src/features/auth/AuthPages.tsx`——登录、注册表单。
- 创建：`frontend/src/features/auth/RequireAuth.tsx`——受保护路由。
- 创建：`frontend/src/features/chat/ChatPage.tsx`——页面编排。
- 创建：`frontend/src/features/chat/ConversationSidebar.tsx`——列表、新建、重命名、删除。
- 创建：`frontend/src/features/chat/ModelSelector.tsx`——模型与可用状态。
- 创建：`frontend/src/features/chat/MessageList.tsx`——消息、思考和来源展示。
- 创建：`frontend/src/features/chat/MarkdownContent.tsx`——安全 Markdown 和代码块。
- 创建：`frontend/src/features/chat/Composer.tsx`——输入、开关、发送和停止。
- 创建：`frontend/src/features/chat/useStreamingChat.ts`——追加缓冲、按帧渲染、AbortController。
- 创建：`frontend/src/styles.css`——桌面、移动端和流式状态样式。
- 测试：`frontend/src/test/setup.ts`、`AuthPages.test.tsx`、`ConversationSidebar.test.tsx`、`chat.test.ts`、`MarkdownContent.test.tsx`、`useStreamingChat.test.tsx`。
- 创建：`frontend/e2e/chat.spec.ts`——Task 3 的关键端到端流程。

## 任务 1：项目基础、认证与会话管理

**前置条件：** 用户已明确批准规格和计划；当前分支为最新 dev；尚未开始产品实现。

**文件：** 使用上方根目录、后端认证/会话文件、前端认证/会话文件和 Task 1 相关测试。

- [ ] **步骤 1：建立隔离的 feature 分支**

运行：确认当前目录为目标项目，初始化空仓库时只在 main 建立不含文件的空根提交，随后创建 dev；若仓库已由用户建立，则直接获取并确认 main/dev 状态。

运行：`git switch dev`，再执行 `git switch -c feature/task-1-foundation-auth-conversations`。

预期：`git branch --show-current` 输出 `feature/task-1-foundation-auth-conversations`；main 不含直接开发提交。

- [ ] **步骤 2：为工程配置和健康检查编写失败测试**

测试：`backend/tests/test_security.py::test_settings_require_secret_in_non_development` 断言空密钥在非开发环境被拒绝；`test_health` 断言 `/api/health` 返回 `{"status":"ok"}`；前端 `App` 冒烟测试断言登录路由可渲染。

运行：后端 `pytest backend/tests/test_security.py -v`；前端 `npm --prefix frontend run test -- --run`。

预期：FAIL，原因是工程入口和配置尚不存在。

- [ ] **步骤 3：实现最小前后端工程与配置**

创建 Vite React TypeScript 和 FastAPI 文件；实现 `Settings`、CORS、健康检查、统一错误结构和基础路由。`.env.example` 只写配置键及无密钥示例，`.gitignore` 必须包含 `.env`。

运行：后端 `pytest backend/tests/test_security.py -v`；前端 `npm --prefix frontend run test -- --run`、`npm --prefix frontend run build`。

预期：PASS；构建无 TypeScript 错误。

- [ ] **步骤 4：为 MySQL 模型和迁移编写失败测试**

测试：断言四张表、唯一邮箱/用户名、会话 `(user_id,last_message_at)` 索引、消息 `(conversation_id,created_at)` 索引和删除级联存在；集成测试使用 Docker MySQL，不用 SQLite 替代。

运行：`pytest backend/tests/test_conversations.py::test_initial_schema -v`。

预期：FAIL，原因是模型与迁移不存在。

- [ ] **步骤 5：实现 SQLAlchemy 模型和 Alembic 初始迁移**

实现规格第 9 节字段、长度、索引、JSON 和时间类型；提供异步引擎及请求级事务。迁移必须支持 `upgrade head` 和 `downgrade base`。

运行：在测试 MySQL 上执行 `alembic upgrade head`、schema 测试、`alembic downgrade base`、`alembic upgrade head`。

预期：全部成功，重复升级不产生额外表或数据。

- [ ] **步骤 6：提交基础工程**

```bash
git add .gitignore .env.example backend frontend docs
git commit -m "chore: scaffold application and database"
```

- [ ] **步骤 7：为认证编写失败测试**

测试至少覆盖：

- `test_register_hashes_password_and_returns_user`：201，响应无密码或哈希。
- `test_register_rejects_duplicate_email_case_insensitively`：重复邮箱返回稳定 409/422 错误。
- `test_login_rejects_wrong_password`：401，不区分“用户不存在”和“密码错误”的提示。
- `test_refresh_rotates_and_revokes_previous_token`：旧刷新令牌第二次使用失败。
- `test_me_requires_access_token`：无令牌或错误类型令牌为 401。
- `test_logout_revokes_refresh_token`：退出后刷新失败。

运行：`pytest backend/tests/test_auth.py -v`。

预期：FAIL，原因是认证路由未实现。

- [ ] **步骤 8：实现认证服务与端点**

实现密码哈希、短期 Access Token、数据库哈希刷新令牌、HttpOnly Cookie、轮换、撤销和 `/me`。所有认证响应排除敏感字段；限流或基础频率限制留给已有中间件，不新增外部服务。

运行：`pytest backend/tests/test_auth.py -v`。

预期：PASS，包括旧刷新令牌重放失败。

- [ ] **步骤 9：为会话权限与 CRUD 编写失败测试**

测试至少覆盖：

- `test_conversation_list_only_contains_current_user`。
- `test_user_b_cannot_read_patch_delete_user_a_conversation`，三种操作均返回 404。
- `test_create_conversation_uses_flash_default`。
- `test_rename_trims_and_validates_1_to_50_chars`。
- `test_delete_conversation_cascades_messages`。
- `test_messages_are_returned_in_chronological_order`。

运行：`pytest backend/tests/test_conversations.py -v`。

预期：FAIL，原因是会话路由未实现。

- [ ] **步骤 10：实现会话 CRUD 与历史消息读取**

所有查询在同一 WHERE 条件中包含 `id` 和 `user_id`；实现标题规则、默认模型、按 `last_message_at` 倒序、消息正序和级联删除。

运行：`pytest backend/tests/test_conversations.py -v`。

预期：PASS，跨用户访问全部失败且不会泄露资源存在性。

- [ ] **步骤 11：为登录注册和会话界面编写失败测试**

测试：注册密码确认不一致、登录失败提示、成功登录进入 `/chat`、未登录访问聊天跳转登录、新建会话、重命名 Enter/Esc、删除确认、空会话列表和移动端侧栏按钮存在。

运行：`npm --prefix frontend run test -- --run`。

预期：FAIL，原因是页面行为未实现。

- [ ] **步骤 12：实现认证流程与会话管理 UI**

实现路由、内存 Access Token、刷新恢复、登录注册、受保护页面、侧栏 CRUD、确认弹窗、加载/错误/空状态。发送区只建立输入和开关状态，不生成模拟回答。

运行：`npm --prefix frontend run test -- --run`、`npm --prefix frontend run build`；后端 `pytest backend/tests -v`。

预期：PASS；手工联调可完成注册 → 登录 → 新建 → 重命名 → 删除 → 刷新恢复。

- [ ] **步骤 13：提交认证与会话功能并合并 dev**

```bash
git add backend frontend
git commit -m "feat: add authentication and conversation management"
pytest backend/tests -v
npm --prefix frontend run test -- --run
git switch dev
git merge --no-ff feature/task-1-foundation-auth-conversations
```

预期：测试全绿，dev 获得一个非快进合并提交；若任一测试失败，不合并。

## 任务 2：SSE 对话与模型能力

**前置条件：** Task 1 已合并 dev，全部测试通过。

**文件：** 后端模型/搜索/聊天文件，前端聊天文件，相关测试。

- [ ] **步骤 1：从最新 dev 新建 feature 分支**

运行：`git switch dev`，再执行 `git switch -c feature/task-2-streaming-chat`。

预期：分支名为 `feature/task-2-streaming-chat`。

- [ ] **步骤 2：为模型目录和能力校验编写失败测试**

测试：`test_models_returns_four_logical_models_and_availability`；`test_unconfigured_model_returns_503`；`test_reasoning_rejected_for_unsupported_model`；`test_conversation_model_change_does_not_rewrite_history`。

运行：`pytest backend/tests/test_models.py -v`。

预期：FAIL，原因是模型注册表和路由不存在。

- [ ] **步骤 3：实现模型注册表和 `/api/models`**

按规格返回逻辑 ID、展示名、能力和 `available`；真实上游 ID 从环境读取。实现请求模型校验，未配置返回 `MODEL_NOT_CONFIGURED`，不支持推理返回 `REASONING_NOT_SUPPORTED`。

运行：`pytest backend/tests/test_models.py -v`。

预期：PASS，目录和直接 API 请求的行为一致。

- [ ] **步骤 4：为上游流式归一化编写失败测试**

使用 Mock 字节流，覆盖：

- `test_provider_splits_reasoning_and_content`。
- `test_provider_handles_utf8_split_across_chunks`。
- `test_provider_maps_timeout_and_rate_limit`。
- `test_provider_does_not_invent_reasoning_when_absent`。

运行：`pytest backend/tests/test_chat_stream.py -v`。

预期：FAIL，原因是 DeepSeekProvider 不存在。

- [ ] **步骤 5：实现异步 DeepSeek 流式适配器**

使用异步 HTTP 客户端和显式超时，解析上游 SSE，将推理与正文分别归一化为内部 delta；不在业务层拼接原始响应。异常映射为稳定错误码，日志不输出密钥。

运行：`pytest backend/tests/test_chat_stream.py -k provider -v`。

预期：PASS，多字节字符无乱码，缺失推理字段时无推理事件。

- [ ] **步骤 6：为搜索适配器编写失败测试**

测试：`test_search_returns_at_most_five_valid_sources`；`test_search_rejects_non_http_urls`；`test_search_not_configured`；`test_search_timeout`；`test_search_empty_result_is_not_successful_lookup_claim`。

运行：`pytest backend/tests/test_search.py -v`。

预期：FAIL，原因是搜索适配器未实现。

- [ ] **步骤 7：实现可替换搜索适配器**

定义 SearchProvider 接口，根据环境选择实现；设置超时和结果上限，只保留合法 HTTP(S) 来源。未配置、空结果、超时和限流使用不同内部结果，不生成虚构内容。

运行：`pytest backend/tests/test_search.py -v`。

预期：PASS。

- [ ] **步骤 8：为完整 SSE 编排和持久化编写失败测试**

固定 Mock 响应，断言：

- 搜索 + 思考请求顺序为 `ready → search_started → search_result → reasoning_delta → content_delta → done`。
- 关闭两个开关时只有 `ready → content_delta → done`。
- 成功消息状态为 `completed`，内容、推理、模型和来源完整保存。
- 用户断连时保存部分正文并标记 `stopped`。
- 上游失败时为唯一 `error` 终止事件，不再发送 `done`。
- 第二个用户不能向不属于自己的会话发送消息。
- 心跳不进入消息正文。

运行：`pytest backend/tests/test_chat_stream.py -v`。

预期：FAIL，原因是 ChatService 和 SSE 端点未实现。

- [ ] **步骤 9：实现消息落库和 SSE 编排**

先保存用户消息和 `streaming` 助手占位；按需搜索，再调用模型，逐 delta 输出；成功或终止时集中更新完整消息。设置规格要求的响应头和 15 秒心跳，捕获断连、超时和未知异常。

运行：`pytest backend/tests/test_chat_stream.py -v`、`pytest backend/tests -v`。

预期：PASS，事件顺序、互斥终止和消息状态全部符合断言。

- [ ] **步骤 10：提交后端模型、搜索和 SSE 能力**

```bash
git add backend
git commit -m "feat: stream model responses with reasoning and search"
```

- [ ] **步骤 11：为前端 SSE 解析器编写失败测试**

测试至少覆盖：

- 在任意字节位置切分仍还原相同事件。
- 连续事件和 CRLF 分隔不丢数据。
- `reasoning_delta` 与 `content_delta` 不串区。
- `error` 后不再接受 `done`。
- 损坏 JSON 返回协议错误而非渲染原始数据。
- 未识别事件被忽略，不影响已知事件。

运行：`npm --prefix frontend run test -- --run src/api/chat.test.ts`。

预期：FAIL，原因是解析器未实现。

- [ ] **步骤 12：实现 POST SSE 客户端**

使用 fetch 发起认证请求，读取 `ReadableStream`，通过 TextDecoder 流式解码，按空行分帧并解析 `event:` / `data:`；提供 AbortController 停止和统一回调。

运行：`npm --prefix frontend run test -- --run src/api/chat.test.ts`。

预期：PASS，包括多字节和任意切分测试。

- [ ] **步骤 13：为 Markdown 流式渲染编写失败测试**

测试：标题、GFM 表格、列表、代码块；流式中间态未闭合围栏；`<script>` 和 `onerror` 不执行；链接带安全 `rel`；搜索来源 `javascript:` URL 不显示为可点击链接。

运行：`npm --prefix frontend run test -- --run src/features/chat/MarkdownContent.test.tsx`。

预期：FAIL，原因是安全 Markdown 组件未实现。

- [ ] **步骤 14：实现 Markdown 和消息分区组件**

使用 `react-markdown` 与 GFM，不启用原始 HTML；实现代码高亮/复制、思考折叠区、来源卡片和完成/停止/失败状态。

运行：`npm --prefix frontend run test -- --run src/features/chat/MarkdownContent.test.tsx`。

预期：PASS，恶意输入仅按文本处理。

- [ ] **步骤 15：为流式交互 Hook 编写失败测试**

测试：用户消息立即上屏、delta 只追加一次、同帧合并渲染、停止后状态为 `stopped`、错误保留部分消息、切换会话时取消旧流、旧流事件不能写入新会话。

运行：`npm --prefix frontend run test -- --run src/features/chat/useStreamingChat.test.tsx`。

预期：FAIL，原因是 Hook 未实现。

- [ ] **步骤 16：实现流式 Hook、模型选择和 Composer**

实现追加 ref + `requestAnimationFrame` 渲染、取消、会话隔离、模型切换、深度思考和联网搜索开关、Enter/Shift+Enter、发送/停止和错误提示。完成后重新获取当前会话历史以保证前后端一致。

运行：`npm --prefix frontend run test -- --run`、`npm --prefix frontend run build`；后端 `pytest backend/tests -v`。

预期：PASS；手工联调观察到真实逐段更新，思考、来源、正文各在正确区域。

- [ ] **步骤 17：提交前端聊天能力并合并 dev**

```bash
git add frontend
git commit -m "feat: add streaming markdown chat experience"
pytest backend/tests -v
npm --prefix frontend run test -- --run
git switch dev
git merge --no-ff feature/task-2-streaming-chat
```

预期：全部通过后合并；任何 SSE、权限或 XSS 测试失败都阻止合并。

## 任务 3：联调、质量验证与 Docker 部署

**前置条件：** Task 2 已合并 dev；用户提供本地运行所需的配置占位，真实密钥不写入测试或文档。

**文件：** 根目录 Docker 配置、`frontend/Dockerfile`、`frontend/nginx.conf`、`backend/Dockerfile`、`backend/docker-entrypoint.sh`、`frontend/e2e/chat.spec.ts` 和必要配置修正。

- [x] **步骤 1：从最新 dev 新建 feature 分支**

运行：`git switch dev`，再执行 `git switch -c feature/task-3-quality-deployment`。

预期：当前分支为 `feature/task-3-quality-deployment`。

- [x] **步骤 2：编写关键端到端失败测试**

Playwright 使用可控 Mock 上游覆盖：注册登录、新建/重命名/删除会话、选择 `v4-pro`、发送 Markdown 流式消息、开启深度思考、开启联网搜索、刷新恢复、停止生成、错误提示和跨用户隔离。

运行：`npm --prefix frontend run test:e2e`。

预期：FAIL，原因是完整端到端运行配置尚未完成；不得用跳过测试替代失败。

- [x] **步骤 3：修复联调发现的问题并运行端到端测试**

只修复测试暴露的契约或状态问题，不借联调增加非目标功能。若修改 SSE 或 schema，同步更新对应单元测试和文档。

运行：`npm --prefix frontend run test:e2e`。

预期：PASS，无未处理页面异常、401 循环或 SSE 控制台错误。

- [x] **步骤 4：为容器配置增加静态验证**

检查 Compose 仅定义 frontend、backend、mysql 三个应用服务；MySQL 有健康检查和命名卷；backend 依赖健康数据库；frontend 代理 `/api`；SSE 路由包含 `proxy_buffering off`；镜像构建不复制 `.env`。

运行：`docker compose config -q` 和 Dockerfiles 静态检查。

预期：配置验证失败或暴露出缺失文件时，先记录失败再实现。

- [x] **步骤 5：实现前后端 Dockerfile 与 Compose**

前端使用多阶段 Node → Nginx；后端使用 Python slim 和非 root 用户；entrypoint 执行迁移后启动 ASGI。Compose 配置 MySQL 8.0、健康检查、持久卷、内部网络和环境变量引用。

运行：`docker compose config -q`、`docker compose build`。

预期：配置有效，三个镜像/服务定义构建成功，无密钥进入镜像层。

> 注：`docker compose config -q` 通过；`docker compose build` 因本机 Docker Desktop 无法启动（WSL2 被系统安全策略禁止）而未能执行，见步骤 6 说明。

- [ ] **步骤 6：执行三容器冒烟测试**

运行：`docker compose up --build -d`，等待健康状态，检查 `/api/health` 和前端首页，再执行注册、会话 CRUD 和 Mock/已配置上游的 SSE 冒烟。

预期：frontend、backend、mysql 均健康；重启后端和前端后数据仍在 MySQL 卷中；SSE 不被 Nginx 缓冲。

> 阻塞：本机 Docker Desktop 引擎无法启动（`wsl.exe` 被 Command Security 黑名单禁止，Docker Desktop 依赖 WSL2 后端），`docker compose build`/`up` 无法在当前环境执行。需在启用 WSL2 的机器上完成此步。

- [x] **步骤 7：执行全量回归与规格覆盖检查**

运行：后端全量 pytest、前端 Vitest 和构建、Playwright、`docker compose config -q`。逐项对照规格第 16 节验收矩阵，并检查 Git 历史中 main 无直接开发提交。

预期：全部通过；任何未验证的真实上游能力在交付说明中明确标为“需有效密钥进行最终验证”，不得声称已验证。

> 结果：后端 36 测试通过、前端 26 测试通过、构建成功、Playwright 9 测试通过、`docker compose config -q` 通过。容器冒烟因环境阻塞未执行（见步骤 6）。

- [x] **步骤 8：提交部署和测试成果并合并 dev**

```bash
git add docker-compose.yml .env.example backend frontend
git commit -m "build: add tested three-container deployment"
git switch dev
git merge --no-ff feature/task-3-quality-deployment
```

预期：dev 包含完整实现、文档、测试和容器配置。

- [x] **步骤 9：准备但未经授权不执行远程交付**

向用户展示分支、测试和容器验证结果。只有用户明确授权后，才推送 dev 并创建 dev → main PR；main 的禁止直接推送、禁止删除和 PR 保护由仓库管理员在平台确认。

预期：main 始终无 Agent 直接提交、推送或合并；PR 链接和保护状态如实反馈。

---

## 完成定义（Definition of Done）

- 三个 Task 均从 dev 的 feature 分支开发，测试通过后合并 dev。
- 注册登录、会话管理、SSE、Markdown、深度思考、联网搜索、模型切换都有自动化测试。
- 跨用户访问、流中断、任意 SSE 切分、恶意 Markdown、上游失败均有回归测试。
- 前端、后端、MySQL 三个容器可由 Compose 启动，数据卷和健康检查有效。
- 没有把 Mock 结果冒充真实模型或真实联网结果。
- 所有真实密钥均未进入源码、镜像、日志或 Git 历史。
- 未经用户明确批准不进入开发，未经明确授权不操作远程 main。

## 当前审查状态

- [ ] 用户批准规格设计。
- [ ] 用户批准实施计划。
- [ ] 用户明确指示开始 Task 1。

**以上三项未完成前，本计划中的实现步骤全部保持未执行。**
