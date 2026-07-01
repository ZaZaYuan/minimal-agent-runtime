## 一、主要 Prompt 记录

### Prompt 1：根据题目约束收敛实现边界

```text
题目要求是：从零实现一个最小可用 Agent。

约束如下：
1. 不能依赖 LangGraph、AutoGen 等现有 Agent 框架完成主流程；
2. 核心 Agent Runtime 需要自行实现；
3. 需要支持用户输入、模型判断、工具调用、工具结果回灌和最终回答；
4. 至少实现 calculator、search 和一个自定义工具；
5. 每个工具都要包含名称、描述和参数 Schema，由 LLM 自主决定是否调用；
6. 需要多 Session 隔离、持续对话、追问、最大轮次限制和基础 Context 压缩；
7. 需要异常处理、工具调用 Trace，以及覆盖以上功能的测试。

请你不要急着写代码，先帮我收敛 MVP 边界。

我希望第一版不是功能堆砌，而是围绕 Agent Runtime 的核心闭环展开。请从以下角度帮我设计：
1. 哪些模块是必须实现的，哪些模块应该延后；
2. 为什么先做 CLI，而不是 Web UI；
3. Agent Runtime、Tool Registry、Session Store、Context Manager、Trace Logger、LLM Client 的职责边界分别是什么；
4. 主循环应该怎样设计，才能让面试官一眼看出不是简单封装一次 LLM 请求；
5. 哪些地方需要保留扩展点，方便后续接入真实搜索、天气、向量数据库或多 Agent。
```



------

### Prompt 2：生成代码前先固定架构约束

```text
请基于上面的 MVP 范围完成项目实现，但实现前先固定几个工程约束，避免代码变成一次性 Demo。

实现要求：
1. Agent Loop 必须自己写，不能把核心流程隐藏在第三方 Agent 框架里；
2. LLM Client 要抽象成接口，保证真实模型和 Fake LLM 可以无缝切换；
3. 单元测试不能依赖真实模型输出，必须用 ScriptedLLM 构造稳定的 tool_call 和 final；
4. Session 不能用全局 messages 变量糊弄，要支持 user_id + session_id 维度隔离；
5. Tool 调用必须统一经过 Registry 查询、参数 Schema 校验、异常捕获和 Trace 记录；
6. Context 压缩只能压缩历史消息，不能破坏 Todo 等结构化工具状态；
7. 最大轮次限制、未知工具、非法参数、工具异常、模型输出格式错误都要有兜底；
8. 代码结构要适合面试展示，核心类职责清楚，主流程能直接读出来。

请生成一个标准库优先的 Python 项目，优先保证可运行、可测试、可解释。
```



------

### Prompt 3：用测试反推实现完整性

```text
现在请不要只给我能跑通一次的代码，而是补齐测试。

测试目标不是追求覆盖率数字，而是证明这个 Agent Runtime 的关键能力真实存在。

请至少覆盖以下场景：
1. 用户输入后模型直接 final；
2. calculator 工具调用成功；
3. search 工具调用成功；
4. 自定义工具调用成功；
5. 一个请求中连续调用多个工具，再返回 final；
6. 多轮对话中，后续问题能利用历史上下文；
7. 同一个 user_id 下不同 session_id 的状态互不污染；
8. Session 持久化后可以重新加载；
9. Context 超过阈值后会触发压缩；
10. 压缩后 Todo 等 tool_state 仍然保留；
11. 未知工具、缺少参数、参数类型错误、工具异常、工具超时都能返回可控错误；
12. 模型输出非法 JSON 时，Parser 或修复逻辑能兜底；
13. 最大轮次限制能阻止无限 tool_call；
14. Trace 能记录工具调用开始、结束、成功、失败，并且不泄露敏感字段。

请使用 unittest 和 Fake LLM，避免依赖 pytest、jsonschema 或真实 API。
```

这一轮的思路是用测试倒逼 Runtime 完整性，而不是只验证“某个样例能跑”。
由于本地环境没有 `pytest` 和 `jsonschema`，项目最终选择标准库优先：

