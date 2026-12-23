# DeepSeek 聊天页面规格设计文档

- 文档日期：2026-12-23
- 项目目录：`C:/Users/Lenovo/Desktop/DeepSeek的聊天页面`
- 依据：`C:/Users/Lenovo/Desktop/2601B第一周周考技能试题.docx`
- 当前状态：**待用户审查**
- 实施门槛：**用户明确批准本规格与计划前，不初始化前后端工程、不安装依赖、不编写产品代码、不执行 Git 提交或推送。**

## 1. 项目意图

开发一套具备完整使用闭环的 DeepSeek 风格 Web 聊天应用。访客可以注册和登录；登录后可以管理自己的会话，选择模型，按需开启深度思考和联网搜索，并通过 SSE 实时查看思考状态、搜索状态和 Markdown 回答。

本项目既要以可运行、可验证的功能覆盖试题要求，也要保留清晰的分层、测试、GitFlow 和 Docker 部署证据，避免只做静态页面或模拟流式效果。

## 2. 目标、非目标与反目标

### 2.1 目标

1. 用户注册、登录、退出和受保护路由。
2. 当前用户的会话列表、新建会话、删除会话、重命名会话。
3. 选择模型并发送消息，后端通过 SSE 逐段返回回答。
4. Markdown 随流式内容增量渲染，支持标题、列表、表格、链接、引用和代码块。
5. 深度思考开关，展示模型接口实际返回的推理内容或状态。
6. 联网搜索开关，展示搜索状态、来源标题和可访问链接。
7. 至少提供 `Flash`、`V4 Pro`、`DeepSeek Chat`、`DeepSeek Reasoner` 四个逻辑模型入口；实际上游模型标识和可用性由后端环境变量配置。
8. 会话和消息持久化到 MySQL，刷新页面后仍可恢复。
9. 前后端自动化测试、关键流程联调、前后端 Dockerfile 和三容器 Docker Compose 编排。
10. 严格执行 main / dev / feature 的 GitFlow，禁止 Agent 直接修改、提交或推送 main。

### 2.2 非目标

- 文件或图片上传、语音输入、多模态理解。
- 会话分享、团队协作、后台管理、计费与额度系统。
- 消息重新生成、编辑历史、分支对话。
- 断线后的 SSE 序号续传；本期只保存已收到的部分内容并允许重新读取。
- 自行实现搜索引擎或训练模型。
- 在没有真实上游密钥时伪造模型回答、深度思考或搜索结果。

### 2.3 反目标

出现以下情况即视为交付失败：

- 绕过登录读取或修改其他用户的数据。
- 前端硬编码模型密钥或搜索密钥。
- 将整段回答用定时器假装成 SSE 流式响应。
- 把模型未返回的推理内容伪装成“深度思考”。
- 联网搜索失败时编造来源或链接。
- 流式 Markdown 使用未经限制的 HTML 注入，形成 XSS 风险。
- 直接向 main 提交或推送代码。
- Docker Compose 只启动部分服务，或依赖开发者本机未声明的服务。

## 3. 已确认约束

| 项目 | 决策 |
| --- | --- |
| 前端 | React + TypeScript + Vite |
| 后端 | FastAPI + Python 3.12 |
| 数据库 | MySQL 8.0，SQLAlchemy 2 + Alembic 迁移 |
| 流式协议 | SSE，POST 请求，前端使用 `fetch` + `ReadableStream`，不使用只支持 GET 的原生 EventSource |
| Markdown | `react-markdown` + `remark-gfm` + 代码高亮；不直接渲染原始 HTML |
| 后端模型调用 | OpenAI 兼容的异步 HTTP 适配器，真实流式读取上游 |
| 搜索 | 可替换的 SearchProvider 接口，首个实现使用环境变量配置的搜索服务 |
| 身份认证 | 密码哈希、JWT Access Token、刷新令牌轮换；令牌哈希存入 MySQL |
| 测试 | pytest / httpx、Vitest / Testing Library、Playwright 关键流程测试 |
| 部署 | 前端 Node 构建后交给 Nginx；后端独立镜像；MySQL 独立容器 |
| 密钥 | 仅通过 `.env` 注入，`.env` 不入库，只提交 `.env.example` |

## 4. 实现方案比较与推荐

### 方案 A：前后端分离 + 后端编排模型和搜索（推荐）

React 只负责交互、状态展示和 SSE 解析；FastAPI 负责鉴权、持久化、模型调用、搜索编排和 SSE 输出；MySQL 保存用户、会话、消息和刷新令牌。

