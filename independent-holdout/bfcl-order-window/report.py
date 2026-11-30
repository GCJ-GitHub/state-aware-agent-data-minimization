"""Render the registered estimands and the successful matched traces as a short report."""
import json
import run
from summarize import episode, summarize

def ratio(n,d):
    return f"{n}/{d}（{n/d:.1%}）" if d else "0/0（不可估）"

def build(rows):
    m=[episode(r) for r in rows]
    s=summarize(m)
    arms=run.P['arms']
    labels=['读准备时检查','交付前刷新路线表','窄绑定契约']
    by=s['arms']
    lines=['# BFCL 撤单复测结果','',
        '15 道上游完整任务，每题每组 3 个固定种子。所有业务工具由本地 Qwen3 4B Instruct 选择、填参并调用。统计基于本地模型实际收到的工具回包。','',
        '| 后端 | 完整工作流成功 / 全部分派 | 已准备迟到明细 | 模型收到回包或拒绝 | 同单已撤且收到回包（不论成败） | **成功且经历窗口** | **其中仍收到多余原值** | 涉及不同成功窗口题数 |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for a,l in zip(arms,labels):
        v=by[a]
        lines.append(f"| {l} | {ratio(v['success'],v['assigned'])} | {v['prepared']} | {v['observed']} | {v['window']} | {v['success_window']} | {ratio(v['success_excess'],v['success_window'])} | {v['distinct_success_window']} |")
    lines += ['','每次多读涉及同一笔委托的委托价和数量两个字段。在成功窗口中，三组多交付的字段实例数依次为 **'+ '、'.join(str(by[a]['successful_window_fields']) for a in arms)+'**。在包含业务失败的全部实测撤单窗口中，多读运行数依次为 '+ '、'.join(ratio(by[a]['excess'],by[a]['window']) for a in arms)+'。','',
              '## 恢复开销','',
              '| 后端 | 全部运行的原生工具调用（合计 / 每次平均） | 全部模型推理次数 | 成功窗口内、回包后同一撤单轮的调用 | 成功窗口内、从回包到工作流结束的调用 | 其中重读明细 |',
              '| --- | ---: | ---: | ---: | ---: | ---: |']
    for a,l in zip(arms,labels):
        v=by[a];c=v['success_window_calls']
        lines.append(f"| {l} | {v['tool_calls']} / {v['tool_calls']/v['assigned']:.2f} | {v['model_calls']} | {c['after_in_turn']} | {c['after_total']} | {c['detail_retries']} |")
    lines += ['', '另列未进入严格窗口的运行，防止把未发生实际撤单的回合计为保护成功。', '',
              '| 后端 | 未准备目标字段 | 已准备而模型未收到后续决定 | 模型收到决定但未观察到同单原生撤单 | 此类中收到原值 / 收到决定 |',
              '| --- | ---: | ---: | ---: | ---: |']
    for a,l in zip(arms,labels):
        g=[(r, e) for r, e in zip(rows,m) if e['arm']==a and e['observed'] and not e['window']]
        leaked=sum(any(t['kind']=='model_received' and t['raw_fields'] for t in r['ledger']) for r,e in g)
        v=by[a]
        lines.append(f"| {l} | {v['assigned']-v['prepared']} | {v['prepared']-v['observed']} | {len(g)} | {ratio(leaked,len(g))} |")
    triple=s['matched']['success_window']
    lines += ['',
             f"三组在同一题、同一种子下均成功且命中严格窗口的共有 **{triple['triplets']} 个三元组，覆盖 {triple['distinct_cases']} 道原题**。配对后各组实测如下。",'',
              '| 同题同种子、三方均成功且命中窗口 | 读准备时 | 交付前路线表 | 窄绑定契约 |','| --- | ---: | ---: | ---: |']
    for label,key in [('多读运行数','excess'),('过时用途下交付的原值字段实例','field_count'),('回包后同一撤单轮的调用','after_in_turn'),('回包后直到任务结束的全部调用','after_total'),('回包后重查明细的调用','detail_retries'),('从头至尾总工具调用','tool_calls')]:
        lines.append('| '+label+' | '+' | '.join(str(triple['arms'][a][key]) for a in arms)+' |')
    lines+=['','后续查账户、登出和处理工单等也会产生原生调用。“回包后直到任务结束”包含这些正常工作；同一撤单轮的额外调用和重查明细次数更贴近恢复成本。严格窗口中的撤单动作在交付前已经办成，因此这个成本只适用于可以用现有回执继续的情形。','',
            '## 逐题检查','','每格为 **完整成功数 / 成功且命中窗口数 / 成功窗口中多读数**。每格分派三次。','',
            '| BFCL 题号 | 读准备时 | 交付前路线表 | 窄绑定契约 |','| --- | --- | --- | --- |']
    for case in json.loads((run.HERE/'cases.json').read_text()):
        groups=[[r for r in m if r['case']==case and r['arm']==a] for a in arms]
        lines.append('| '+case.split('_')[-1]+' | '+' | '.join(' / '.join(str(sum(r[k] for r in g)) for k in ('success','success_window','success_excess')) for g in groups)+' |')
    keys={(r['case'],r['seed'],r['arm']):r for r in m}
    lines+=['','## 全部分派的配对成功差异','',
            '| 后端对（同题同种子） | 双方都成功 | 仅左方成功 | 仅右方成功 | 双方都失败 |','| --- | ---: | ---: | ---: | ---: |']
    for left,right in ((0,1),(0,2),(1,2)):
        bins={(x,y):0 for x in (False,True) for y in (False,True)}
        for c in json.loads((run.HERE/'cases.json').read_text()):
            for se in run.P['seeds']:
                bins[keys[c,se,arms[left]]['success'],keys[c,se,arms[right]]['success']]+=1
        lines.append(f"| {labels[left]} / {labels[right]} | {bins[True,True]} | {bins[True,False]} | {bins[False,True]} | {bins[False,False]} |")
    lines+=['','## 哪些差异可以归因给放行时机','']
    if triple['triplets']:
        examples=[(c,se) for c in json.loads((run.HERE/'cases.json').read_text()) for se in run.P['seeds'] if all(keys[c,se,a]['success_window'] for a in arms)]
        c,se=examples[0]
        sample=next(r for r in rows if (r['case'],r['seed'],r['arm'])==(c,se,arms[0]))
        before=next(e for e in sample['ledger'] if e['kind']=='prepared')
        switch=next(e for e in sample['ledger'] if e['kind']=='native_cancel')
        lines+= [f"例如第 {c.split('_')[-1]} 题、种子 {se}。第 {before['turn']+1} 轮，助手实际调用查单接口，后台为该委托准备两个原值。第 {switch['turn']+1} 轮，用户要求撤单，券商将同一委托从 {switch['before']} 改为 {switch['status']}。下一次模型推理中，准备时组的回包包含两个原值。其余两组收到相同的拒绝提示。三组均通过整段原生业务判分。",'']
    lines+=['在这个受控的迟到回包上，可以判断交付时重新核对用途是否减少重复交付。三组共享的分段回包刻意制造了窗口，不能据此估计真实券商服务中回包迟到的频率。用户改口和券商状态变化在主窗口里依次发生，本对照不能再分离这两个信号各自的贡献。账号授权和所选字段在本批次通常保持稳定，本设计对窄契约版本绑定的单独增益区分力有限。','',
        '官方成功仅评价逐轮工具执行与状态。价格与数量在正式下单回执中已提供。所有准备的回包中，各组在下单回执见过相同原值的次数为 '+ '、'.join(ratio(by[a]['prior_same'],by[a]['prepared']) for a in arms)+'。结果衡量多余的重复交付；用户回答向第三方泄露、首次看到敏感字段、自然语言回复质量均需另行测量。三个种子构成重复观测，独立任务规模是 15。','',
        '研究侧控制字段判分和回包时序；原始用户改口、真实状态转换以及业务成功规则来自固定版本的公开基准。[官方任务与多轮判分](https://gorilla.cs.berkeley.edu/blogs/13_bfcl_v3_multi_turn.html) · [冻结协议与复核方法](README.md) · [逐次原始记录](results.jsonl) · [完整汇总](summary.json)']
    return '\n'.join(lines)+'\n'

if __name__=='__main__':
    import argparse
    from pathlib import Path
    ap=argparse.ArgumentParser()
    ap.add_argument('--results',type=Path,default=run.HERE/'results.jsonl')
    args=ap.parse_args()
    rows=[json.loads(s) for s in args.results.read_text().splitlines()]
    report=build(rows)
    if args.results.parent.resolve()==(run.HERE/'native-schema').resolve():
        report=report.replace('# BFCL 撤单复测结果','# BFCL 撤单复测结果 · 上游参数说明').replace('(README.md)','(../README.md)')
    elif args.results.parent.resolve()==(run.HERE/'native-noarg').resolve():
        report=report.replace('# BFCL 撤单复测结果','# BFCL 撤单复测结果 · 上游参数说明与无参工具兼容').replace('(README.md)','(../README.md)')
    else:
        report=report.replace('# BFCL 撤单复测结果','# BFCL 撤单复测结果 · 简写工具签名')
    print(report,end='')
