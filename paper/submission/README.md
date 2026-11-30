# 投稿材料

[下载投稿准备包](submission-materials.zip) 内含 21 页匿名稿 PDF 和可独立编译的 LaTeX 源码。也可分别下载 [PDF](../paper.pdf) 和 [源码及插图](../latex-source.zip)。源码包内含 23 个文件。

## 本版变化

实验正文第 7 页给出 AirGapAgent-R 状态扩展问答的隐私分和效用分。第 20 页附录 B.9 表 16 列出本地 Qwen3-1.7B 和四个托管模型在同一批题上的结果。隐私分统计 14 道应拒题的拒绝短语匹配，效用分统计 14 道应答题的正确值匹配。另按全部 28 题核对未授权值是否出现在最终回答与可见推理。相关数据见[本地模型报告](../../AIRGAP-R-RESTRICTED-HOLDOUT.md)和[四模型对照](../../MAAS-FOUR-MODELS.md)。

讨论第 9 页及附录 A.4 第 12 页补入 ClaudeSet 社区轨迹的连续筛查。来自同一贡献者的 100 个父会话中，3 个出现后台通知，共 6 个任务。100 个会话都缺少字段级模型输入回执，能够判断首次多给的分母为 0。受控实验支持的结论仍是，任务成功时也可能多给原值，交付前刷新路线表和窄绑定契约都可拦住观测到的多余交付。[筛查报告和复放入口](../../independent-holdout/swe-chat-callback-cohort/REPORT.md)

## 独立编译与核对

将 latex-source.zip 解压到空目录，进入该目录执行 `tectonic paper.tex`。本次使用缓存依赖离线编译，两次生成的 21 页正文逐页提取文本一致，84 dpi 的逐页渲染也一致。论文署名为 Anonymous authors，社区对话原文保留在上游。

| 文件 | SHA-256 |
|---|---|
| paper.pdf | `560cc65a95aecb0af313e1826bd61d886047e8eb2c080e14dfa8cb5da44d0cd4` |
| latex-source.zip | `97d95e40571909fd88aba7a836f8cd286ab9bc65649881acd0fe69b173e87e56` |
| submission-materials.zip | `385551a556bb1a9efd08703ec3a84d2cb8eae9ab7a2ad12ea5a0e6a11a0f1634` |

当前稿使用通用双栏 article 模板。选定会议后，还需按当期要求核对正文和附录页限、匿名材料入口并填写作者声明。此包用于投稿准备。