- 测试框架使用 `unittest`；
- 参数校验实现项目需要的 JSON Schema 子集；
- HTTP 请求使用 `urllib`；
- Session 使用 `sqlite3`。

这个取舍体现了效率和交付意识：为了让面试官解压后直接运行，项目减少了外部依赖，把复杂度集中在 Agent Runtime 本身，而不是依赖安装和环境配置上。

------

### Prompt 4：接入真实模型时控制安全边界

```text
现在我要接入真实 DeepSeek API，请你帮我完成真实模型联调。

但要遵守以下安全和工程要求：
1. API Key 只能放在本机 .env 文件中，不能写进代码、README、测试文件或 Trace；
2. .gitignore 必须排除 .env、sessions.db、trace.jsonl 等本地运行数据；
3. README 只能提供 .env.example，不能出现真实 Key；
4. LLM Client 从环境变量读取 base_url、model、api_key；
5. Fake LLM 测试必须继续可运行，不能因为接入真实模型而依赖网络；
6. Trace 中不能记录 Authorization、API Key 或完整请求头；
7. 联调只做两个最小用例：
   - 直接回答：验证 API 连通；
   - 查询天气并添加待办：验证 tool_call → tool_result → final 的完整 Loop。

请在不破坏原有测试结构的前提下完成接入。
```



------

### Prompt 5：根据真实问题反向修正实现

```text
现在请根据实际运行结果，不要只看代码表面是否合理，而要帮我定位测试失败和运行异常背后的工程原因。

当前现象包括：
1. SQLite 持久化测试在 Windows 下出现 TemporaryDirectory 无法删除；
2. PowerShell 读取 trace.jsonl 时中文乱码，ConvertFrom-Json 失败；
3. 模型输出有时不是严格 JSON，需要 Parser 兜底；
4. 工具执行超时后要给 Runtime 返回可控错误；
5. Context 压缩后不能丢失 Todo 的结构化状态。

请你按照“现象 → 原因 → 修复方式 → 为什么这样修”的格式分析，并直接修改代码或文档。
注意不要为了让测试通过而硬编码样例，要修复真正的边界问题。
```



------

### Prompt 6：整理提交材料，保留真实开发痕迹

```text
请根据当前项目的真实实现和真实运行结果，整理最终提交材料。

要求：
1. 修改 README，说明项目定位、运行方式、测试方式和核心能力；
2. 补充 DESIGN.md，解释 Agent Runtime、Tool Registry、Session Store、Context Manager、Trace Logger、LLM Client 的设计；
3. 不要虚构 commit、耗时、人工手写比例或没有发生过的调试过程；
4. 问题记录必须来自真实执行结果，例如依赖缺失、SQLite 文件句柄、PowerShell 编码、模型输出协议、Trace 脱敏等；
5. 需要说明 Memory 的召回时机和放置方式：
   - summary：保存较早对话的压缩摘要；
   - recent messages：保留最近几轮对话和工具结果；
   - tool_state：保存 Todo 等权威结构化状态；
6. 需要如实写出项目边界：
   - Search 和 Weather 是 Mock；
   - 线程超时无法强制杀死 Python 函数；
   - SQLite 适合本地 MVP，不适合多实例部署；
   - 当前没有 Web UI；
```

------

### Prompt 7：补充 Agent 架构题回答

```text
请再写一个 Markdown，回答图片中的架构题。需要覆盖：
1. 多模态输入 first token 优化和长对话 Context 压缩；
2. 半年级 Memory 召回、经典分层和行业趋势；
3. 长任务目标保持和每天 9 点自动复盘；
4. 异步工具、完成通知和 Session busy 时的并发处理；
5. Claude Code 与 GLM / 豆包 Function Calling 的差异；
6. OpenHands 状态机的优缺点和更工程化的实现方式。

回答要结合当前项目，明确哪些已经实现、哪些只是后续设计。
涉及外部框架和模型协议的内容先核对官方资料。
```

最终回答保存在 `ARCHITECTURE_QA.md`。文档没有把当前同步 CLI 包装成异步生产
系统，而是以现有实现为起点说明演进方案。



## 二、问题解决记录

### 1. 先确定“最小”边界

