# 设计说明

## 1. 系统边界

该项目把 Agent 定义为一个受控状态转换循环：

```text
decision_t = LLM(context(state_t))
event_t    = execute(decision_t)
state_t+1  = reduce(state_t, event_t)
```

模型只负责选择下一步动作。工具白名单、参数校验、执行、状态持久化、最大步骤和
错误处理全部由确定性的 Runtime 控制。

## 2. 核心不变量

1. 模型不能直接执行函数，只能产生结构化调用建议。
2. 未注册工具永远不会执行。
3. 参数在进入工具前必须通过 Schema 校验。
4. 每次有副作用的工具调用前，先持久化调用意图。
5. 工具结果必须回灌给模型，不能由 Runtime 猜测最终回答。
6. 每个用户输入最多执行 `max_steps_per_run` 个决策步骤。
7. `(user_id, session_id)` 是 Session 的唯一隔离边界。
8. 权威工具状态独立于自然语言摘要保存。

## 3. 单次请求时序

```text
Client
  │ input
  ▼
Runtime ──load──► SessionStore
  │
  ├─ append user message + save
  ├─ compress context when necessary
  ├─ build context with schemas
  ├─ call LLM
  ├─ parse decision
  │
  ├─ final ─► save answer ─► return
  │
  └─ tool_call
       ├─ save tool intent
       ├─ validate name and arguments
       ├─ execute with timeout boundary
       ├─ save tool result
       └─ continue loop
```

## 4. 失败语义

| 失败点 | 行为 |
|---|---|
| 模型网络错误 | 有界重试，耗尽后返回 `model_error` |
| 非法模型输出 | 添加格式修复请求，有界重试 |
| 未知工具 | 产生失败 Tool Result，交给模型重新决策 |
| Schema 错误 | 产生包含具体路径的失败 Tool Result |
| 工具异常 | 捕获异常类型与消息，不让 Runtime 崩溃 |
| 工具超时 | 返回超时 Tool Result |
| 无限循环 | 达到 `max_steps_per_run` 后终止 |
| Context 过长 | 压缩旧消息，保留最近消息和权威状态 |

## 5. Session 范围

本题要求同一用户的多个窗口互不影响，因此 Todo 被定义为 Session Scope：

```text
(user-a, window-1) → history-1 + todos-1
(user-a, window-2) → history-2 + todos-2
```

若业务要求跨窗口共享 Todo，应增加独立的 UserStore，而不是破坏 Session 隔离。

## 6. 关于“思考过程”

模型协议使用简短的 `reason` 解释为什么需要某个工具。完整 Chain of Thought：

- 不是执行循环的必要数据；
- 会增加 Context 成本；
- 容易把不可靠中间推理当成事实；
- 不适合作为审计依据。

因此 Trace 保存输入、决策、调用、结果和错误，而不依赖完整思维链。

## 7. 已知边界

- SQLite 适合单机 MVP，不适合大量分布式写入。
- 线程超时无法安全终止已经开始执行的 Python 函数。
- 自定义 Schema Validator 只实现当前工具需要的 JSON Schema 子集。
- 基础摘要是确定性的压缩，不具备完整语义归纳能力。
- OpenAI-compatible Adapter 当前采用非流式 Chat Completions。

这些边界均在核心接口之外，后续可以替换具体实现而不重写 Runtime 循环。

