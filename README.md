# DeepSeek 聊天页面

一套具备完整使用闭环的 DeepSeek 风格 Web 聊天应用。访客可以注册、登录，登录后管理自己的会话，选择模型，按需开启深度思考和联网搜索，并通过 SSE 实时查看思考状态、搜索状态和 Markdown 回答。

- 技术栈：**React + TypeScript + Vite**（前端）· **FastAPI + Python 3.12**（后端）· **MySQL 8.0**（数据库）
- 流式协议：**SSE**（POST + `fetch` + `ReadableStream`，非定时假流）
- 部署：**Docker 三容器**（frontend / backend / mysql）
- 分支模型：**GitFlow**（main 禁直接提交，feature 从 dev 切）

---

## 目录

- [功能特性](#功能特性)
- [技术栈](#技术栈)
- [项目结构](#项目结构)
- [架构说明](#架构说明)
- [快速开始](#快速开始)
  - [本地开发](#本地开发)
  - [Docker 部署](#docker-部署)
- [测试](#测试)
- [开发完成步骤（三阶段计划）](#开发完成步骤三阶段计划)

---

## 功能特性

| 模块 | 说明 |
| --- | --- |
| 登录注册 | 注册、登录、退出、JWT Access Token + HttpOnly Refresh Cookie（轮换与撤销）、受保护路由；密码最少 10 位，登录失败按来源 IP + 邮箱滑动窗口限流（默认 5 次/5 分钟，超限返回 429 + Retry-After；支持 `memory` 单进程与 `mysql` 多实例共享两种后端）；前端 401 自动刷新令牌并重试原请求 |
| 会话管理 | 每次成功登录自动创建并默认切换到一个全新空白会话（失败登录不创建、同一次登录不重复创建）；刷新令牌复用该会话，历史会话保留可手动访问；会话列表、新建、删除、重命名；标题空白与未知模型被拒绝；跨用户访问一律 404 隔离；最近发消息的会话置顶，空白会话按创建时间倒序 |
| SSE 流式对话 | 后端从上游逐块读取并实时转发（队列驱动，收到响应头即开始产出，不整段缓冲），前端增量渲染；事件顺序 `ready → search_started → search_result → reasoning_delta → content_delta → done/error`；多字节 UTF-8 跨分块增量解码；多轮对话携带同会话历史上下文（最近 20 条有效消息） |
| 停止与失败恢复 | 用户停止或客户端断连时用独立会话保存已生成内容并标记 `stopped`；上游中途失败保留已生成内容并标记 `failed` + 错误码；前端网络/HTTP 错误标记 `failed` 而非 `stopped`，失败消息提供重试按钮；初始化/历史加载/会话操作失败均有错误提示与重试入口 |
| Markdown 流式渲染 | 标题、列表、表格、链接、引用、代码块；禁用原始 HTML，防 XSS |
| 深度思考 | 展示模型接口实际返回的推理内容；`Flash` 与 `V4 Pro` 均支持，勾选时向上游透传 `thinking: {"type": "enabled"}`；模型不支持时开关禁用并提示 |
| 联网搜索 | 真实 Bing/Tavily 检索；查询关键词化与来源相关性过滤，避免答非所问与提示词泄漏；注入检索证据与提示注入隔离约束，展示搜索状态、编号来源标题与可访问链接；结果上限 5 条，URL 白名单（仅 http/https）；注入服务端时间基准（北京时间）用于当前日期/星期/时间类问题，并识别过期页面快照与查询工具入口；空结果/证据不足/冲突/失败时明确披露不确定性 |
| 模型切换 | `Flash`、`V4 Pro`、`DeepSeek Chat`、`DeepSeek Reasoner` 四个逻辑入口；实际上游 ID 由后端环境变量配置，真实 DeepSeek V4 推荐映射为 `deepseek-flash` / `deepseek-v4-pro` |
| 持久化 | 会话与消息落 MySQL，刷新后恢复 |
| 界面视觉 | 深色主题（炭黑底 + 深灰卡片 + 蓝灰强调色）、品牌标识与「预览版」徽标、欢迎页「探索未至之境」、圆角输入卡片与圆形发送按钮、侧栏可收起、输入框自动增高、入场动画（支持 `prefers-reduced-motion`） |

---

## 技术栈

**前端**

- React 19 + TypeScript
- Vite 6（构建 / 开发服务器 / Vitest 测试）
- react-router-dom 7（路由）
- react-markdown + remark-gfm（安全 Markdown）
- Vitest + Testing Library（单元测试）
- Playwright（端到端测试）

**后端**

- FastAPI + Uvicorn
- SQLAlchemy 2（async）+ asyncmy（运行时）· PyMySQL（迁移）
- Alembic（数据库迁移）
- pwdlib[argon2]（密码哈希）· PyJWT（JWT）
- httpx（上游模型流式调用）
- pytest + pytest-asyncio（测试）

**基础设施**

- MySQL 8.0
- Docker + Docker Compose（三容器）
- Nginx（前端静态资源 + `/api` 反向代理，SSE 关闭缓冲）

---

## 项目结构

```
DeepSeek的聊天页面/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── deps.py                 # 数据库、当前用户、资源归属依赖
│   │   │   └── routes/
│   │   │       ├── auth.py             # 注册/登录/刷新/退出/me
│   │   │       ├── conversations.py    # 会话 CRUD + 历史消息
│   │   │       ├── models.py           # 模型目录
│   │   │       └── chat.py             # SSE 聊天端点
│   │   ├── core/
│   │   │   ├── config.py               # 类型化环境配置
│   │   │   └── security.py             # 密码哈希、JWT、刷新令牌
│   │   ├── db/
│   │   │   ├── base.py                 # Base + 时间戳 Mixin（微秒精度）
│   │   │   └── session.py              # 异步引擎与会话
│   │   ├── models.py                   # User/Conversation/Message/RefreshToken
│   │   ├── schemas/                    # Pydantic 请求/响应模型
│   │   └── services/
│   │       ├── chat_service.py         # 搜索、模型、持久化与 SSE 编排
│   │       ├── model_client.py         # httpx 上游客户端
│   │       ├── model_registry.py       # 逻辑模型 → 上游映射与能力判断
│   │       ├── providers/deepseek.py   # 上游 SSE 增量解析器
│   │       └── search/                 # SearchProvider 接口 + 环境选择
│   ├── alembic/                        # 数据库迁移
│   ├── tests/                          # 后端 pytest
│   ├── Dockerfile
│   ├── docker-entrypoint.sh            # 等库 + 迁移 + 启动
│   └── pyproject.toml
├── frontend/
│   ├── src/
│   │   ├── api/                        # client/auth/conversations/chat/models
│   │   ├── features/
│   │   │   ├── auth/                   # 登录注册页、路由守卫
│   │   │   └── chat/                   # ChatPage、侧栏、Composer、Markdown 等
│   │   ├── types.ts                    # 与后端契约对应的类型
│   │   └── styles.css
│   ├── e2e/
│   │   ├── chat.spec.ts                # Playwright 端到端测试
│   │   ├── mock-upstream.mjs           # Mock 上游（DeepSeek SSE 格式）
│   │   └── start-backend.sh            # E2E 后端启动脚本
│   ├── Dockerfile
│   ├── nginx.conf
│   └── package.json
├── docs/
│   ├── specs/2026-12-23-deepseek-chat-design.md   # 规格设计文档
│   └── plans/2026-12-23-deepseek-chat-plan.md     # 实施计划（三 Task）
├── docker-compose.yml                  # 三容器编排
├── .env.example
├── .dockerignore
└── .gitignore
```

---

## 架构说明

```
浏览器（React SPA）
   │  POST /api/...（fetch + SSE 流）
   ▼
Nginx（frontend 容器）
   │  托管静态资源，代理 /api，SSE proxy_buffering off
   ▼
FastAPI（backend 容器）
   ├─ Auth（JWT + Refresh Cookie 轮换）
   ├─ Conversations（CRUD + 归属校验）
   ├─ ChatService（编排：搜索 → 模型 → 持久化 → SSE）
   │    ├─ SearchProvider（可替换，环境变量选择）
   │    └─ ModelClient（httpx → DeepSeek 兼容上游）
   ▼
MySQL（mysql 容器，命名卷持久化）
```

**关键设计**

- **密钥只来自环境变量**，`.env` 禁止提交，前端不含任何模型/搜索密钥。
- **模型与搜索均通过后端适配器**，测试用 Mock，界面不把 Mock 结果冒充真实回答。
- **消息时间戳用微秒精度**（`mysql.DATETIME(fsp=6)`），避免同秒消息排序不稳定。
- **所有业务查询校验用户归属**，跨用户访问返回 404 且不泄露资源存在性。

---

## 快速开始

### 本地开发

**前置条件**：MySQL 8.0 运行中，Python 3.12+，Node 20+。

**1. 后端**

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate   ·  macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"

# 准备数据库并迁移
export DATABASE_URL="mysql+asyncmy://root:root@127.0.0.1:3306/deepseek_chat"
python -m alembic -c alembic.ini upgrade head

# 启动（从项目根目录加载 .env，避免 backend 工作目录读不到根 .env）
cd .. && set -a && source .env && set +a && cd backend
uvicorn app.main:app --reload --port 8000
```

**2. 前端**

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173，代理 /api 到 8000
```

**3. 环境变量**（复制 `.env.example` 为 `.env` 并填写）

| 键 | 说明 |
| --- | --- |
| `SECRET_KEY` | JWT 签名密钥（非 development 环境强制 ≥32 位且不得含占位词） |
| `LOGIN_MAX_ATTEMPTS` / `LOGIN_WINDOW_SECONDS` | 登录失败限流阈值与窗口（默认 5 次 / 300 秒） |
| `LOGIN_RATE_LIMIT_BACKEND` | 登录限流存储：`memory`（单实例进程内，默认）／`mysql`（`login_failures` 表共享计数，多实例必选，Compose 默认） |
| `COOKIE_SECURE` | Refresh Cookie 的 Secure 标志；生产环境 `FRONTEND_ORIGINS` 含 `https://` 时强制必须为 `true`，否则启动校验失败 |
| `DATABASE_URL` | MySQL 连接串 |
| `DEEPSEEK_API_KEY` | 真实 DeepSeek 上游密钥（留空则模型不可用；切勿提交或公开分享） |
| `MODEL_FLASH_UPSTREAM` 等 | 逻辑模型对应的实际上游 ID；当前真实 API 推荐映射：`flash`→`deepseek-flash`、`v4-pro`→`deepseek-v4-pro`、`deepseek-chat`→`deepseek-flash`、`deepseek-reasoner`→`deepseek-v4-pro`（旧别名 `deepseek-chat`/`deepseek-reasoner` 会被上游回退到 `deepseek-flash`） |
| `SEARCH_PROVIDER` | 联网搜索提供方：`bing`（真实检索，无需密钥，默认）／`tavily`（需 `SEARCH_API_KEY`）／`mock`（空结果占位，仅联调）／留空（未配置） |
| `SEARCH_API_KEY` / `SEARCH_BASE_URL` / `SEARCH_TIMEOUT_SECONDS` | Tavily 密钥、可选自定义端点与搜索超时 |

### 事实性与不确定性机制

开启联网搜索后，后端始终向模型注入基于检索结果的强约束提示（不会在空结果时退化为纯记忆回答）：

- **有来源**：要求仅依据检索资料回答事实性与时效性问题，每条事实陈述按 `[1]`…`[n]` 标注来源编号；前端来源卡片带对应编号、标题链接与摘要，可逐条核验。
- **空结果 / 证据不足 / 来源冲突**：`assess_evidence` 给出确定性状态（`empty` / `weak` / `conflict`），前端展示黄色核验提示条，模型被要求在回答开头披露不确定性，禁止编造具体数字、日期或结论。
- **搜索超时或上游异常**：发出 `search_failed` 事件并展示红色提示条，降级为明确标注「未经联网验证」的回答，不静默声称已联网；仅当搜索服务未配置时返回 `SEARCH_NOT_CONFIGURED` 错误。
- **真实模型生成**：上述约束通过 system prompt 注入，最终回答质量取决于配置的上游模型。配置真实 `DEEPSEEK_API_KEY` 后，模型会基于检索资料生成带 `[编号]` 引用的回答，并在资料不足或时效存疑时主动披露不确定性；未配置密钥时模型标记为「未配置」，E2E 测试使用的 Mock 上游仅用于联调，不代表真实模型能力。

### Docker 部署

一条命令启动完整三容器环境：

```bash
# 准备 .env（含 SECRET_KEY、模型/搜索密钥）
cp .env.example .env   # 编辑填入真实密钥

docker compose up --build -d
```

- 前端：`http://localhost`（Nginx）
- 健康检查：`http://localhost/api/health`（经前端 Nginx 代理）
- MySQL 与后端仅容器网络内可达，不向宿主机发布 3306/8000 端口
- MySQL：命名卷 `mysql_data` 持久化，重启数据不丢

> - 容器启动时后端 `docker-entrypoint.sh` 会等待 MySQL 健康后自动执行 Alembic 迁移。
> - 启动前必须在 `.env` 填写强随机 `SECRET_KEY`、`MYSQL_ROOT_PASSWORD`、`MYSQL_PASSWORD`；缺失或占位值会被 Compose 与后端配置校验拒绝。
> - 本地 `.env` 不应提交；当前仓库中 `.env` 已被 `.gitignore` 忽略。
> - 多副本部署请设置 `LOGIN_RATE_LIMIT_BACKEND=mysql`（Compose 默认值），由 `login_failures` 表共享计数；单实例默认 `memory` 无需额外表访问。
> - HTTPS 部署：在 `.env` 设置 `FRONTEND_ORIGINS=https://你的域名` 与 `COOKIE_SECURE=true`，并用反代终止 TLS；生产配置校验会拒绝 `https://` + `COOKIE_SECURE=false`。

---

## 测试

```bash
# 后端单元/集成测试
cd backend && pytest -q                     # 112 用例

# 前端单元测试
cd frontend && npm test -- --run           # 45 用例

# 前端构建
cd frontend && npm run build

# 端到端测试（自动拉起 mock 上游 + 后端 + 前端）
cd frontend && npm run test:e2e            # 12 用例
```

E2E 依赖本地 MySQL 运行（自动创建 `deepseek_chat_e2e` 库并迁移），通过 Mock 上游（按字节切分含多字节 UTF-8 跨块场景）覆盖注册登录、会话 CRUD、模型切换、Markdown 流式、深度思考、联网搜索、刷新恢复、停止生成、错误提示与跨用户隔离。

---

## 开发完成步骤（三阶段计划）

本项目的开发遵循「先规格与计划审查 → 再按 Task 逐阶段 TDD 实现 → GitFlow 合并」的流程。三个 Task 的完整计划如下。

### 阶段 0：规格与计划（开发前）

1. 阅读开发规范（周考试题文档），明确需求与技术约束。
2. 编写**规格设计文档**（`docs/specs/2026-12-23-deepseek-chat-design.md`）：目标/非目标、已确认约束、SSE 协议、数据模型、API 契约、安全策略、验收矩阵。
3. 编写**实施计划**（`docs/plans/2026-12-23-deepseek-chat-plan.md`），拆分为三个 Task，每个 Task 列出步骤、命令、预期结果。
4. 用户审查并批准规格与计划后，才开始实现。

### Task 1：项目基础、认证与会话管理

分支：`feature/task-1-foundation-auth-conversations`（从 dev 切出）

1. 初始化仓库：main 空根提交 → dev → feature 分支。
2. 编写失败测试（工程配置、健康检查、安全设置）。
3. 实现最小前后端工程：FastAPI 入口、CORS、健康检查；Vite + React + TS 前端。
4. 编写 MySQL 模型与迁移失败测试。
5. 实现 SQLAlchemy 模型（User/Conversation/Message/RefreshToken）与 Alembic 初始迁移（支持 upgrade/downgrade 双程）。
6. 提交基础工程。
7. 编写认证失败测试（注册哈希、重复邮箱、错误密码、刷新轮换、越权）。
8. 实现认证：密码哈希、Access Token、刷新令牌轮换与撤销、HttpOnly Cookie、`/me`、退出。
9. 编写会话权限与 CRUD 失败测试（列表隔离、跨用户 404、重命名校验、级联删除、时序）。
10. 实现会话 CRUD 与历史消息读取。
11. 编写登录注册与会话界面失败测试。
12. 实现前端认证页、路由守卫、会话侧栏。
13. 全量回归后合并 dev。

### Task 2：SSE 对话与模型能力

分支：`feature/task-2-streaming-chat`（从 dev 切出）

1. 编写模型目录与可用性失败测试。
2. 实现模型注册表（四个逻辑模型 + 上游映射 + 能力判断）。
3. 编写上游流式解析失败测试（增量 SSE、UTF-8 跨块、推理/正文拆分、异常映射）。
4. 实现 DeepSeek 上游流式适配器。
5. 编写搜索适配器失败测试（结果、空结果、未配置、URL 白名单）。
6. 实现可替换搜索适配器。
7. 编写 SSE 编排失败测试（事件顺序、任意切分、断连、上游失败）。
8. 实现 ChatService 编排与 SSE 端点。
9. 编写前端 SSE 解析与 Hook 失败测试。
10. 实现前端流式客户端、`useStreamingChat` Hook、Markdown 渲染、消息列表、Composer、模型选择器。
11. 修复消息排序稳定性（微秒精度时间戳）。
12. 全量回归后合并 dev。

### Task 3：联调、质量验证与 Docker 部署

分支：`feature/task-3-quality-deployment`（从 dev 切出）

1. 编写 Playwright 端到端失败测试（Mock 上游覆盖全流程）。
2. 运行 E2E，修复联调发现的问题（修复了「新建会话异步覆盖用户模型选择」的竞态）。
3. 为容器配置做静态验证（`docker compose config -q`、Dockerfile 检查）。
4. 实现前后端 Dockerfile、nginx.conf、docker-entrypoint 与三容器 Compose。
5. 三容器冒烟测试（`docker compose up --build -d`，健康检查、SSE 不被 Nginx 缓冲）。
6. 全量回归与规格验收矩阵核对。
7. 提交并合并 dev。

> **说明**：开发机 Docker Desktop 依赖 WSL2、而 WSL 被本机安全策略禁止，`docker compose up` 无法在本机执行。因此改用**方案 3（等价冒烟）**完成了容器部署关键逻辑的验证：用本机三进程（后端 uvicorn + MySQL + Nginx）复现三容器拓扑，并重点验证了 Nginx 反向代理层。实测结论：后端 SSE 响应带 `Content-Type: text/event-stream` 与 `X-Accel-Buffering: no` 头，叠加 nginx.conf 的 `proxy_buffering off`，流式事件逐段实时转发、未被缓冲。真正的 `docker compose up --build` 仍需在启用 WSL2 的机器上执行一次以确认镜像构建。

### GitFlow 收尾

- 三个 Task 均从最新 dev 切 feature 分支，测试通过后 `merge --no-ff` 合并 dev。
- main 仅通过 PR 合入，无直接推送；已开启分支保护（禁止直接推送与删除）。
- 后续功能（真实联网搜索、登录空白会话、问题整改、Flash 深度思考、搜索相关性、真实 V4 映射与配置加固）均在 dev 上提交并通过 dev → main PR 合入。

---

## 验收矩阵

| 试题要求 | 验证方式 |
| --- | --- |
| React / FastAPI / MySQL | 工程检查、容器启动、数据库迁移和集成测试 |
| 规格与计划 | `docs/` 下规格与计划文档 |
| GitFlow | 分支列表、feature 提交、dev 合并记录、main 无直接提交 |
| 登录注册 | 成功、重复账号、错误密码、刷新、退出和越权测试 |
| SSE 流式输出 | 多 delta 顺序、终止事件、断连、上游异常测试 |
| Markdown 流式渲染 | 标题、列表、表格、未闭合代码块、XSS 输入测试 |
| 深度思考 | 有/无推理流、模型不支持、开关测试 |
| 联网搜索 | 有结果、空结果、超时、未配置、URL 校验测试 |
| 会话管理 | 列表、新建、重命名、删除、刷新恢复、跨用户隔离测试 |
| 模型切换 | 四个目录项、能力状态、会话记忆、未配置错误测试 |
| Docker | 两个 Dockerfile、Compose 三服务、健康检查、端到端冒烟 |

---

## 测试结果汇总

| 套件 | 数量 | 结果 |
| --- | --- | --- |
| 后端 pytest | 112 | ✅ 全部通过 |
| 前端 Vitest | 45 | ✅ 全部通过 |
| 前端构建 | — | ✅ 成功 |
| Playwright E2E | 12 | ✅ 全部通过 |
| `docker compose config -q` | — | ✅ 通过 |
| 等价容器冒烟（方案 3：本机三进程 + Nginx） | — | ✅ 通过（SSE 未被缓冲，实时转发） |
| 真实 `docker compose up` | — | ⏸ 需启用 WSL2 的机器（仅缺镜像构建这一步） |

> **仍需用户侧处理**：轮换曾在对话中明文出现的 DeepSeek API Key 与 GitHub PAT；在启用 WSL2 的环境补跑一次 `docker compose up --build` 验证镜像构建。

---

## 许可证

本项目为学习/考核项目，未指定许可证。
