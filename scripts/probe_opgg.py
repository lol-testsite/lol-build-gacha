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

init = rpc("initialize", {"protocolVersion":protocol,"capabilities":{},"clientInfo":{"name":"lol-build-gacha-probe","version":"0.1"}}, 1)
protocol = init.get("protocolVersion", protocol)
rpc("notifications/initialized")
tools = rpc("tools/list", {}, 2)["tools"]
names = {"lol_list_champions","lol_list_lane_meta_champions","lol_get_champion_analysis"}
print(json.dumps([t for t in tools if t["name"] in names],ensure_ascii=False,indent=2))
assert any(t["name"]=="lol_get_champion_analysis" for t in tools), "Champion analysis tool not found"

# Stage 2: verify actual response payloads before enabling bulk updates.
def sample(name, args, label, limit=24000):
    result = rpc("tools/call", {"name":name, "arguments":args}, sample.next_id)
    sample.next_id += 1
    if result.get("isError"):
        raise RuntimeError(label + ": " + json.dumps(result,ensure_ascii=False))
    raw = json.dumps(result,ensure_ascii=False,indent=2)
    print("=== " + label + " ===")
    print(raw[:limit])
    if len(raw)>limit:
        print("... truncated for diagnostic log only ...")
    return result

sample.next_id = 3
sample("lol_list_champions", {"lang":"en_US","desired_output_fields":["data.champions[].{champion_id,key,name,release_date}"]}, "CHAMPION LIST", 7000)
lanes = ["top","jungle","mid","adc","support"]
sample("lol_list_lane_meta_champions", {"lang":"en_US","position":"all","desired_output_fields":["data.positions."+p+"[].{ban_rate,champion,is_rip,kda,kill,pick_rate,play,rank,rank_prev,rank_prev_patch,role_rate,tier,win,win_rate}" for p in lanes]}, "LANE STATS", 14000)
sample("lol_get_champion_analysis", {"game_mode":"ranked","champion":"AHRI","position":"mid","lang":"en_US","tier":"emerald","desired_output_fields":[
"champion","position","data.boots.{ids[],ids_names[],pick_rate,play,win}","data.core_items.{ids[],ids_names[],pick_rate,play,win}","data.fourth_items[].{ids[],ids_names[],pick_rate,play,win}","data.fifth_items[].{ids[],ids_names[],pick_rate,play,win}","data.last_items[].{ids[],ids_names[],pick_rate,play,win}","data.sixth_items[].{ids[],ids_names[],pick_rate,play,win}","data.runes.{id,pick_rate,play,primary_page_id,primary_page_name,primary_rune_ids[],primary_rune_names[],secondary_page_id,secondary_page_name,secondary_rune_ids[],secondary_rune_names[],stat_mod_ids[],stat_mod_names[],win}","data.summary.positions[].name","data.summary.positions[].stats.{ban_rate,kda,pick_rate,play,role_rate,win_rate}"]}, "AHRI BUILD", 45000)
