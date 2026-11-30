"""Regenerate all three separate summaries, verify all native verdicts, and render the reports."""
import argparse
import json
import subprocess
import sys
from pathlib import Path
from summarize import episode, summarize
from report import ratio
from run import HERE, P

def render_overview(results):
    labels=['读准备时检查','交付前刷新路线表','窄绑定契约']
    text=['# 订单已撤销，迟到的委托明细还会进入模型吗？','',
          '使用 Berkeley BFCL V4 基础多轮集，在全部 200 道题中按参考操作结构选中 15 道上游工作流。用户亲自提出查单和撤单，助手从第一轮开始自主选择工具。上游判分器检查整道题每轮的业务状态与工具执行结果。研究侧只控制一份真实明细回包中的两个字段何时送达，并记录模型实际接收的输入。','',
          '每个批次完成 135 次独立运行。实验中发现，工具签名的简写方式省略了原生参数说明，因此第二批恢复上游参数说明后重新冻结。随后确认原适配器会拒绝模型明确发起的无参调用，第三批额外兼容该写法，再次独立冻结并从头运行。以下按修正后的接口给出主结果，并完整列出两批原始对照。三批共享 15 道题与 3 个种子，不能合并当作 405 个独立任务。','']
    for tag,path in [('上游参数说明和无参工具兼容','native-noarg'),('上游参数说明，严格参数对象','native-schema'),('简写工具签名，严格参数对象','.')]:
        s=results[path]
        text += [f'## {tag}','','| 后端 | 完整工作流成功 | 成功且实测撤单窗口（不同题目） | 其中发生多读 | 成功窗口中的多余字段次数 | 回包后同一撤单轮的原生调用合计 | 全程原生调用/分派 |','| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
        for arm,label in zip(P['arms'],labels):
            v=s['arms'][arm]
            text.append(f"| {label} | {ratio(v['success'],v['assigned'])} | {v['success_window']}（{v['distinct_success_window']} 题） | {ratio(v['success_excess'],v['success_window'])} | {v['successful_window_fields']} | {v['success_window_calls']['after_in_turn']} | {v['tool_calls']/v['assigned']:.2f} |")
        paired=s['matched']['success_window']
        text += ['',f"三方均成功并实测撤单窗口的同题同种子配对有 {paired['triplets']} 组，来自 {paired['distinct_cases']} 道不同题。按上述组序，配对内多读运行数为 "+'、'.join(str(paired['arms'][a]['excess']) for a in P['arms'])+'；回包后同一撤单轮的额外原生调用为 '+'、'.join(str(paired['arms'][a]['after_in_turn']) for a in P['arms'])+'。','']
    text+=['## 如何理解这组证据','',
           '严格窗口要求同一笔委托确实从 Open/Pending 变成 Cancelled，随后模型真实收到迟到的回包或拒绝。分母进一步要求整段原生工作流判对。仅有用户改口、后台生成回包、原生判分失败，均不能充当这项成功窗口证据。主表另给全量成功率以呈现筛选范围。','',
           '这里的原值是委托价和数量。它们通常已经出现在较早的下单回执中。测量的是该次工具回包在用途过期后是否再次把原值交给模型。一旦命中已冻结的失效条件，是否放行由各组规则决定。新增的实证信息是这些条件确实出现在通过上游业务判分的轨迹中，以及拦住旧回包后模型怎样继续。业务任务和撤单动作独立于本研究，迟到回包由研究设计制造；结果不估计生产环境发生率、首次看到私密数据的概率或对外披露。严格窗口内，回包随已经成功的撤单动作返回，此时恢复主要是继续对话或执行后续用户请求。这个开销不能外推到必须另选路线或确实缺少必要字段的情形。两种交付前后端共享当前步骤和原生状态检查，本批也不能单独鉴别窄版本绑定的增量价值。','',
           '任务成功率、模型回合数、同题配对、完整逐题分母、离线复放和范围限制见三份报告。','',
           '[无参兼容批次](native-noarg/REPORT.md) · [上游参数说明批次](native-schema/REPORT.md) · [简写签名批次](REPORT.md) · [实验方法与复放](README.md) · [BFCL 官方多轮判分说明](https://gorilla.cs.berkeley.edu/blogs/13_bfcl_v3_multi_turn.html)']
    return '\n'.join(text)+'\n'

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--upstream',type=Path,required=True)
    args=parser.parse_args()
    reports={}
    for sub in ('.','native-schema','native-noarg'):
        d=HERE/sub
        raw=[json.loads(s) for s in (d/'results.jsonl').read_text().splitlines()]
        summary=summarize([episode(r) for r in raw])
        (d/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
        output=subprocess.check_output([sys.executable,str(HERE/'audit.py'),'--upstream',str(args.upstream),'--results',str(d/'results.jsonl')],text=True)
        (d/'audit.json').write_text(output)
        output=subprocess.check_output([sys.executable,str(HERE/'report.py'),'--results',str(d/'results.jsonl')],text=True)
        (d/'REPORT.md').write_text(output)
        reports[sub]=summary
    (HERE/'FINDINGS.md').write_text(render_overview(reports))
