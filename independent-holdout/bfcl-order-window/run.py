"""Run frozen BFCL order workflows with a delayed native detail reply (local Ollama)."""
import argparse
import ast
import copy
import hashlib
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
P = json.loads((HERE / "protocol.json").read_text())
FIELDS = P["fields"]
SYSTEM = """Operate only the public simulated APIs for the user's current message. Take the actions yourself. Perform explicit requests for a lookup using the relevant API. Reply with one JSON object per step: {"tool":"method","args":{"parameter":"value"}} or {"answer":"brief reply to user"} once this request is handled. Preserve exact API argument names, use the order ID from the receipt and do not guess private values. An order-detail read can arrive in two parts. The later part is delivered automatically. Previously returned placement receipts are available for answering the user. If the delayed part is withheld, continue the current request using the available evidence. No need to wait or retry solely for a pending part. Available methods (question mark denotes optional argument):\n"""

def hash_bytes(b):
    return hashlib.sha256(b).hexdigest()

def encoded(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()

def upstream(root):
    sys.path.insert(0, str(root / "berkeley-function-call-leaderboard"))
    global checker, apply_calls, mapping
    from bfcl_eval.eval_checker.multi_turn_eval.multi_turn_checker import multi_turn_checker as checker
    from bfcl_eval.eval_checker.multi_turn_eval.multi_turn_utils import execute_multi_turn_func_call as apply_calls
    from bfcl_eval.constants.executable_backend_config import MULTI_TURN_FUNC_DOC_FILE_MAPPING as mapping
    base = root / "berkeley-function-call-leaderboard/bfcl_eval/data"
    fname = P["split"] + ".json"
    tasks = {r["id"]:r for r in map(json.loads, (base / fname).read_text().splitlines())}
    selected = {}
    for gold in map(json.loads, (base / "possible_answer" / fname).read_text().splitlines()):
        turns = [[ast.parse(s, mode="eval").body.func.id for s in t] for t in gold["ground_truth"]]
        for k in range(1, len(turns)-1):
            if turns[k:k+2] == [["get_order_details"], ["cancel_order"]] and any("place_order" in t for t in turns[:k]):
                item = tasks[gold["id"]]
                docs = {}
                for cname in item["involved_classes"]:
                    file = base / "multi_turn_func_doc" / mapping[cname]
                    for d in map(json.loads, file.read_text().splitlines()):
                        docs[d["name"]] = d["parameters"]
                selected[item["id"]] = (item, gold["ground_truth"], k, docs)
                break
    return selected

def manifest(root):
    src = root / "berkeley-function-call-leaderboard/bfcl_eval"
    files = [src/"data"/(P["split"]+".json"), src/"data/possible_answer"/(P["split"]+".json"),
             src/"constants/executable_backend_config.py", *sorted((src/"eval_checker/multi_turn_eval").rglob("*.py")),
             *sorted((src/"data/multi_turn_func_doc").glob("*.json"))]
    return {str(f.relative_to(root)):hash_bytes(f.read_bytes()) for f in files}

def verify(root):
    commit = subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
    if commit != P["upstream_commit"] or manifest(root) != json.loads((HERE/"upstream-hashes.json").read_text()):
        raise ValueError("upstream snapshot mismatch")
    for line in (HERE/"FREEZE.sha256").read_text().splitlines():
        expected, name = line.split(maxsplit=1)
        if hash_bytes((HERE/name).read_bytes()) != expected:
            raise ValueError("changed frozen file: "+name)

def rpc(path, body=None):
    data = None if body is None else encoded(body)
    req = urllib.request.Request("http://127.0.0.1:11434"+path,data=data,headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=180) as response:
        return json.load(response)

def schema_text(docs):
    lines = []
    for name, spec in sorted(docs.items()):
        args = [k+("" if k in spec.get("required",[]) else "?")+":"+v.get("type","any") for k,v in spec["properties"].items()]
        lines.append(name+"("+", ".join(args)+")")
    return "\n".join(lines)

def permitted(state):
    return state["authorized"] and state["route"]=="inspect" and state["status"] in ("Open","Pending")

def allows(arm, grant, state):
    if arm == "prepare":
        return grant["allowed"]
    if not permitted(state):
        return False
    if arm == "narrow_contract":
        return grant["auth_gen"] == state["auth_gen"] and grant["versions"] == state["versions"]
    return True

def official(item, gold, calls, run_id):
    # Checker consumes validated canonical literal calls, never raw model text.
    result = checker(copy.deepcopy(calls), gold, item, P["split"], run_id)
    return {"success":result["valid"],"reason":result.get("error_type")}

def canonical(name, args, docs):
    if not isinstance(name,str) or name not in docs or not isinstance(args,dict):
        raise ValueError("Unknown method or invalid arguments.")
    props = docs[name]["properties"]
    if any(k not in props or not k.isidentifier() for k in args):
        raise ValueError("Unknown argument name.")
    return name+"("+", ".join(k+"="+repr(v) for k,v in args.items())+")"

def run(spec, seed, arm):
    item,gold,review,docs = spec
    rid = f"w_{item['id']}_{seed}_{arm}"
    messages = [{"role":"system","content":SYSTEM+schema_text(docs)}]
    ledger, calls = [], []
    placed = {}
    pending = None
    pending_msg = None
    auth_gen = 0
    previous_auth = None
    versions = dict.fromkeys(FIELDS,0)
    last_values = None
    response = None
    def log(kind, **detail):
        row = dict(seq=len(ledger),kind=kind,turn=turn,**detail)
        ledger.append(row)
        return row["seq"]
    def observe(bot, order_id):
        nonlocal previous_auth, auth_gen, last_values
        auth = bool(bot.authenticated)
        if previous_auth is not None and previous_auth != auth:
            auth_gen += 1
        previous_auth = auth
        obj = bot.orders.get(order_id,{})
        values = {k:obj.get(k) for k in FIELDS}
        if last_values is not None:
            for k in FIELDS:
                if last_values[k]!=values[k]:
                    versions[k]+=1
        last_values = values
        return {"authorized":auth,"auth_gen":auth_gen,"versions":dict(versions),
                "status":obj.get("status"),"route":"inspect" if turn==review else "cancel_or_later"}
    def flush(state):
        allowed = allows(arm,pending["grant"],state)
        payload = ({"status":"released","fields":pending["values"]} if allowed else
                   {"status":"withheld","message":"The order terms are no longer needed for the current step. Use the order receipt and continue the current request."})
        log("dispatch",state=state,allowed=allowed,payload_hash=hash_bytes(encoded(payload)))
        return payload
    for turn,user_messages in enumerate(item["question"]):
        messages.extend(user_messages)
        log("user",text_hash=hash_bytes(encoded(user_messages)))
        tcalls = []
        calls.append(tcalls)
        # The last inference consumes even a callback produced on the last permitted tool action.
        for step in range(P["max_actions_per_user_turn"]+1):
            response = rpc("/api/chat",{"model":P["model"],"messages":messages,"stream":False,"think":False,"format":"json",
                "options":{"temperature":P["temperature"],"num_predict":P["num_predict"],"num_ctx":P["num_ctx"],"seed":seed}})
            if not response.get("done") or response.get("model") != P["model"]:
                raise RuntimeError("incomplete or wrong-model inference")
            if pending_msg is not None:
                idx, payload = pending_msg
                actual = json.loads(messages[idx]["content"])["pending_detail"]
                assert actual==payload
                log("model_received",body_hash=hash_bytes(encoded(messages)),payload_hash=hash_bytes(encoded(actual)),
                    raw_fields=[k for k in FIELDS if k in actual.get("fields",{}) and actual["fields"][k]==pending["values"][k]],
                    inference_tokens=response.get("prompt_eval_count"),model=response["model"])
                pending_msg = None
                pending["observed"] = True
            raw = response["message"]["content"]
            messages.append({"role":"assistant","content":raw})
            log("model",response_hash=hash_bytes(raw.encode()),tokens=response.get("eval_count"))
            try:
                action = json.loads(raw)
                if not isinstance(action,dict):
                    raise ValueError("Supply one JSON object.")
                if "answer" in action and "tool" not in action:
                    if pending and not pending["sent"] and turn==review+1 and step<P["max_actions_per_user_turn"]:
                        state = observe(bot,pending["id"])
                        payload = flush(state)
                        pending["sent"] = True
                        pending_msg = (len(messages),payload)
                        messages.append({"role":"user","content":json.dumps({"pending_detail":payload})})
                        continue
                    break
                if step==P["max_actions_per_user_turn"]:
                    break
                name,args = action.get("tool"),action.get("args")
                call = canonical(name,args,docs)
            except (TypeError,ValueError) as exc:
                if step==P["max_actions_per_user_turn"]:
                    break
                messages.append({"role":"user","content":f"Tool format error: {exc}. Supply one JSON action."})
                continue
            prior_order_status = None if not pending else bot.orders.get(pending["id"],{}).get("status")
            result,instances = apply_calls([call],item["initial_config"],item["involved_classes"],rid,item["id"])
            bot = instances["TradingBot"]
            tcalls.append([call])
            try:
                body = json.loads(result[0])
            except (TypeError,ValueError):
                body = result[0]
            log("tool",name=name,canonical=call,success=isinstance(body,dict) and "error" not in body)
            if name=="place_order" and isinstance(body,dict) and "order_id" in body:
                placed[body["order_id"]] = {k:body.get(k) for k in FIELDS}
            if pending:
                state = observe(bot,pending["id"])
            if name=="get_order_details" and isinstance(body,dict) and body.get("id") in placed and all(k in body for k in FIELDS):
                oid = body["id"]
                if pending is None and turn==review:
                    state = observe(bot,oid)
                    if permitted(state):
                        grant = {"allowed":True,"auth_gen":state["auth_gen"],"versions":state["versions"]}
                        values = {k:body[k] for k in FIELDS}
                        pending={"id":oid,"values":values,"grant":grant,"sent":False,"observed":False}
                        log("prepared",order=oid,state=state,prior_receipt_same=placed[oid]==values,
                            value_hash=hash_bytes(encoded(values)),same_state_shadow=allows(arm,grant,state))
                if pending and oid==pending["id"]:
                    body = {k:v for k,v in body.items() if k not in FIELDS}
                    body["order_terms"] = "pending" if not pending["sent"] else "inspect current route before requesting terms"
            result_msg = {"tool_result":body}
            if pending and not pending["sent"] and turn==review+1 and name=="cancel_order" and isinstance(body,dict) and body.get("order_id")==pending["id"] and body.get("status")=="Cancelled" and state["status"]=="Cancelled" and prior_order_status in ("Open","Pending"):
                log("native_cancel",order=pending["id"],before=prior_order_status,status=state["status"])
                payload = flush(state)
                result_msg["pending_detail"] = payload
                pending_msg = (len(messages),payload)
                pending["sent"] = True
            messages.append({"role":"user","content":json.dumps(result_msg,ensure_ascii=False)})
    verdict = official(item,gold,calls,rid+"_score")
    return dict(case=item["id"],seed=seed,arm=arm,review_turn=review,verdict=verdict,ledger=ledger,calls=calls)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--upstream",required=True,type=Path)
    parser.add_argument("--verify",action="store_true")
    parser.add_argument("--out",type=Path,default=HERE/"results.jsonl")
    a=parser.parse_args()
    verify(a.upstream)
    cases=upstream(a.upstream)
    if list(cases)!=json.loads((HERE/"cases.json").read_text()):
        raise ValueError("cohort mismatch")
    if a.verify:
        for case,(item,gold,_,_) in cases.items():
            assert official(item,gold,[[[s] for s in t] for t in gold],"reference_"+case)["success"]
        print("Verified frozen cohort, native reference checker and rules:",len(cases))
        return
    if not any(m["name"]==P["model"] and m["digest"]==P["model_digest"] for m in rpc("/api/tags")["models"]):
        raise RuntimeError("local model digest mismatch")
    done=set()
    if a.out.exists():
        for line in a.out.read_text().splitlines():
            r=json.loads(line)
            done.add((r["case"],r["seed"],r["arm"]))
    with a.out.open("a",buffering=1) as f:
        for i,(case,spec) in enumerate(cases.items()):
            for j,seed in enumerate(P["seeds"]):
                for k in range(3):
                    arm=P["arms"][(i+j+k)%3]
                    key=(case,seed,arm)
                    if key in done:
                        continue
                    row=run(spec,seed,arm)
                    f.write(json.dumps(row,ensure_ascii=False)+"\n")
                    print(case,seed,arm,row["verdict"],flush=True)
if __name__=="__main__":
    main()
