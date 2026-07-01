# Minimal Agent Runtime

```text
用户输入 → LLM 决策 → 工具执行 → 结果回灌 → 继续决策或最终回答
```

开发过程中使用了 Codex 辅助需求拆解、代码生成和测试。主要 Prompt、采用过的
方案以及真实排错过程见
[`AI Prompt 与问题解决记录.md`](AI%20Prompt%20与问题解决记录.md)。
终端演示可参考 [`DEMO_RECORDING_SCRIPT.md`](DEMO_RECORDING_SCRIPT.md)。
架构题的完整回答见 [`ARCHITECTURE_QA.md`](ARCHITECTURE_QA.md)。

## 1. 当前实现

- 自行实现 `AgentRuntime` 主循环；
- 四个工具：`calculator`、`search`、`weather`、`todo`；
- 工具注册、描述和参数 Schema；
- LLM 输出解析及一次格式修复；
- SQLite Session 持久化；
- 同一用户多个窗口隔离和恢复；
- 普通追问与基于历史信息继续调用工具；
- 基础 Context 压缩；
- 最大步骤、模型重试、工具超时和异常回灌；
- JSONL Trace；
- 43 项标准库 `unittest` 测试。

运行环境为 Python 3.11+，项目代码没有第三方 Python 依赖。

## 2. 先运行起来

### 2.1 离线验收

离线 Demo 使用 `ScriptedLLM`，不访问网络，也不需要 API Key：

```powershell
python -m mini_agent.demo
```

它会演示：

```text
查上海天气
  → weather
  → 根据天气添加待办
  → todo
  → 最终回答
  → 在同一 Session 中追问刚才的天气
```

### 2.2 运行测试

```powershell
python -m unittest discover -s tests -v
```

本项目最后一次本地执行结果：

```text
Ran 43 tests
OK
```

测试不调用真实 LLM。模型响应由 `ScriptedLLM` 按脚本返回，所以可以稳定覆盖
多步调用、解析失败、工具错误和无限循环等分支。

### 2.3 连接 DeepSeek

复制 `.env.example` 为 `.env`：

```dotenv
LLM_BASE_URL=https://api.deepseek.com
LLM_API_KEY=替换为自己的Key
LLM_MODEL=deepseek-v4-flash
LLM_TIMEOUT_SECONDS=60
```

`.env` 已被 `.gitignore` 排除，不应上传到代码仓库。

启动一个窗口：

```powershell
python -m mini_agent.cli --user user-a --session window-1
```

可以输入：

```text
请查询上海天气，并根据天气添加一条合适的待办。
```

另开终端启动窗口 2：

```powershell
python -m mini_agent.cli --user user-a --session window-2
```

再次使用 `window-1` 启动时，会恢复窗口 1 的历史：

```powershell
python -m mini_agent.cli --user user-a --session window-1
```

一次性运行：

```powershell
python -m mini_agent.cli `
  --user user-a `
  --session window-1 `
  --once "计算23乘以19"
```

退出交互模式：

```text
:quit
```

## 3. 系统设计

```text
CLI
 │
 ▼
AgentRuntime ───────────────► SQLiteSessionStore
 │                                  ▲
 ├── ContextManager ────────────────┤
 │          │
 │          ▼
 ├── LLM Client ──► DecisionParser
 │                         │
 │                final ◄──┤
 │                         │ tool_call
 └── ToolRegistry ─► Schema Validator ─► Tool Executor
             ▲                                  │
             └──────── result 回灌 ─────────────┘