一开始容易把题目扩展成工作流编辑器、多 Agent、向量数据库和 Web UI。重新对照
题目后，保留了以下最小闭环：

```text
用户输入
  → 构造 Context
  → LLM 返回 tool_call 或 final
  → 校验并执行工具
  → 工具结果写回 Session
  → 再次调用 LLM
```

搜索和天气允许 Mock，因此没有把时间花在第三方搜索、天气服务的鉴权和限流上。
为了覆盖题目给出的“查天气并记待办”，最终实现了四个工具，而不是刚好三个。

### 2. 没有使用 pytest 和 jsonschema

开发环境中检查到：

```text
Python 3.11.9
No module named pytest
No module named jsonschema
```

为了让面试官解压后直接运行，项目改为只使用标准库：

- 测试使用 `unittest`；
- 工具参数校验实现了本项目需要的 JSON Schema 子集；
- HTTP 请求使用 `urllib`；
- Session 使用 `sqlite3`。

这不是要重新实现完整 JSON Schema。当前只支持工具实际用到的 `type`、
`required`、`properties`、`additionalProperties`、`enum`、长度和数值范围。

### 3. 模型输出协议的取舍

最初有两个方案：

1. 依赖某一家模型的原生 Function Calling；
2. 在 System Prompt 中提供工具 Schema，要求模型返回统一 JSON。

项目选择第二种。这样 `DecisionParser`、格式修复和 Runtime Loop 都能直接展示，
也方便测试时用 `ScriptedLLM` 替代真实 API。

协议只允许两种结果：

```json
{"type":"tool_call","reason":"简短说明","tool":{"name":"weather","arguments":{"city":"上海"}}}
```

```json
{"type":"final","answer":"最终回复"}
```

没有保存完整思维链。`reason` 只是工具选择的简短说明，Trace 关注实际决策和结果。

### 4. Session 不能只是一个 messages 全局变量

题目中的两个窗口要求同一用户也必须隔离，因此存储键使用：

```text
(user_id, session_id)
```

Todo 放在 `SessionState.tool_state`，而不是全局用户状态。这样：

```text
(user-a, window-1) → messages-1 + todos-1
(user-a, window-2) → messages-2 + todos-2
```

如果未来产品要求跨窗口共享 Todo，应增加 User Scope 存储，而不是让两个 Session
直接共享历史。

### 5. Windows 下 SQLite 临时文件无法删除

第一轮测试运行了 41 项，其中 40 项通过，SQLite 持久化测试失败：

```text
PermissionError: [WinError 32]
另一个程序正在使用此文件，进程无法访问 sessions.db
```

原因不是 SQLite 数据未提交，而是错误地认为：

```python
with sqlite3.connect(path) as connection:
    ...
```

离开 `with` 后会关闭连接。实际上这个上下文管理器负责事务提交或回滚，不负责
关闭连接。Windows 对仍打开的文件句柄更敏感，所以 `TemporaryDirectory` 清理失败。

修复方式：

```python
from contextlib import closing

with closing(self._connect()) as connection:
    ...
    connection.commit()
```

修复后 SQLite 测试和全套测试均通过。

### 6. Context 压缩后仍要保留权威状态

如果只把所有历史消息压成一段自然语言，Todo ID、完成状态等信息可能丢失。因此
Context 被拆成三类：

- `summary`：较早对话的压缩文本；
- `recent messages`：最近消息和工具结果；
- `tool_state`：Todo 等权威结构化状态。

压缩只处理消息，不删除 `tool_state`。这也是后续追问仍能操作之前待办的原因。

### 7. 检查 Trace 时遇到 PowerShell 编码问题

`trace.jsonl` 使用 UTF-8 写入。第一次在 Windows PowerShell 中直接
`Get-Content`，中文按系统默认编码读取，出现乱码并导致 `ConvertFrom-Json`
报错。文件本身没有损坏。

改为显式指定编码：

```powershell
Get-Content -Encoding UTF8 .data\trace.jsonl
```

随后确认 weather、todo 的开始/结束事件完整，且 Trace 中没有 API Key 或
Authorization 字段。
