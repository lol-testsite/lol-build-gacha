import json, urllib.request, urllib.error

URL = "https://mcp-api.op.gg/mcp"
session = None
protocol = "2025-03-26"

def rpc(method, params=None, request_id=None):
    global session, protocol
    message = {"jsonrpc":"2.0","method":method,"params":params or {}}
    if request_id is not None:
        message["id"] = request_id
    headers = {"Content-Type":"application/json","Accept":"application/json, text/event-stream","MCP-Protocol-Version":protocol}
    if session:
        headers["Mcp-Session-Id"] = session
    req = urllib.request.Request(URL, json.dumps(message).encode(), headers, method="POST")
    with urllib.request.urlopen(req, timeout=45) as response:
        session = response.headers.get("Mcp-Session-Id") or session
        if request_id is None:
            return None
        if "text/event-stream" in response.headers.get("Content-Type",""):
            for line in response:
                if line.startswith(b"data:"):
                    obj = json.loads(line[5:])
                    if obj.get("id") == request_id:
                        break
            else:
                raise RuntimeError("No matching MCP response")
        else:
            obj = json.load(response)
        if "error" in obj:
            raise RuntimeError(json.dumps(obj["error"],ensure_ascii=False))
        return obj["result"]


import ast, re, time, os
from pathlib import Path
from datetime import datetime, timezone

# The MCP response uses class declarations followed by a data expression.
# Decode only literal values, lists and declared constructors; never execute it.
def decode(result):
    if result.get("isError"):
        raise ValueError("MCP tool error")
    for entry in result.get("content", []):
        t = entry.get("text", "")
        if not t.startswith("class "):
            continue
        declarations, expr = t.split("\n\n", 1)
        schema = {}
        for line in declarations.splitlines():
            m = re.fullmatch(r"class (\w+):\s*(.*)", line)
            if not m:
                raise ValueError("Unknown response declaration")
            schema[m[1]] = [x.strip() for x in m[2].split(",") if x.strip()]
        def visit(n):
            if isinstance(n, ast.Constant):
                return n.value
            if isinstance(n, ast.Name) and n.id in {"true","false","null"}:
                return {"true":True,"false":False,"null":None}[n.id]
            if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
                return -visit(n.operand)
            if isinstance(n, (ast.List, ast.Tuple)):
                return [visit(x) for x in n.elts]
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in schema and not n.keywords:
                keys = schema[n.func.id]
                if len(keys) != len(n.args):
                    raise ValueError("Response constructor length mismatch")
                return dict(zip(keys, map(visit, n.args)))
            raise ValueError("Unsupported response node: "+type(n).__name__)
        return visit(ast.parse(expr.strip(), mode="eval").body)
    raise ValueError("No supported MCP data response")

LANES = ["top","mid","jungle","adc","support"]
PATHS = {8000,8100,8200,8300,8400}
ITEM_FIELDS = "{ids[],ids_names[],pick_rate,play,win}"
FIELDS = ["champion","position","data.core_items."+ITEM_FIELDS,"data.boots."+ITEM_FIELDS,
          "data.fourth_items[]."+ITEM_FIELDS,"data.fifth_items[]."+ITEM_FIELDS,
          "data.last_items[]."+ITEM_FIELDS,"data.sixth_items[]."+ITEM_FIELDS,
          "data.runes.{id,pick_rate,play,primary_page_id,primary_page_name,primary_rune_ids[],primary_rune_names[],secondary_page_id,secondary_page_name,secondary_rune_ids[],secondary_rune_names[],stat_mod_ids[],stat_mod_names[],win}"]

def best(rows):
    if isinstance(rows, dict):
        return [rows]
    return sorted(rows or [], key=lambda x: (x.get("pick_rate") or 0,x.get("play") or 0), reverse=True)

def build_row(name,lane,d):
    core=best(d.get("core_items"))[0]
    boot=best(d.get("boots"))[0]
    ids=list(map(int,core["ids"]))
    if len(ids)!=3 or len(set(ids))!=3 or len(boot["ids"])!=1:
        raise ValueError("Incomplete core or boots")
    boot_id=int(boot["ids"][0])
    names=list(core["ids_names"])
    # Pick the highest-rate distinct candidate for each later slot.
    for field in ("fourth_items","fifth_items"):
        row=next((r for r in best(d.get(field)) if len(r["ids"])==1 and int(r["ids"][0]) not in ids+[boot_id]),None)
        if row is None:
            raise ValueError("No distinct late item in "+field)
        ids.append(int(row["ids"][0]))
        names.append(row["ids_names"][0])
    runes=best(d.get("runes"))[0]
    paths=[int(runes["primary_page_id"]),int(runes["secondary_page_id"])]
    if len(set(paths))!=2 or not set(paths)<=PATHS or boot_id in ids:
        raise ValueError("Invalid rune paths or duplicate boot")
    return {"champion":name,"role":lane.upper(),"items":names,"itemIds":ids,"boot":boot["ids_names"][0],"bootId":boot_id,"runes":paths,"coreRate":core.get("pick_rate"),"source":"OP.GG"}