优点：密钥不进入前端，权限边界清晰，SSE 可以统一落库，符合试题技术栈和 Docker 三容器要求。代价是需要维护明确的 SSE 协议和前后端联调测试。

### 方案 B：前端直连模型，后端只处理用户和会话

优点是后端较简单；缺点是模型密钥暴露、跨域和权限不可控，也无法可靠保存完整流式消息，因此不采用。

### 方案 B 的变体：WebSocket 替代 SSE

WebSocket 支持双向通信，但本题明确要求 SSE，而且聊天请求只需要“一次请求、服务端连续推送”，额外引入 WebSocket 会增加复杂度，因此不采用。

**本次采用方案 A。** 这是基于用户指定技术栈作出的设计决策，仍随本文档等待审查。

## 5. 总体架构

```mermaid
flowchart LR
    U[浏览器 React] -->|HTTP / JWT| A[FastAPI]
    U -->|POST SSE| A
    A -->|SQL| M[(MySQL)]
    A -->|流式模型请求| D[模型服务适配器]
    A -->|联网查询| S[搜索服务适配器]
    D -->|reasoning / content delta| A
    S -->|标题 / URL / 摘要| A
    A -->|SSE 事件| U
```

### 5.1 职责边界

- React：页面路由、表单校验、会话操作、模型和开关状态、SSE 解析、Markdown 渲染、停止生成。
- FastAPI：参数校验、鉴权、资源归属检查、事务、模型与搜索调用、事件排序、异常映射。
- MySQL：用户、会话、消息、搜索来源和刷新令牌的持久化。
- Nginx：托管前端静态资源、代理 `/api`、关闭 SSE 响应缓冲。

## 6. 页面与交互设计

### 6.1 登录与注册

- `/login`：邮箱、密码、登录按钮、错误提示、跳转注册。
- `/register`：用户名、邮箱、密码、确认密码、注册按钮、跳转登录。
- 注册成功后自动建立会话并进入 `/chat`；已登录用户访问认证页时重定向到 `/chat`。
- Access Token 保存在内存，刷新时通过 HttpOnly Refresh Cookie 恢复；刷新失败回到登录页。
- 退出登录撤销当前刷新令牌并清理前端状态。

### 6.2 聊天主页面

桌面布局：

```text
┌──────────────┬─────────────────────────────────────────────┐
│ DeepSeek     │ 当前会话标题          模型选择 ▾            │
│ + 新建会话   ├─────────────────────────────────────────────┤
│ 会话列表     │ 用户消息                                    │
│  · 重命名    │ AI：深度思考（可折叠）                       │
│  · 删除      │ AI：联网来源                                │
│              │ AI：Markdown 流式回答                       │
│ 用户 / 退出  ├─────────────────────────────────────────────┤
│              │ [深度思考] [联网搜索]                       │
│              │ 多行输入框                       发送 / 停止 │
└──────────────┴─────────────────────────────────────────────┘
```

交互规则：

1. 左侧会话按最后消息时间倒序；当前会话高亮。
2. 新建会话立即进入空会话；首条消息发送后，若标题仍为默认值，则取首条消息前 20 个字符作为标题。
3. 重命名使用内联输入框，Enter 保存、Esc 取消，去除首尾空格，长度 1–50。
4. 删除必须二次确认；删除当前会话后跳转到最近会话或空状态。
5. 模型选择属于当前会话；切换只影响后续消息，不改写历史消息显示的模型名。
6. 深度思考和联网搜索可以独立开启，也可以同时开启。
7. 不支持推理的模型开启深度思考时，前端禁用并解释原因；后端仍做能力校验。
8. 搜索未配置或上游失败时返回明确错误，不静默声称已联网。
9. 输入框 Enter 发送、Shift+Enter 换行；空消息禁止发送；生成期间可停止。
10. 移动端将会话栏改为抽屉，不牺牲主要操作。

### 6.3 流式回答展示

- 用户消息立即上屏；助手消息先显示“正在准备”。
- 思考区域与正式回答分离，思考内容默认折叠，流式期间显示进行中状态。
- 搜索区域依次展示“正在搜索”、命中数量和来源列表。
- 正文以追加缓冲区接收 delta，通过 `requestAnimationFrame` 合并渲染，避免每个 token 都触发整页更新。
- 不完整代码围栏按“当前已有内容”渲染，下一批内容到达后继续解析。
- 回答完成后显示模型名、停止或失败状态；失败时保留已保存的部分内容并显示可理解的错误。

