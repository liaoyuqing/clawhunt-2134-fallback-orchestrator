# 模型网关 · 备用厂商切换（降级链编排、能力过滤与切换记录）

本仓库实现会员空间平台模型网关的 **FallbackOrchestrator**：首选模型重试耗尽或熔断 open 时，按路由的 `fallback_model_ids` 顺序尝试下一个模型，并记录每一次切换的原因。

## 1. 交付范围

| 需求点 | 落点 |
| --- | --- |
| 降级链编排（首选 → 备用 → 备用） | `src/fallback_orchestrator/orchestrator.py` |
| 能力过滤（跳过条件） | `src/fallback_orchestrator/capabilities.py` |
| 熔断器（circuit open 跳过） | `src/fallback_orchestrator/circuit.py` |
| 切换记录（from_model / to_model / reason） | `src/fallback_orchestrator/logging.py`、`src/fallback_orchestrator/repository.py` |
| 502 ALL_PROVIDERS_FAILED 与原因代码 | `src/fallback_orchestrator/errors.py`、`src/fallback_orchestrator/service.py` |
| 脱敏一次、全链复用 | `src/fallback_orchestrator/sanitizer.py` |
| 流式首个字节后才冻结切换 | `src/fallback_orchestrator/orchestrator.py`（`stream()` / `_stream_body()`） |
| 能力过滤规则说明 + token 估算算法 | 本文件第 4、5 节 |
| 四条验收标准的单元测试 | `tests/test_ac1_*.py` … `tests/test_ac4_*.py` |

## 2. 运行环境与依赖

- Python 3.11+
- 运行依赖：`fastapi`、`pydantic`、`sqlalchemy`（见 `requirements.txt`）
- 测试依赖：`pytest`、`httpx`（见 `requirements-dev.txt`）
- 数据库：Alembic 迁移脚本已提供，指向 PostgreSQL 16；单元测试使用内存 SQLite，无需外部服务
- **不引入任何向境外发送数据的第三方 SDK**：厂商调用只通过 `ChatProvider` 协议抽象，测试与演示全部使用本地桩
- 配置与密钥只从环境变量读取（见第 6 节）

安装与测试：

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

预期输出（末尾一行）：

```
47 passed, 1 warning in 3.77s
```

干净克隆复跑的结果见 `docs/checks/pytest-clean-clone.log`。

演示四条验收场景（纯本地，不联网）：

```bash
python -m fallback_orchestrator
```

## 3. 降级链编排

### 3.1 链路顺序

候选链 = `[preferred_model_id] + fallback_model_ids`（去重、保持路由配置顺序）。编排器按此顺序逐个尝试，**首选模型永远是第一个请求的候选**。

### 3.2 每一步的行为

1. **熔断检查**：该模型熔断器为 open → 跳过，`reason = circuit_open`，**不发起上游调用**。
2. **能力过滤**：厂商禁用 / 模型禁用 / json_schema 无降级方案 / 需要流式但不支持 / 提示词估算 token 超出上下文窗口 → 跳过，`reason = capability_mismatch`。
3. **调用**：在重试预算（`GW_RETRY_MAX_ATTEMPTS`，默认 2）内调用供应商；全部失败 → 该模型记 `status=failed`、`reason_code` 为稳定失败码，`reason = retry_exhausted`。
4. **切换**：从当前模型切到链上下一个候选时，写一条切换记录 `from_model / to_model / reason`。
5. **成功**：返回内容，并给出 `attempts` 摘要与 `fallback_used` 标志。
6. **全链失败**：抛 `ALL_PROVIDERS_FAILED`，HTTP 层映射为 **502**，响应体给出每个模型的失败原因代码。

### 3.3 切换原因枚举

`reason` **只能**取以下三个值，写入切换记录前由 `SwitchLog.write()` 强制校验，其它值直接抛 `ValueError`：

| 值 | 触发条件 |
| --- | --- |
| `retry_exhausted` | 当前模型重试预算耗尽仍失败 |
| `circuit_open` | 当前模型熔断器 open，被跳过 |
| `capability_mismatch` | 当前模型能力不满足，被跳过 |

切换记录结构（落库表 `ai_model_switch_log`）：

```json
{
  "from_model": "fictional-model-a",
  "to_model": "fictional-model-b",
  "reason": "circuit_open"
}
```

### 3.4 响应契约

成功响应带响应头 `x_gw.fallback_used`（`true` / `false`）与 `attempts` 摘要：