def self_test():
    assert decode({"content":[{"text":'class Test: x,y\n\nTest(false,[1,"a"])'}]})=={"x":False,"y":[1,"a"]}
    item=lambda i,n,r:{"ids":[i],"ids_names":[n],"pick_rate":r}
    d={"core_items":{"ids":[1,2,3],"ids_names":["A","B","C"]},"boots":item(6,"Boot",.5),
       "fourth_items":[item(3,"C",.9),item(4,"D",.8)],"fifth_items":[item(4,"D",.9),item(5,"E",.7)],
       "runes":{"primary_page_id":8000,"secondary_page_id":8300}}
    row=build_row("Sample","mid",d)
    assert row["itemIds"]==[1,2,3,4,5] and row["runes"]==[8000,8300]
    print("Parser and build extraction tests passed")

if __name__ == "__main__":
    self_test()
    if os.environ.get("OPGG_BULK_APPROVED") != "true":
        print("Bulk collection not enabled: confirm permission and limits with OP.GG first.")
        raise SystemExit(0)
    init=rpc("initialize",{"protocolVersion":protocol,"capabilities":{},"clientInfo":{"name":"lol-build-gacha","version":"1.0"}},1)
    protocol=init.get("protocolVersion",protocol)
    rpc("notifications/initialized")
    request_id=2
    def call(name,args):
        global request_id
        request_id+=1
        result=rpc("tools/call",{"name":name,"arguments":args},request_id)
        time.sleep(3)
        return decode(result)
    common={"lang":"en_US"}
    roster=call("lol_list_champions",{**common,"desired_output_fields":["data.champions[].{champion_id,key,name,release_date}"]})["data"]["champions"]
    lane_stats=call("lol_list_lane_meta_champions",{**common,"position":"all","desired_output_fields":["data.positions."+p+"[].{ban_rate,champion,is_rip,kda,kill,pick_rate,play,rank,rank_prev,rank_prev_patch,role_rate,tier,win,win_rate}" for p in LANES]})["data"]["positions"]
    def key(n):return re.sub(r"[^a-z0-9]","",n.lower())
    primary={}
    for lane in LANES:
        for row in lane_stats.get(lane,[]):
            n=key(row["champion"])
            score=(row.get("role_rate") or 0,row.get("play") or 0)
            if n not in primary or score>primary[n][0]:
                primary[n]=(score,lane)
    results=[];skipped=[];errors=[]
    for champ in roster:
        name=champ["name"];lane=primary.get(key(name),(None,None))[1]
        if not lane or lane=="support":
            skipped.append({"name":name,"reason":lane or "no lane stats"})
            continue
        # API documents champion name as UPPER_SNAKE_CASE.
        token=re.sub(r"[^A-Za-z0-9 ]","",name).replace(" ","_").upper()
        try:
            d=call("lol_get_champion_analysis",{**common,"game_mode":"ranked","champion":token,"position":lane,"tier":"emerald","desired_output_fields":FIELDS})["data"]
            results.append(build_row(name,lane,d))
            print("OK",name,lane,flush=True)
        except urllib.error.HTTPError as e:
            if e.code in (401,403,429,503):raise
            errors.append({"name":name,"reason":str(e)})
        except (ValueError,KeyError,IndexError,TypeError) as e:
            errors.append({"name":name,"reason":str(e)})
    # Never overwrite a usable snapshot with a seriously incomplete one.
    out=Path("builds.json")
    if len(results)<max(1,int((len(roster)-len(skipped))*.85)):
        raise RuntimeError(f"Insufficient coverage: {len(results)} successful, {len(errors)} errors")
    if out.exists():
        old=json.loads(out.read_text())
        if len(results)<len(old.get("builds",[]))*.9:
            raise RuntimeError("Coverage dropped; preserving previous snapshot")
    payload={"source":"OP.GG","updatedAt":datetime.now(timezone.utc).isoformat(),"tier":"emerald","method":"highest-rate three-item core plus distinct fourth/fifth items and top boots/runes; not full-build joint frequency","rosterCount":len(roster),"builds":results,"skipped":skipped,"errors":errors}
    tmp=out.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n")
    tmp.replace(out)
    print(f"Saved {len(results)} builds; skipped {len(skipped)}, errors {len(errors)}")