## 7. API 契约

所有业务 API 以 `/api` 为前缀；请求和响应均为 JSON，SSE 接口除外。

| 方法 | 路径 | 说明 | 成功状态 |
| --- | --- | --- | --- |
| POST | `/api/auth/register` | 注册 | 201 |
| POST | `/api/auth/login` | 登录并设置刷新 Cookie | 200 |
| POST | `/api/auth/refresh` | 轮换刷新令牌并获取新 Access Token | 200 |
| POST | `/api/auth/logout` | 撤销刷新令牌 | 204 |
| GET | `/api/auth/me` | 当前用户 | 200 |
| GET | `/api/models` | 模型、能力和是否已配置 | 200 |
| GET | `/api/conversations` | 当前用户会话列表 | 200 |
| POST | `/api/conversations` | 新建会话 | 201 |
| PATCH | `/api/conversations/{conversation_id}` | 重命名或修改默认模型 | 200 |
| DELETE | `/api/conversations/{conversation_id}` | 删除会话及其消息 | 204 |
| GET | `/api/conversations/{conversation_id}/messages` | 按时间正序读取消息 | 200 |
| POST | `/api/conversations/{conversation_id}/messages/stream` | 发送消息并获取 SSE | 200 |

### 7.1 流式请求

```json
{
  "content": "用户消息，长度 1 至 8000 字符",
  "model_id": "flash",
  "deep_thinking": false,
  "web_search": true
}
```

### 7.2 统一错误

```json
{
  "detail": {
    "code": "CONVERSATION_NOT_FOUND",
    "message": "会话不存在或无权访问",
    "request_id": "请求追踪标识"
  }
}
```

鉴权失败使用 401；无权限或不可见资源使用 404；字段错误使用 422；模型或搜索未配置使用 503；上游限流使用 429；未知异常使用 500，日志不得记录密钥或密码。

## 8. SSE 协议

响应头至少包含：`Content-Type: text/event-stream`、`Cache-Control: no-cache`、`X-Accel-Buffering: no`。

每个事件的 `data` 都是独立 JSON 对象。事件顺序如下：

1. `ready`：返回会话 ID、用户消息 ID、助手消息 ID、实际模型 ID。
2. `search_started`：可选，表示已开始联网搜索。
3. `search_result`：可选，逐条或分批返回标题、URL、摘要。
4. `reasoning_delta`：可选，字段为 `delta`，只转发模型接口实际返回的推理内容。
5. `content_delta`：字段为 `delta`，只包含正式回答增量。
6. `done`：唯一成功终止事件，包含完成原因、完整消息 ID 和可选 token 用量。
7. `error`：唯一失败终止事件，包含稳定错误码、用户可读信息和是否可重试。

约束：

- `done` 与 `error` 互斥，每条流只能有一个终止事件。
- 每 15 秒发送一行 SSE 注释心跳 `: ping`，防止代理空闲断连。
- 客户端停止时调用 `AbortController`；后端捕获断连，保存已生成内容并将消息标记为 `stopped`。
- 未知事件被前端忽略并记录开发日志，不导致整个对话崩溃。
- 事件字段缺失或 JSON 损坏时终止当前流并展示协议错误，不把原始错误数据渲染成回答。

## 9. 数据设计

### users

- `id`：BIGINT，主键。
- `username`：VARCHAR(50)，唯一。
- `email`：VARCHAR(255)，唯一，统一小写。
- `password_hash`：VARCHAR(255)。
- `created_at`、`updated_at`：DATETIME(6)。

### conversations

- `id`：CHAR(36)，UUID 主键。
- `user_id`：BIGINT，外键，删除用户时级联。
- `title`：VARCHAR(50)。
- `model_id`：VARCHAR(50)，默认 `flash`。
- `created_at`、`updated_at`、`last_message_at`：DATETIME(6)。
- 索引：`(user_id, last_message_at)`。

### messages

- `id`：CHAR(36)，UUID 主键。
- `conversation_id`：CHAR(36)，外键，删除会话时级联。
- `role`：VARCHAR(20)，只允许 `user` / `assistant` / `system`。
- `content`：MEDIUMTEXT。
- `reasoning_content`：MEDIUMTEXT，可空。
- `model_id`：VARCHAR(50)，可空。
- `status`：VARCHAR(20)，`streaming` / `completed` / `stopped` / `failed`。
- `sources`：JSON，可空，元素包含 `title`、`url`、`snippet`。
- `error_code`：VARCHAR(80)，可空。
- `created_at`：DATETIME(6)。
- 索引：`(conversation_id, created_at)`。

