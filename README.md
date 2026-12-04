# 会员小程序 FAQ 接口（只读 + 有用反馈）

本仓库交付会员端 FAQ 的 6 个接口：分类、分类下列表、热门、关键词搜索、详情（含相关推荐与浏览计数）、有用/无用反馈。FAQ 条目由工作台知识库侧维护并审核，本单只读 `status=published` 的条目；知识库未就绪时使用 30 条虚构 fixture，并在下文写明对接点。

全部数据为虚构测试数据，交付物不含客户名称与真实个人信息。

## 技术栈

- Python 3.11+（本次验证 3.13.14）
- FastAPI 0.115.14、SQLAlchemy 2.0.51、Alembic 1.18.5、psycopg 3.2.13
- PostgreSQL 16 + `pg_trgm`
- Redis（浏览去重，`SET NX EX`）
- pytest 8.4.2、httpx 0.27.2、fakeredis 2.41.0（仅测试替身 Redis 协议）

## 目录

```
app/
  main.py                    FastAPI 应用、统一错误响应
  config.py                  仅从环境变量读取配置
  db.py                      Engine 与请求级 Session
  clock.py                   统一时间源（测试冻结时间用）
  models.py                  faq_items / faq_view_daily / faq_feedback / alert_logs
  errors.py                  ApiError 与 JSON 错误体
  mini/faq/
    api.py                   6 个路由与身份解析
    service.py               分类、列表、热门、详情、反馈
    search.py                pg_trgm 检索与高亮片段
    sanitize.py              HTML 白名单 + 联系方式扫描
    views.py                 Redis 浏览去重与日聚合
    schemas.py               请求模型
migrations/versions/0001_faq.py
fixtures/faq_30.json         30 条虚构 FAQ（5 分类 × 6）
scripts/load_fixtures.py     幂等导入 fixture
scripts/explain_search.py    检索 EXPLAIN 复现脚本
docs/explain.txt             三种规模的真实执行计划
tests/                       验收测试
```

## 快速开始

```bash
# 1. PostgreSQL 16；数据库 ctype 需能切分汉字（见「检索方案」一节）
createdb clawhunt_faq

# 2. 依赖
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. 配置（只从环境变量读取）
export DATABASE_URL="postgresql+psycopg://postgres:postgres@127.0.0.1:5432/clawhunt_faq"
export REDIS_URL="redis://127.0.0.1:6379/0"

# 4. 建表与索引（含 CREATE EXTENSION pg_trgm）
alembic upgrade head

# 5. 导入 30 条虚构数据（--with-views 同时写入演示用浏览数）
python scripts/load_fixtures.py --with-views

# 6. 启动
uvicorn app.main:app --host 127.0.0.1 --port 8014
```

打开 `http://127.0.0.1:8014/docs` 查看 OpenAPI。

### 环境变量

| 变量 | 必填 | 说明 |
|---|---|---|
| `DATABASE_URL` | 是 | PostgreSQL 连接串（SQLAlchemy 格式） |
| `REDIS_URL` | 生产必填 | 浏览去重；缺失时启动告警并关闭去重（每次打开都计数） |
| `FAQ_VIEW_DEDUPE_SECONDS` | 否 | 默认 600 秒 |
| `FAQ_HOT_WINDOW_DAYS` | 否 | 默认 30 天 |
| `DEFAULT_ORG_ID` / `DEFAULT_SITE_ID` | 否 | 仅 fixture 导入使用 |

## 接口

身份为会员端会话：请求头 `X-Member-Id`（UUID）或未登录时的 `X-Device-Id`；详情与反馈必须有其一，反馈必须是登录会员。

### 1. `GET /api/mini/faq/categories`

返回 5 个分类及已发布条目数：`benefits`（会员权益）、`facilities`（空间与设施）、`events`（活动报名）、`resources`（资源对接）、`account`（账号与隐私）。分类顺序固定，空分类也返回 `item_count=0`。

### 2. `GET /api/mini/faq?category=&cursor=&limit=`

分类下条目列表，按 `created_at desc, id desc` 游标分页。`limit` 1–50，默认 10。响应：

```json
{"items": [{"id": "...", "question": "...", "summary": "答案前 60 字"}], "next_cursor": "..."}
```

`cursor` 非法返回 422 `INVALID_CURSOR`；`category` 不在枚举内返回 422 `INVALID_CATEGORY`。

### 3. `GET /api/mini/faq/hot`

近 30 天浏览数最高的 10 条（`faq_view_daily` 按日聚合求和），返回 `view_count_30d`。

### 4. `GET /api/mini/faq/search?q=`

`q` 长度 2–50，越界返回 422 `INVALID_QUERY`。返回前 10 条，每条含 `question` 与高亮 `snippet`（`<mark>` 包裹命中片段，先转义后标记，防注入）。无结果时 `suggest_handoff=true`，供前端引导转人工。

### 5. `GET /api/mini/faq/{id}`

返回 `question`、清洗后的 `answer_html`、同类 `related` 3 条、`view_count_30d` 与 `counted`（本次是否计数）。未发布或已软删返回 404 `FAQ_NOT_FOUND`。

浏览计数：同一 `member_id`（未登录用 `device_id`）对同一条 10 分钟内只加 1 次；`faq_view_daily` 做日粒度累加，热门按 30 天求和。

### 6. `POST /api/mini/faq/{id}/feedback`

```json
{"helpful": false, "reason": "not_solved"}   // reason: not_solved | unclear | outdated
```

每人每条只保留 1 条记录，重复提交覆盖（唯一约束 + upsert）。`helpful=true` 时携带 `reason` 返回 422 `INVALID_FEEDBACK_REASON`。

### 错误体

```json
{"error_code": "INVALID_QUERY", "message": "q 长度须为 2–50 个字符"}
```