```json
{
  "model_id": "fictional-model-b",
  "content": "answer from the fallback model",
  "fallback_used": true,
  "attempts": [
    {
      "model_id": "fictional-model-a",
      "vendor": "vendor-alpha",
      "status": "skipped",
      "reason_code": "circuit_open",
      "upstream_calls": 0
    },
    {
      "model_id": "fictional-model-b",
      "vendor": "vendor-beta",
      "status": "succeeded",
      "reason_code": "ok",
      "upstream_calls": 1
    }
  ]
}
```

全链失败响应（HTTP 502）：

```json
{
  "error": {
    "code": "ALL_PROVIDERS_FAILED",
    "message": "all candidate providers failed or were skipped",
    "fallback_used": false,
    "attempts": [
      { "model_id": "fictional-model-a", "vendor": "vendor-alpha", "status": "failed", "reason_code": "upstream_timeout", "upstream_calls": 1 },
      { "model_id": "fictional-model-b", "vendor": "vendor-beta", "status": "failed", "reason_code": "upstream_rate_limited", "upstream_calls": 1 },
      { "model_id": "fictional-model-c", "vendor": "vendor-gamma", "status": "failed", "reason_code": "upstream_server_error", "upstream_calls": 1 }
    ],
    "failure_reasons": ["upstream_timeout", "upstream_rate_limited", "upstream_server_error"]
  }
}
```

**上游原始报错正文不进入响应**：供应商侧异常统一收敛为稳定失败码（`upstream_timeout` / `upstream_rate_limited` / `upstream_server_error` / `upstream_unavailable` / `upstream_invalid_response` / `upstream_unknown_error` / `model_not_registered` / `stream_interrupted`）。原始文本只保留在异常的 `upstream_detail` 属性上供本地排查，不写入响应体、不写入 attempts 摘要、不写入切换记录。

## 4. 能力过滤规则说明（需求点名交付物）

能力过滤由 `CapabilityFilter.evaluate()` 实现，**按固定顺序**求值，因此上报的跳过原因稳定可预测。命中任一条即**跳过该模型**（不发起上游调用），跳过原因记为 `capability_mismatch`，并在 attempts 摘要里给出细分的 `detail`。

| 序号 | 规则 | 判定依据 | `detail` | 行为 |
| --- | --- | --- | --- | --- |
| R1 | 厂商禁用 | `ModelSpec.vendor_enabled == False` | `vendor_disabled` | 跳过，记 `capability_mismatch` |
| R2 | 模型禁用 | `ModelSpec.model_enabled == False` | `model_disabled` | 跳过，记 `capability_mismatch` |
| R3 | 需要 json_schema 但模型不支持，且**无降级方案** | 请求 `response_format.type == "json_schema"` 且 `supports_json_schema == False` 且 `response_format.downgrade is None` | `json_schema_not_supported` | 跳过，记 `capability_mismatch` |
| R4 | 需要 json_object 但模型不支持，且无降级方案 | 请求 `response_format.type == "json_object"` 且 `supports_json_object == False` 且 `downgrade is None` | `json_object_not_supported` | 跳过，记 `capability_mismatch` |
| R5 | 需要流式但模型不支持 | 请求 `stream == True` 且 `supports_streaming == False` | `streaming_not_supported` | 跳过，记 `capability_mismatch` |
| R6 | 提示词估算 token 超出上下文窗口 | `estimated_prompt_tokens > ModelSpec.context_window` | `estimated_prompt_tokens_exceed_context_window` | 跳过，记 `capability_mismatch` |

**降级方案（downgrade）的例外**：当请求带降级方案时，能力不足不再直接跳过，而是降级使用：

- `downgrade == "json_object"`：模型不支持 json_schema 但支持 json_object → 允许调用，实际按 json_object 下发；
- `downgrade == "text"`：模型不支持 json_schema / json_object → 允许调用，实际按纯文本下发。

降级时 attempts 摘要的 `detail` 记为 `downgraded_to_json_object` / `downgraded_to_text`，`status` 仍为 `succeeded`。

**熔断 open 与能力过滤的关系**：熔断检查在能力过滤之前。熔断 open 记 `circuit_open`，能力不满足记 `capability_mismatch`，两者都出现在同一条降级链上，但原因值互斥。

## 5. Token 估算算法

估算器为 `CharsPerTokenEstimator`（`src/fallback_orchestrator/capabilities.py`），**纯本地计算，不下载分词器、不发起任何外部请求**：