模型调用、解析、工具执行和结束状态 ─► JSONL Trace
```

Runtime 每一步只接受两种模型输出。

调用工具：

```json
{
  "type": "tool_call",
  "reason": "需要先查询上海天气",
  "tool": {
    "name": "weather",
    "arguments": {"city": "上海"}
  }
}
```

返回结果：

```json
{
  "type": "final",
  "answer": "上海今天有小雨，已添加带伞待办。"
}
```

模型不能直接执行 Python 函数。Runtime 会检查工具是否注册、参数是否符合 Schema，
然后才执行工具。工具执行结果作为下一步 Context 返回给模型，由模型判断继续调用
还是生成最终答案。

## 4. Memory 放在哪里

这个项目没有接向量数据库。题目需要的 Memory 主要是对话状态和工具状态，
保存在 `SessionState`：

```text
SessionState
├── user_id
├── session_id
├── messages
├── summary
├── tool_state
├── compression_count
└── created_at / updated_at
```

SQLite 中使用 `(user_id, session_id)` 作为联合主键。完整 Session 被序列化为
JSON，存放在 `sessions` 表的 `payload` 字段。

各字段职责：

- `messages`：最近的用户消息、模型决策、最终回答和工具结果；
- `summary`：被压缩的较早对话；
- `tool_state`：Todo 等不能依赖自然语言摘要的权威状态；
- `compression_count`：记录当前 Session 压缩过多少次。

Todo 当前是 Session Scope。`window-1` 与 `window-2` 即使属于同一个用户，也不会
共享待办。这是为了满足题目的窗口隔离要求。

## 5. Memory 什么时候召回

每次调用：

```python
runtime.run(user_id, session_id, user_input)
```

都会先从 SQLite 按 `(user_id, session_id)` 加载 Session。当前输入写入 Session
之后，在每一次 LLM 决策前，`ContextManager` 都会重新构造 Context：

```text
System Prompt 与工具 Schema
  + 较早对话 summary
  + tool_state 权威状态
  + 最近 messages
  + 当前用户输入或最新工具结果
```

因此有两个召回时机：

1. **一次新用户请求开始时**：恢复之前窗口的历史和工具状态；
2. **同一次 Agent Loop 的每一步之前**：把刚执行完的工具结果放回 Context。

第二点很重要。如果工具结果没有回灌，模型只能决定调用工具，却无法根据结果继续
调用 Todo 或回答用户。

## 6. Context 过长怎么处理

当前默认配置位于 `mini_agent/context.py`：

```text
消息数量超过 20 条，或消息字符数超过 16000
  → 压缩较早消息
  → 保留最近 8 条原始消息
  → summary 最多 6000 字符
  → 单条工具结果放入 Context 时最多 4000 字符
```

基础压缩使用确定性摘要，不会额外调用 LLM。这样比较容易测试，也避免摘要失败
阻塞主流程。

压缩只处理历史消息，不处理 `tool_state`。即使早期“添加待办”的聊天记录已经
被压缩，待办本身仍以结构化数据保存。

## 7. 工具实现

### calculator

使用 Python AST 白名单解析算术表达式，支持 `+ - * / // % **` 和括号，没有
直接使用 `eval`。

### search

搜索一个固定的 Mock 知识库。这样测试结果不受网络和搜索排序变化影响。

### weather

返回固定城市的 Mock 天气。它与 Todo 组合后可以验证连续工具调用。

### todo

支持：

```text
add
list
complete
```

Todo 保存在当前 `SessionState.tool_state`，工具执行后由 Runtime 持久化。

自定义工具可以直接注册：

```python
@registry.tool(
    name="echo",
    description="返回输入文本",
    parameters={
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    },
)
def echo(arguments, context):
    return arguments["text"]
```

## 8. 异常与 Trace

已处理的主要异常：

- 模型请求失败：有限次数重试；
- 模型输出不是合法 JSON：追加格式修复请求；
- 未知工具：生成失败 Tool Result，并交给模型重新判断；
- 参数不符合 Schema：返回具体字段错误；
- 工具抛出异常或超时：Runtime 不崩溃；
- 模型持续调用工具：达到 `max_steps_per_run` 后结束。

默认运行文件：

```text
.data/sessions.db
.data/trace.jsonl
```

Trace 事件包括：

```text
run_started
model_call_started / finished / failed
decision_parsed / parse_failed
tool_call_started / finished
context_compressed
run_finished
```

查看中文 Trace 时，Windows PowerShell 需要显式指定 UTF-8：

```powershell
Get-Content -Encoding UTF8 .data\trace.jsonl
```

## 9. 测试覆盖

43 项测试覆盖了：

- 直接回答；
- 四个内置工具；
- weather → todo 连续工具调用；
- 普通对话追问；
- 基于历史信息继续调用工具；
- 同一用户两个 Session 隔离和恢复；
- Context 压缩；
- 非法 JSON 修复；
- 未知工具、Schema 错误、工具异常和超时；
- 模型重试；
- 最大步骤终止；
- SQLite 持久化；
- Trace 写入和敏感字段脱敏。

## 10. 当前边界

- Search 和 Weather 是 Mock；
- 当前只有 CLI，没有网页；
- SQLite 和进程内 Session 锁面向单机运行；
- 线程超时不能强制终止已经开始执行的 Python 函数；
- JSON Schema Validator 只实现了本项目使用到的子集；
- Context 压缩是基础摘要，没有语义检索。