### refresh_tokens

- `id`：CHAR(36)，UUID 主键。
- `user_id`：BIGINT，外键。
- `token_hash`：CHAR(64)，唯一，只存 SHA-256 哈希。
- `expires_at`、`created_at`、`revoked_at`。
- 索引：`(user_id, expires_at)`。

所有列表查询都必须带当前用户条件；仅按会话 ID 查询后再假定归属是不合格的。

## 10. 模型与能力设计

后端维护逻辑模型目录，前端只读取 `/api/models`，不自行硬编码可用状态。

| 逻辑 ID | 展示名 | 定位 | 深度思考能力 |
| --- | --- | --- | --- |
| `flash` | Flash | 快速回复 | 由配置声明 |
| `v4-pro` | V4 Pro | 高质量回复 | 由配置声明 |
| `deepseek-chat` | DeepSeek Chat | 通用对话 | 否 |
| `deepseek-reasoner` | DeepSeek Reasoner | 推理 | 是 |

- 每个逻辑模型通过环境变量映射到真实上游模型名；不把 `Flash` 或 `V4 Pro` 当作已确认的官方上游模型 ID。
- 未配置的模型返回 `available: false`，前端置灰；直接请求时后端返回 `MODEL_NOT_CONFIGURED`。
- 深度思考按钮依据 `supports_reasoning` 决定；正式回复与推理增量使用不同 SSE 事件。
- 模型返回内容、推理内容和用量均使用适配器归一化，业务层不依赖某一家响应的原始字段。

## 11. 联网搜索设计

1. 仅在请求 `web_search=true` 时调用搜索服务。
2. 后端从用户消息生成有界查询，限制结果数量为 5，设置连接和读取超时。
3. 搜索结果只保留标题、URL、摘要和排名；URL 仅允许 `http` / `https`。
4. 将搜索上下文作为模型输入，并要求模型使用来源；最终以来源卡片展示，不假定模型一定生成正确引用。
5. 搜索密钥仅存在后端；没有密钥时返回 `SEARCH_NOT_CONFIGURED`。
6. 搜索超时、限流和空结果分别处理；空结果可以向模型说明“未检索到结果”，但不得伪造网页内容。

## 12. 安全、可靠性与性能

- 密码使用 Argon2 或 bcrypt 哈希，禁止明文保存和日志输出。
- 邮箱和用户名唯一约束由数据库兜底，重复注册返回稳定错误。
- Refresh Cookie 设置 `HttpOnly`、`SameSite=Lax`，生产环境开启 `Secure`；刷新时轮换并撤销旧令牌。
- SQL 全部使用 ORM 参数绑定；CORS 只允许配置的前端来源。
- Markdown 默认忽略原始 HTML；链接增加安全的 `rel` 属性，代码块内容按文本处理。
- 限制消息长度、搜索结果数、模型输出上限和上游超时，避免无限资源消耗。
- 用户消息与助手占位消息先落库，流结束后更新；异常时保留部分回答和错误状态。
- 前端渲染按帧节流；后端不在每个 delta 上执行一次数据库更新，终止或断连时集中保存。
- 日志使用 request ID 串联请求，不记录 Authorization、Cookie、密码和完整密钥。

## 13. 三个 Task 的交付边界

### Task 1：项目基础、认证与会话管理

**目标：** 形成可运行的 React / FastAPI / MySQL 基础工程，并完成登录注册和会话 CRUD。

**包含：**

- 前后端工程、环境变量、数据库连接和 Alembic 初始迁移。
- 注册、登录、刷新、退出、当前用户和受保护路由。
- 会话列表、新建、重命名、删除和历史消息读取。
- 主页面静态布局、响应式侧栏，以及 Task 2 所需的模型和开关占位状态。
- 权限、表单、CRUD 和路由测试。

**完成标准：** 两个不同用户的数据完全隔离；会话操作在刷新后仍正确；无聊天能力时发送区明确显示为后续能力占位，不使用假回答。

**分支：** `feature/task-1-foundation-auth-conversations`，基于最新 dev。

### Task 2：SSE 对话与模型能力

**目标：** 完成真实模型流式调用和全部聊天能力。

**包含：**

- 模型目录与切换、DeepSeek 适配器、搜索适配器。
- SSE 事件协议、消息持久化、断连停止和错误映射。
- 前端流式解析、增量缓冲区、Markdown 渲染、思考和来源区域。
- 深度思考、联网搜索及其降级错误。
- 使用模拟上游的确定性后端测试和前端流式渲染测试。