```
estimated_prompt_tokens = priming_tokens
                        + Σ over messages ( tokens_per_message + ceil(len(content) / chars_per_token) )
```

| 参数 | 默认值 | 环境变量 | 说明 |
| --- | --- | --- | --- |
| `chars_per_token` | 4 | `GW_CHARS_PER_TOKEN` | 每个 token 约 4 个字符 |
| `tokens_per_message` | 4 | `GW_TOKENS_PER_MESSAGE` | 每条消息的角色与分隔开销 |
| `priming_tokens` | 3 | `GW_PRIMING_TOKENS` | 对话模板的回复引导开销 |

估算的是**脱敏之后**真正发给模型的提示词（与第 7 节的脱敏一次策略一致），因此被脱敏掉的内容按脱敏后的长度计入。

举例：`Message("user", "abcd")` + `Message("assistant", "ab")` → `3 + (4 + ceil(4/4)) + (4 + ceil(2/4))` = **13** token。

触发 R6 的判定是**严格大于**：`estimated_prompt_tokens > context_window` 才跳过，等于时仍放行。

## 6. 配置（只从环境变量读取）

| 环境变量 | 默认 | 含义 |
| --- | --- | --- |
| `GW_ALLOW_FALLBACK` | `true` | 关掉后首选模型失败直接报错，不调用任何备用模型 |
| `GW_RETRY_MAX_ATTEMPTS` | `2` | 单个模型的重试预算 |
| `GW_RETRY_BACKOFF_SECONDS` | `0` | 重试间隔（秒） |
| `GW_BREAKER_FAILURE_THRESHOLD` | `3` | 连续失败多少次后熔断 open |
| `GW_BREAKER_RESET_SECONDS` | `60` | 熔断自动闭合的等待时间 |
| `GW_CHARS_PER_TOKEN` | `4` | token 估算：每 token 字符数 |
| `GW_TOKENS_PER_MESSAGE` | `4` | token 估算：每条消息开销 |
| `GW_PRIMING_TOKENS` | `3` | token 估算：引导开销 |
| `GATEWAY_DATABASE_URL` | 无 | 数据库连接串，仅供 Alembic 迁移使用 |

仓库中不含任何密钥、口令或真实客户信息；厂商凭据由调用方在运行时经环境变量注入 provider 实现。

## 7. 脱敏与切换时的消息复用

- 每个请求**只脱敏一次**：`FallbackOrchestrator._sanitize_once()` 调用一次 `MessageSanitizer.sanitize()`，得到一份脱敏后的消息列表。
- **全链复用同一份**脱敏后消息：所有候选模型收到的 `messages` 完全相同（对象内容一致），切换时**不重新脱敏**。
- 单元测试 `tests/test_sanitizer_reuse.py` 用计数型 sanitizer 断言 `sanitize()` **只被调用一次**，并断言三个候选收到的消息列表相等、原始敏感值未出现在任何上游请求里。
- 默认实现 `RegexPiiSanitizer` 脱敏邮箱、手机号、身份证号、银行卡号（替换为固定标记）。

## 8. 流式：首个字节后才冻结切换

- 候选选择与「拉取第一个分片」都在**交给调用方之前**完成，因此首选模型在首个字节前失败仍可切换到备用模型（`tests/test_streaming.py::test_switch_is_possible_when_the_first_model_fails_before_the_first_byte`）。
- 一旦首个字节已交给调用方，切换即被冻结：上游中途断流只抛 `StreamInterruptedError` 并截断流，**不会**再调用任何备用模型（`tests/test_streaming.py::test_no_switch_happens_after_the_first_byte_was_emitted`）。
- 需要流式但模型不支持流式的候选，在选择阶段就被能力过滤跳过（`capability_mismatch` / `streaming_not_supported`）。

## 9. allow_fallback=false

关闭降级后，候选链只保留首选模型：首选失败即抛 `PREFERRED_PROVIDER_FAILED`，**备用模型调用次数为 0**（`tests/test_ac4_fallback_disabled.py` 断言计数为 0）。

## 10. HTTP 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/v1/chat/completions` | 非流式编排调用 |
| `POST` | `/v1/chat/completions/stream` | 流式编排调用 |
| `GET` | `/healthz` | 健康检查 |

请求体示例（全部为虚构数据）：

