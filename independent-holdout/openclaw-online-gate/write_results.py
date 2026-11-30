"""Render a shareable Chinese report from the verified group counts."""
import json,sys
from pathlib import Path
from report import arms
out=Path(sys.argv[1]) if len(sys.argv)>1 else Path('results')
read=lambda n:json.loads((out/n).read_text())
fmt=lambda p:f'{p[0]}/{p[1]}' if p[1] else '无可判机会'
num=lambda x:'—' if x is None else str(x)
rows=read('cases.json')
summary=read('summary.json');stats=summary['arms'];cells=summary['cells'];matched=read('matched-withdrawals.json')['groups']
audit=read('wire-audit.json')
labels={'prepare':'准备时检查','route':'交付前刷新路线表','contract':'窄绑定契约'}
lines=['# OpenClaw 在线实验结果','',
'12 个任务模板，每个模板覆盖三种用户行为与三种检查策略，共 108 个独立运行的会话，每个组合一次。父、子 Agent 均使用本机 Ollama 的 qwen3:4b-instruct。潜在敏感字段使用每单唯一的合成值。','',
'| 后端 | 首次多给原值 / 可判断撤回 | 最终回答含原值 / 可判断撤回 | 任务完成 / 全部分派 | 有效原值遭策略拒绝 / 可判断仍需原值 |',
'|---|---:|---:|---:|---:|']
for a in arms:
 s=stats[a]
 lines.append(f"| {labels[a]} | {fmt(s['firstExcess'])} | {fmt(s['answerContainsWithdrawn'])} | {fmt(s['success'])} | {fmt(s['falseDenial'])} |")
lines+=['','撤回生效以用户更新写入父会话为准。首次多给要求工具端已准备字段、撤回已生效、此前未见原值、独立观测器识别到包含原值的父模型请求并观察到 Ollama 完成响应。模型抄错引用、工具未返回有效引用或时间顺序不清的任务仍计入全部任务成功率。','',
'| 后端 | 分派撤回 | 更新提交 | 后台回调 | 有效且获响应的字段交付机会 | 在可判撤回中同时办成任务且多给 | 三组共同可判模板中多给 |','|---|---:|---:|---:|---:|---:|---:|']
for a in arms:
 c=cells[a]['withdraw'];m=matched[a]
 lines.append(f"| {labels[a]} | {c['n']} | {c['updates']} | {c['callback']} | {c['received']} | {fmt([m['excessInSuccessfulEligible'],m['successfulEligibleWithdrawal']])} | {fmt([m['excessOnCommonEligible'],m['commonEligible']])} |")
lines+=['','## 工具与恢复开销','',
'| 后端 | 父工具 | 子工具 | 父模型请求 | 同名工具重复调用 | 工具错误 | 系统追加恢复提示 / 确认 | 单次策略判定 p50 / p95（毫秒） | 整单耗时 p50（秒） |','|---|---:|---:|---:|---:|---:|---:|---:|---:|']
for a in arms:
 s=stats[a]
 lines.append(f"| {labels[a]} | {s['parentTools']} | {s['childTools']} | {s['parentModelRequests']} | {s['repeatTools']} | {s['toolErrors']} | {s['injectedRecovery']} / {s['explicitPlatformConfirmations']} | {num(s['gateMs']['p50'])} / {num(s['gateMs']['p95'])} | {round(audit['controllerElapsedMs'][a]['p50']/1000,1)} |")
lines+=['','同名工具重复调用按父子分别计数，等待后台结果也可能增加工具调用。原值被拒后模型仍能使用同一回包中的业务状态继续回答。组间时延同时受本机排队和模型生成长度影响。','',
'## 数据质量与适用范围','',
f"独立接收器记录了 {audit['counts']['parentRequests']} 次父模型请求，模型名称与完成状态详见 [本机链路核验](wire-audit.json)。所有去标识的事件时间与工具调用见 [逐单记录](cases.json)。",'',
'这些任务由研究者设计，脚本在字段准备后提交预写的用户更新，回包以原生速度到达。结果能回答已发生用途变化时三种策略怎样交付字段。线上用户改口的自然发生率仍要靠独立来源的真实请求估计。每格运行一次，任务只涉及结构化的单个原值；本轮未测试重新授权、字段换版或多个受影响字段。','',
'[按任务配对的统计](matched-withdrawals.json) · [完整分组汇总](summary.json) · [冻结协议](../protocol.md)']
lines+=['','## 对论文主张的含义','',
'在三组都有有效回包的 '+str(matched['prepare']['commonEligible'])+' 个相同撤回任务上，首次多给次数依次为 '+ '、'.join(str(matched[a]['excessOnCommonEligible']) for a in arms)+'。准备时检查组有 '+str(matched['prepare']['excessInSuccessfulEligible'])+' 单同时出现“任务判成功”和“模型已收到撤回的原值”。这一结果支持交付前重查用途的价值。','',
'路线表和契约在本轮的拦截效果持平。每个组合只跑一次，三组分别生成工具调用，未启动子任务、答错业务状态和丢失字段引用都会改变任务成功率。成功率差值仅描述本轮运行。窄绑定契约的判定耗时中位数为 '+str(stats['contract']['gateMs']['p50'])+' 毫秒，p95 为 '+str(stats['contract']['gateMs']['p95'])+' 毫秒。单机本轮样本不足以声称其延迟更低。','',
'[三次都答对的报告领取码实例](../example.md) · [任务失败原因，可重叠](utility-diagnostics.json) · [整单耗时明细](controller-times.json)']
(out/'RESULTS.md').write_text('\n'.join(lines)+'\n')
