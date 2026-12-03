# 验收标准逐条实测记录

所有数值由命令现算，原始输出见同目录日志文件。

| AC | 状态项 | 期望值 | 实测值 | 证据文件 |
| --- | --- | --- | --- | --- |
| AC1 | 首选熔断 open 时的完成模型 | 备用模型（fictional-model-b） | fictional-model-b | `docs/checks/pytest-full.log`、`docs/checks/demo-scenarios.log` |
| AC1 | 首选模型上游调用次数 | 0（第一个请求就由备用模型完成） | 0 | `tests/test_ac1_circuit_open.py` |
| AC1 | 响应头 x_gw.fallback_used | true | true | `tests/test_ac1_circuit_open.py::test_http_response_of_the_same_scenario_carries_the_fallback_used_header` |
| AC1 | attempts 摘要中的跳过原因 | circuit_open | circuit_open | `docs/checks/demo-scenarios.log`（ac1_circuit_open） |
| AC1 | 切换记录 reason | circuit_open | circuit_open | `docs/checks/demo-scenarios.log`（ac1_circuit_open switches） |
| AC2 | 提示词估算 token（备用模型 b 窗口 512） | 大于 512 | 1307 | `tests/test_ac2_context_window.py::test_model_beyond_its_context_window_is_skipped_with_capability_mismatch` |
| AC2 | 被跳过的模型上游调用次数 | 0 | 0 | `tests/test_ac2_context_window.py` |
| AC2 | 跳过原因 | capability_mismatch | capability_mismatch | `docs/checks/demo-scenarios.log`（ac2_context_window） |
| AC2 | 切换记录 reason | capability_mismatch | capability_mismatch | `docs/checks/demo-scenarios.log`（ac2_context_window switches） |
| AC3 | 全链失败错误码 | ALL_PROVIDERS_FAILED | ALL_PROVIDERS_FAILED | `docs/checks/demo-scenarios.log`（ac3_all_failed） |
| AC3 | 失败原因条数 | 3 | 3 | `tests/test_ac3_all_failed.py::test_three_failing_models_produce_502_with_three_failure_reasons` |
| AC3 | 三条失败原因 | upstream_timeout / upstream_rate_limited / upstream_server_error | upstream_timeout / upstream_rate_limited / upstream_server_error | `docs/checks/demo-scenarios.log`（ac3_all_failed failure_reasons） |
| AC3 | 响应体含上游原始报错正文 | 不含 | 不含（断言 `UPSTREAM_SECRET_TEXT not in payload`） | `tests/test_ac3_all_failed.py`、`tests/test_api_http.py::test_http_answer_is_502_with_the_error_code_and_three_reasons` |
| AC3 | HTTP 状态码 | 502 | 502 | `tests/test_api_http.py` |
| AC4 | allow_fallback=false 时备用模型调用次数 | 0 | 0 | `tests/test_ac4_fallback_disabled.py::test_no_fallback_model_is_called_when_fallback_is_disabled` |
| AC4 | allow_fallback=false 时首选模型调用次数 | 1 | 1 | `tests/test_ac4_fallback_disabled.py` |
| AC4 | 直接报错码 | PREFERRED_PROVIDER_FAILED | PREFERRED_PROVIDER_FAILED | `docs/checks/demo-scenarios.log`（ac4_fallback_disabled） |
| 附加 | 脱敏函数被调用次数 | 1 | 1 | `tests/test_sanitizer_reuse.py::test_sanitizer_is_called_exactly_once_even_with_three_candidates` |
| 附加 | 三个候选收到的消息 | 完全一致 | 完全一致 | `tests/test_sanitizer_reuse.py::test_every_candidate_receives_the_same_sanitized_messages` |
| 附加 | 首个字节后是否切换 | 不切换 | 不切换（备用模型调用次数 0） | `tests/test_streaming.py::test_no_switch_happens_after_the_first_byte_was_emitted` |
| 附加 | 首个字节前是否允许切换 | 允许 | 允许（切到 fictional-model-b） | `tests/test_streaming.py::test_switch_is_possible_when_the_first_model_fails_before_the_first_byte` |
| 附加 | 切换记录字段 | 仅 from_model / to_model / reason | 仅三项 | `tests/test_switch_records.py::test_switch_record_contains_only_the_three_fields` |
| 附加 | reason 取值范围 | 三个枚举值之一 | 三个枚举值之一（其它值写入即 ValueError） | `tests/test_switch_records.py::test_switch_log_rejects_a_reason_outside_the_three_allowed_values` |

## 测试规模

- 用例总数：47（`python -m pytest -q` 末行 `47 passed, 1 warning in 3.77s`）
- 测试文件：11 个（`tests/` 目录下）
- 断言直接指向四条验收标准的用例：4 个（每个 AC 一个主用例文件）
- 演示脚本输出：`docs/checks/demo-scenarios.log`（4 个场景，EXIT_CODE=0）
- 干净克隆复跑：`docs/checks/pytest-clean-clone.log`（`git clone` 后在 `clean/` 目录复跑，EXIT_CODE=0，47 passed）