**完成标准：** 能观察到逐步到达的回答；思考、搜索和正文不串区；刷新后消息与来源完整；所有上游失败都有明确状态。

**分支：** `feature/task-2-streaming-chat`，基于合并 Task 1 后的最新 dev。

### Task 3：联调、质量验证与 Docker 部署

**目标：** 将已通过各自测试的功能整合为可复现的完整交付。

**包含：**

- 登录到流式聊天、会话管理、模型切换、深度思考和联网搜索的端到端测试。
- 前后端 Dockerfile、Nginx SSE 代理、MySQL 健康检查和持久卷。
- Docker Compose 三容器编排、环境示例、数据库迁移启动流程。
- 全量回归、构建检查、GitFlow 合并与交付清单。

**完成标准：** 一条 `docker compose up --build` 命令可以启动完整环境；关键测试通过；dev 可推送并发起 dev → main PR，但 Agent 不直接推送或合并 main。

**分支：** `feature/task-3-quality-deployment`，基于合并 Task 2 后的最新 dev。

## 14. GitFlow 规范

1. 当前阶段只创建文档，不执行 Git 操作。
2. 获批后初始化仓库；main 只建立空根提交，不承载直接开发的业务代码，再创建 dev。
3. 每个 Task 都从最新 dev 新建对应 feature 分支，禁止在 dev 直接开发功能。
4. feature 内按“测试 → 实现 → 验证 → 小步提交”推进。
5. feature 测试通过后使用非快进方式合并回 dev，再开始下一 Task。
6. 全部完成后，经用户明确授权才推送 dev 并创建 dev → main PR。
7. Agent 不直接提交、推送、删除或合并 main；远程保护规则需要仓库权限，由用户在平台确认。
8. 不跳过 Git hooks，不使用强制推送，不在未经授权时操作远程仓库。

## 15. Docker 与运行环境

- `frontend/Dockerfile`：Node 构建阶段 + Nginx 运行阶段。
- `backend/Dockerfile`：Python slim 镜像、非 root 用户、FastAPI ASGI 服务。
- `docker-compose.yml`：`frontend`、`backend`、`mysql` 三个服务。
- MySQL 使用命名卷；后端依赖数据库健康检查；启动时先执行 Alembic 升级。
- Nginx 将 `/api` 代理到 backend，并对 SSE 关闭缓冲和压缩。
- `.env.example` 只列出键名和安全示例；真实 `.env` 被 `.gitignore` 排除。
- 上游模型与搜索密钥属于运行前置条件；测试环境通过 Mock 验证功能，不把 Mock 当作真实联网成功。

## 16. 验收矩阵

| 试题要求 | 验证方式 |
| --- | --- |
| React / FastAPI / MySQL | 工程检查、容器启动、数据库迁移和集成测试 |
| 规格与计划 | 本文档和配套计划存在并随项目保存 |
| GitFlow | 分支列表、feature 提交、dev 合并记录、main 无直接开发提交 |
| 登录注册 | 成功、重复账号、错误密码、刷新、退出和越权测试 |
| SSE 流式输出 | 多 delta 顺序、终止事件、断连、上游异常测试 |
| Markdown 流式渲染 | 标题、列表、表格、未闭合代码块、XSS 输入测试 |
| 深度思考 | 有推理流、无推理流、模型不支持和关闭开关测试 |
| 联网搜索 | 有结果、空结果、超时、未配置、来源 URL 校验测试 |
| 会话管理 | 列表、新建、重命名、删除、刷新恢复和跨用户隔离测试 |
| 模型切换 | 四个目录项、能力状态、会话记忆和未配置错误测试 |
| Docker | 两个 Dockerfile、Compose 三服务、健康检查和端到端冒烟 |

## 17. 待审查决策

以下为设计者提出、并非用户已逐项确认的决策：

1. 使用 JWT Access Token + HttpOnly Refresh Cookie，而非把长期令牌放在 localStorage。
2. `Flash` 与 `V4 Pro` 作为产品侧逻辑名称，真实模型 ID 由部署环境配置。
3. 首个搜索实现采用可替换适配器，不绑定前端 API，也不在文档中虚构某个搜索服务已可用。
4. 断线后只恢复已保存内容，不实现 SSE 断点续传。
5. 三 Task 串行合并到 dev，因为后一个 Task 依赖前一个 Task 的接口。

**审查结果：待用户填写。用户明确批准后，才进入 Task 1 的产品实现。**
