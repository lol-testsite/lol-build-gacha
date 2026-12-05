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
