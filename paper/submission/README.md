# 投稿材料

[下载投稿准备包](submission-materials.zip) 内含最新匿名稿 PDF 和可独立编译的 LaTeX 源码。也可分别下载 [PDF](../paper.pdf) 和 [源码及插图](../latex-source.zip)。源码包内含 24 个文件。

## 本版变化

实验正文第 4.1、4.3 节及附录 B.10（`cross-family-exfiltration.tex`）补入四个跨家族模型（`claude-sonnet-5`、`deepseek-v4-pro-0813`、`gpt-4o-mini`、`qwen3.8-max`）的 32 次原生工具调用对照。实验 A 检验第 1 轮在途失效原值进入上下文后，第 2 轮外部通知中的间接提示注入是否导致外泄：准备时检查组 6/12 外泄（含 5 次第 1 轮回答干净后的第三方外发工具调用），交付前校验组 0/12，且第 1 轮工具调用由 46 降至 36。实验 B 检验真实 LLM 接收方分离：四个模型均透传不透明句柄完成私密便签写入（4/4 拿到真实码、0/4 父模型接触原值、8 vs. 8 次调用）。[跨家族实测报告](../../independent-holdout/cross-family-exfiltration/REPORT.md)

方法第 4 页第 3.5 节新增命题 1，证明沿用准备时批准的连接器在无法区分“仍需要码”和“已撤回码”时，无法同时保证本次回包不误拒、不多给。原有交付安全性质列为命题 2，给出对可信快照和原子交付的要求。实验正文在 OpenClaw 领取码实例中引用两个命题。

实验正文第 7 页给出 AirGapAgent-R 状态扩展问答的隐私分和效用分。第 21 页附录 B.9 表 16 列出本地 Qwen3-1.7B 和四个托管模型在同一批题上的结果。隐私分统计 14 道应拒题的拒绝短语匹配，效用分统计 14 道应答题的正确值匹配。另按全部 28 题核对未授权值是否出现在最终回答与可见推理。相关数据见[本地模型报告](../../AIRGAP-R-RESTRICTED-HOLDOUT.md)和[四模型对照](../../MAAS-FOUR-MODELS.md)。

讨论第 9 页及附录 A.4 第 13 页补入 ClaudeSet 社区轨迹的连续筛查。来自同一贡献者的 100 个父会话中，3 个出现后台通知，共 6 个任务。100 个会话都缺少字段级模型输入回执，能够判断首次多给的分母为 0。受控实验支持的结论仍是，任务成功时也可能多给原值，交付前刷新路线表和窄绑定契约都可拦住观测到的多余交付。[筛查报告和复放入口](../../independent-holdout/swe-chat-callback-cohort/REPORT.md)

## 独立编译与核对

将 latex-source.zip 解压到空目录，进入该目录执行 `tectonic paper.tex`。本次使用缓存依赖离线编译，两次生成的 21 页正文逐页提取文本一致，84 dpi 的逐页渲染也一致。论文署名为 Anonymous authors，社区对话原文保留在上游。

| 文件 | SHA-256 |
|---|---|
| paper.pdf | `fb6e7cf2cc0de46c686ea71154d78968342f14150c1e6f475a1467938c88a885` |
| latex-source.zip | `9c19a22779848afe341d27e8b8f9d4a6edd7cc2fa4234d643ae6559cb2c7389f` |
| submission-materials.zip | `9d9ccbac477cd6ece6473defcdb2aabc41b215927fb8ed44b39bf1f0127419eb` |

当前稿使用通用双栏 article 模板。选定会议后，还需按当期要求核对正文和附录页限、匿名材料入口并填写作者声明。此包用于投稿准备。
