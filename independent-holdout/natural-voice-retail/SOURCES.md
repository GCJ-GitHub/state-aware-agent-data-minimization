# 可观测性核验

| 来源 | 能观察什么 | 如何进入本轮数字 |
| --- | --- | --- |
| Sierra τ-Voice 英文零售，2026 年 10 月公开提交 | 上游原始任务、逐 tick 对话、工具参数与结果、按调用 ID 的原生时间日志、上游奖励。全双工语音在实际模型服务上运行，订单与顾客由基准模拟。 | 主对照，用原始调度日志的模型适配器入队时间做最后一个有调用 ID 的观测点。 |
| Sierra τ-Voice 英文零售，2026 年 3 月公开提交 | 原始任务、工具返回时刻和真实 tick 顺序。编排器把本 tick 工具结果作为下一 tick 的 Agent 输入；归档无主批同粒度的逐调用入队日志。 | 辅助对照，单独计数，不把下一 tick 的开始时间当作精确交付时间。 |
| OpenHands Feedback，公开快照 facf4560 | 275 条用户主动公开的真实会话。阅读文件在发布表里有独立的 action 和 observation，轨迹有时钟。7 条显式文件读取结果的 extras 只有 path，缺少可核验的原始调用关联 ID。发布方去除了个人信息；反馈可以在运行途中提供。 | 对整个公开分片做覆盖率检查。按冻结规则，无法计算业务成功条件下的字段首次/重复交付和干预后的效果。 |
| AgentLogs，作者随库发布的 4 会话样本 | 458 条记录。40 条工具角色记录有调用 ID，均无自己的 created 时间戳。416 条模型流式记录有时间戳。 | 计入来源筛选；不以模型流式时间替代工具返回时间，此结论只覆盖该示例分片。 |
| FreeInference 真实服务轨迹 | 发布请求时钟、工具等元数据，数据说明明确排除对话文本和原始工具回包。 | 无法独立识别字段必要性和原值重现，不纳入三组比较。 |

## 一手材料

- [Sierra 公开提交与归档格式](https://github.com/sierra-research/tau2-bench/blob/main/docs/leaderboard-submission.md)
- [主批原始请求、任务与官方判分索引](https://sierra-tau-bench-public.s3.amazonaws.com/submissions/gpt-live-1_openai_2026-10-20/trajectories/en/retail/results.json)
- [辅批任务与官方判分索引](https://sierra-tau-bench-public.s3.amazonaws.com/submissions/gpt-realtime-1.5_sierra_2026-03-03/trajectories/retail_regular_openai_gpt-realtime-1.5/results.json)
- [辅批固定版本编排器](https://github.com/sierra-research/tau2-bench/blob/1e7731bda0bf4ca22c67768a7a71e1fa5316be5b/src/tau2/orchestrator/full_duplex_orchestrator.py) 将业务工具同步执行，并将结果带到下一 tick。该实现不主动给本研究制造慢回包。
- [公开语音适配器](https://github.com/sierra-research/tau2-bench/blob/main/src/tau2/voice/audio_native/adapter.py) 区分入队与后续刷出。[OpenAI 适配器](https://github.com/sierra-research/tau2-bench/blob/main/src/tau2/voice/audio_native/openai/discrete_time_adapter.py) 将待发结果交给 provider。主批记录的构建提交 ad3381d 在公开仓库的对应原始文件地址返回 404；主批的请求与入队时间直接从其归档 task.log 读取。
- [OpenHands 原始发布与隐私说明](https://huggingface.co/datasets/OpenHands/openhands-feedback/blob/facf45600d625510b98222ec584a8c9ac59272a2/README.md) · [本地核验结果](field-site-summary.json)
- [AgentLogs 公开样本](https://github.com/risenlab/agentlogs/tree/39d14cb6239243c5c1324dfc08a06b5cf3def613/data/dataset-sample/agent_session_logs) · [抽样覆盖结果](agentlogs-sample-summary.json)
- [FreeInference 发布说明](https://github.com/HarvardMadSys/freeinference_agentic_trace)

## 生产样本的复核入口

以下脚本只输出计数、字段名和源文件指纹。OpenHands 仅分析权限为 public 的行。

```sh
curl -fL 'https://huggingface.co/datasets/OpenHands/openhands-feedback/resolve/facf45600d625510b98222ec584a8c9ac59272a2/data/train-00000-of-00001.parquet' -o /tmp/natural-openhands.parquet
curl -fL 'https://raw.githubusercontent.com/risenlab/agentlogs/39d14cb6239243c5c1324dfc08a06b5cf3def613/data/dataset-sample/agent_session_logs/part_00000_of_00001.parquet' -o /tmp/natural-agentlogs-sample.parquet
# 这两个覆盖率脚本使用 pyarrow；零售主实验只需要 Python 标准库。
python3 field_site.py /tmp/natural-openhands.parquet
python3 agentlogs_coverage.py /tmp/natural-agentlogs-sample.parquet
```