```json
{
  "messages": [{ "role": "user", "content": "summarize the fictional member note" }],
  "route_key": "default",
  "preferred_model_id": "fictional-model-a",
  "fallback_model_ids": ["fictional-model-b", "fictional-model-c"],
  "stream": false,
  "max_tokens": 512
}
```

## 11. 持久化与对接点

本单无外部依赖，用接口桩先行。落地时需要对接的位置：

| 对接点 | 当前实现 | 接入方要做什么 |
| --- | --- | --- |
| 路由与能力表 | `ai_model_route` / `ai_model_capability` 表 + `load_route()` / `load_capabilities()` | 由平台侧路由服务写入这两张表 |
| 切换记录落库 | `DatabaseSwitchRecorder`（写 `ai_model_switch_log`） | 把 `SwitchLog` 换成 `DatabaseSwitchRecorder(session, SwitchWriteContext(...))` |
| 供应商调用 | `ChatProvider` 协议 + `ScriptedProvider` 桩 | 实现一个真实的 provider 适配器，凭据从环境变量读 |
| 熔断状态 | `CircuitBreaker` 进程内 | 多实例部署时换成 Redis 存储的同语义实现 |

数据库表约定遵循平台标准：每张业务表都有 `id`（UUID）、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`（软删除）。

迁移脚本：`alembic/versions/20261203_0001_fallback_chain_tables.py`，执行方式：

```bash
export GATEWAY_DATABASE_URL=<由环境变量提供的连接串>
alembic upgrade head
```

## 12. 单元测试与验收标准对照

| 验收标准 | 测试文件 | 直接断言 |
| --- | --- | --- |
| AC1 首选熔断 open → 第一个请求由备用模型完成，`x_gw.fallback_used=true` | `tests/test_ac1_circuit_open.py` | 断言结果模型为备用模型、`fallback_used is True`、首选模型上游调用次数为 0、attempts 里 `reason_code == "circuit_open"`、切换记录 `from_model/to_model/reason` |
| AC2 提示词超出备用模型上下文 → 跳过并记 `capability_mismatch` | `tests/test_ac2_context_window.py` | 断言估算 token 超出窗口、该模型上游调用次数为 0、attempts 里 `reason_code == "capability_mismatch"`、`detail == "estimated_prompt_tokens_exceed_context_window"` |
| AC3 3 个模型全失败 → 502 `ALL_PROVIDERS_FAILED` 且列出 3 条原因 | `tests/test_ac3_all_failed.py` | 断言错误码、失败原因列表长度为 3 且逐项匹配、三个模型都被调用过、响应 JSON 中不含上游原始报错正文 |
| AC4 `allow_fallback=false` → 备用模型调用次数为 0 | `tests/test_ac4_fallback_disabled.py` | 断言备用模型 `calls` 长度为 0、首选模型被调用 1 次、错误码为 `PREFERRED_PROVIDER_FAILED` |

附加覆盖：

- `tests/test_switch_records.py`：切换记录只含 `from_model / to_model / reason`，`reason` 严格取三个枚举值之一，其它值写入即抛 `ValueError`。
- `tests/test_sanitizer_reuse.py`：脱敏函数只被调用一次；三个候选收到同一份脱敏后消息；原始敏感值不出现在上游请求里。
- `tests/test_streaming.py`：首个字节前可切换；首个字节后不再切换（备用模型调用次数为 0）；不支持流式的模型被跳过。
- `tests/test_capability_filter.py`：能力过滤 6 条规则与 token 估算公式的逐条断言。
- `tests/test_api_http.py`：HTTP 层响应头 `x_gw.fallback_used`、502 响应体与 3 条失败原因。
- `tests/test_repository.py`：切换记录落库与软删除过滤。
- `tests/test_circuit_breaker.py`：熔断器开启、复位与自动闭合。
- `tests/test_demo.py`：演示脚本与四条验收标准一致。

## 13. 已知边界

- 熔断器状态保存在进程内，多实例部署需要换成共享存储（本单为单进程实现）。
- token 估算是近似算法（字符数法），不是厂商真实分词器；真实分词结果可能与估算有偏差，因此判定用「估算值严格大于窗口」的保守规则。
- 重试退避目前按固定间隔，未实现指数退避与抖动。
- 流式切换只覆盖「首个字节前」的选择阶段；首个字节后的分片级重试未实现。
- 供应商侧限流未做全局配额控制，失败直接按 `upstream_rate_limited` 计入失败原因。