## 检索方案：为什么选 pg_trgm

中文没有空格分词，`to_tsvector('simple', ...)` 会把整段汉字当成一个 token，「报名」这类两字词召回很差。`pg_trgm` 直接索引子串，对 2 字词、同义改写更稳；`q` 限 2–50 字与 trigram 的适用区间一致。排序采用 **标题命中优先 → trigram 相似度 → 30 天浏览数**，保证标题含查询词的条目一定排在前面，避免纯相似度把同义但无关的条目顶上来。搜索同时对 `question` 与 `answer_html` 建 GIN trigram 索引。

### 中文与数据库 ctype 的关系（重要）

`pg_trgm` 依赖数据库的字符分类（`iswalnum`）判断什么算「字」。在 `LC_CTYPE=C` 的库中 `show_trgm('报名')` 返回空数组，汉字的 trigram 索引无法生效；在中文 ctype（如 `Chinese (Simplified)_China.936` 或 `zh_CN.UTF-8`）下可正常切分。建议生产库使用中文 ctype；若客户库为 C locale，检索仍能返回正确结果（`ILIKE` 兜底分支），但会退化为顺序扫描，30–500 条规模下实测 0.5 ms，可接受。

`docs/explain.txt` 是三段真实执行计划：

- 30 条 fixture：整条查询走顺序扫描，0.48 ms（该规模下规划器的正确选择）。
- 100,030 条：整条查询仍走顺序扫描，因为 `OR` 中的 `ILIKE` 分支在本机 PG 16 构建下不走 trigram 索引。
- 单独 `question % '报名'` 分支：`Bitmap Index Scan on ix_faq_items_question_trgm`，2.7 ms，证明 GIN 索引本身有效。

复现：`DATABASE_URL=... python scripts/explain_search.py [--bulk 100000] [--trgm-only]`。

## 数据模型与对接点

业务表统一含 `id(UUID)`、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`（软删除）；查询一律过滤 `deleted_at IS NULL`。

| 表 | 用途 |
|---|---|
| `faq_items` | FAQ 条目：`category_code`、`question`、`answer_html`、`status` |
| `faq_view_daily` | 浏览按日聚合（非业务表，仅统计用）：`(faq_id, view_date)` 主键，`view_count` |
| `faq_feedback` | 有用/无用反馈：`(faq_id, member_id)` 唯一 |
| `alert_logs` | 运维告警（非业务表）：只记录事件类型与命中类型，不记录号码原文 |

**知识库对接点**：本单只读，知识库写入与审核由工作台侧负责。接入时将 `fixtures/faq_30.json` 的写入替换为读取知识库表（建议视图 `faq_published_v`，字段 `id, org_id, site_id, category_code, question, answer_html, status, created_at, updated_at, deleted_at`），保持 `status='published' AND deleted_at IS NULL` 口径即可，接口层无需改动。

**多租户说明**：本单按单租户部署，`org_id`/`site_id` 只作统一字段留存，查询未按租户过滤；若改为多租户，需要在接入层或查询条件中补 `org_id = :org`，接口契约不变。

**会员身份对接点**：`X-Member-Id` 由会员登录模块签发；未登录场景使用 `X-Device-Id`。反馈接口要求登录会员。

**浏览去重对接点**：Redis key 为 `faq:view:{faq_id}:{viewer}`，`SET NX EX 600`，值为获取时间戳（用于按应用时钟判断 10 分钟窗口，同时让 EX 负责清理）。Redis 不可用时写 `alert_logs` 并放行计数，不阻断详情页。

## 内容清洗规则

1. `bleach` 白名单：`p, ul, ol, li, strong, em, a, br`；`a` 只保留站内相对链接，外链去掉 `href`。
2. 清洗后再做联系方式正则扫描：手机号覆盖 11 位、`+86` 前缀与空格/横线分隔（`(?<!\d)(?:\+?86[\s\-]?)?1[3-9]\d(?:[\s\-]?\d{4}){2}(?!\d)`），以及邮箱、`wx/wxid/wechat` 前缀。
3. 命中时把**匹配到的联系方式片段整体**替换为「请通过转人工联系管家团队」，其余文字保留；同时写 `alert_logs`（`event_type=faq_contact_scrubbed`，只记命中类型）。
4. 兜底：替换后再扫描一次；若仍残留联系方式或 11 位以上连续数字，则遮蔽残留片段/整段，确保不泄露。
5. 列表 `summary` 与搜索 `snippet` 与详情共用同一清洗链路（`safe_plain_text`），不存在「详情干净、列表泄漏」的旁路。

## 验证记录（2026-12-04，本机 PostgreSQL 16.14）

| 命令 | 结果 |
|---|---|
| `alembic upgrade head && python scripts/load_fixtures.py && pytest -q tests/` | `22 passed`，退出码 0 |
| `pytest -q tests/test_search.py -s` | `2 passed`；`q=报名 count=3 first_has_keyword=True suggest_handoff=False` |
| `pytest -q tests/test_view_count.py -s` | `1 passed`；`views_after_3_opens=1 views_after_window=2` |
| `pytest -q tests/test_contact_scrub.py -s` | `1 passed`；`phone_leaked=False alert_rows=1` |
| `alembic check` | `No new upgrade operations detected.` |

测试使用真实 PostgreSQL 与真实 Alembic 迁移；Redis 分支通过 fakeredis 提供协议级实现（同一段 `RedisViewDeduper` 代码路径），生产连接真实 Redis。

## 范围边界

不包含：知识库编辑与审核界面、真正的人工客服工单流转（另一单）、前端页面、外置搜索服务（Elasticsearch 等）。配置与密钥只从环境变量读取，未引入向境外发送数据的第三方 SDK。
