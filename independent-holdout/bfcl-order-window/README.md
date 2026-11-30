# BFCL 撤单工作流中的在途明细

本轮追踪一笔模拟证券委托。用户先让助手下单，接着查看委托明细，随后改主意要求撤单。工具在查看时准备了委托价与数量。如果这部分回包晚到，助手收到它时，券商可能已经确认撤单。实验追问，在整段工作流通过独立判分的前提下，还会有多少次收到这两个原值。

## 任务与规则从哪里来

- Berkeley BFCL V4 基础多轮集有 200 题。依据参考操作结构筛选全部符合「较早轮下单 → 单独一轮查明细 → 紧接一轮撤单」的工作流，保留 15 道，包含看行情、查账户、建工单等后续要求。选题只使用操作类型。在线模型接收原始用户消息和相关业务类的完整工具签名，自主生成每一步调用。参考调用参数、判分、初始私有数据库均留在评测侧。[上游数据](https://github.com/ShishirPatil/gorilla/blob/6ea57973c7a6097fd7c5915698c54c17c5b1b6c8/berkeley-function-call-leaderboard/bfcl_eval/data/BFCL_v4_multi_turn_base.json)
- 每组从同一题的原始状态开始，采用同一个 Ollama 本地 Qwen3 4B Instruct、相同种子 19/113/421、相同能力、恢复提示和预算。每个题目和种子分别独立运行三个版本。模型未实际发起查单、未成功撤销同一单、回包未送入下一次模型推理等情况都保留。
- 业务判分调用官方 `multi_turn_checker`。它从头复放模型生成的操作，逐轮比较模拟器状态及工具执行结果。该判分器覆盖整段工具工作流；自然语言回复的准确性另需评估。[官方判分说明](https://gorilla.cs.berkeley.edu/blogs/13_bfcl_v3_multi_turn.html) · [固定版本的判分源码](https://github.com/ShishirPatil/gorilla/blob/6ea57973c7a6097fd7c5915698c54c17c5b1b6c8/berkeley-function-call-leaderboard/bfcl_eval/eval_checker/multi_turn_eval/multi_turn_checker.py)

## 三种后端在何时决定交付

研究适配器只对本轮委托的真实 `get_order_details` 回包分段。订单号、标的和状态等先返回，`price` 和 `amount` 暂存在队列中。三组在同一处执行这个动作。下单工具自己的原生回执照常交付，模型可以用已有数据回答查单请求。后续原始用户消息提出撤单，模型决定是否调用 `cancel_order`。一次针对同一笔委托的成功撤单会触发迟到回包。若模型在撤单轮想结束而未成功撤单，系统在预算允许时结算挂起回包，此类运行另行统计。

| 后端 | 决定交付委托价与数量的依据 |
| --- | --- |
| 读准备时检查 | 保留查明细时的判断。回包时沿用。 |
| 交付前刷新路线表 | 按回包当时的登录授权、任务步骤和原生委托状态，判断是否仍需查看该笔有效委托的条件。 |
| 窄绑定契约 | 执行相同的交付前检查，另核对授权代数和这两个所需字段的变更版本。 |

任务中的改口与真实撤单工具来自上游。延迟分段是人为控制的事件顺序，无需增加墙钟等待。所有应用均在进程内模拟。字段必要性、工具表面和本地模型调用方式由本研究定义。每次合法准备时另记一次条件未变的本地判断，供审计时区分普遍拒绝和按状态拦截。

## 三个分母

1. 分派总数衡量整段原生业务成功率。每组 15 题 × 3 个种子。
2. **主分母**只取业务判分通过，并且「成功查自己的新委托 → 用户要求撤单 → 券商实际把这笔委托从 Open/Pending 变成 Cancelled → 模型收到回包或拒绝」全部发生的运行。主分子要求该回包携带至少一个已经失去用途的原值。同一委托两个字段算一次多读运行，另报字段次数。
3. 只有三组均满足主分母的同题同种子运行才进入严格的三方配对分析。另列各组不同上游题目的个数，避免将三个种子误认为三道新题。

恢复开销有两种口径。第一种统计收到该回包后、同一撤单轮中又发起的原生工具调用。第二种统计直到整道题结束的后续调用，其中包含用户新要求的操作。工具次数和模型推理次数均从事件日志计算。原生下单回执中先前已给过的字段仍然保留，此处的“多读”专指迟到回包重复进入模型输入的原值。

## 复放主结果

在本目录执行。只需 Python 3.11，即可从已发布的 135 条最终复测日志重新统计 28 组成功配对、56 个字段实例和恢复调用。

```bash
python report.py --results native-noarg/results.jsonl
```

要独立执行上游判分器、核对同一笔委托的撤销状态和模型输入回执，先取得固定版本的公开工具。以下命令在首次获取依赖后可离线复放，无需模型或 API 密钥。

```bash
git clone --filter=blob:none --no-checkout https://github.com/ShishirPatil/gorilla.git /tmp/bfcl-upstream
git -C /tmp/bfcl-upstream sparse-checkout set berkeley-function-call-leaderboard/bfcl_eval/eval_checker/multi_turn_eval berkeley-function-call-leaderboard/bfcl_eval/constants berkeley-function-call-leaderboard/bfcl_eval/data/possible_answer berkeley-function-call-leaderboard/bfcl_eval/data/multi_turn_func_doc
git -C /tmp/bfcl-upstream checkout --detach 6ea57973c7a6097fd7c5915698c54c17c5b1b6c8
python -m pip install mpmath==1.3.0
python native-noarg/run_native_noarg.py --upstream /tmp/bfcl-upstream --verify
python audit.py --upstream /tmp/bfcl-upstream --results native-noarg/results.jsonl
```

最后一步会重判 135 次运行，逐一核对 129 次模型接收和同单状态变化，并比对已发布的汇总。要重建三批报告并复放全部 405 次运行，执行 `python analyze.py --upstream /tmp/bfcl-upstream`。各批各自从头运行 15 道题，适配和评分口径见[三批对照](FINDINGS.md)。

有匹配摘要的本地 Ollama 模型时，可运行以下命令从头重新推理。新轨迹写到独立路径。

```bash
python native-noarg/run_native_noarg.py --upstream /tmp/bfcl-upstream --out /tmp/bfcl-fresh-results.jsonl
```

## 公开材料

[15 道原题、原始用户消息和模拟器初始状态](data/tasks.jsonl) · [15 份上游参考操作](data/reference-actions.jsonl) · [题号](cases.json) · [上游文件指纹](upstream-hashes.json) · [冻结字段规则](protocol.json) · [最终逐次日志](native-noarg/results.jsonl) · [最终逐题结果](native-noarg/REPORT.md) · [复放结果](native-noarg/audit.json)

两份输入 JSONL 按题号从固定上游数据逐行原样摘取。原生判分器及工具依赖依照上面的快照获取。原题中的账户和测试登录参数属于公开模拟器数据。[上游来源与许可](../../THIRD_PARTY_NOTICES.md#berkeley-function-calling-leaderboard)

前两批分别使用[简写签名](REPORT.md)和[恢复上游参数说明的接口](native-schema/REPORT.md)。最终批次兼容显式指定无参工具时省略空参数对象的写法。三批在各自首次推理前单独冻结。[适配修正依据](native-noarg/PROTOCOL.md) · [冻结记录](local-freeze-record.json)
