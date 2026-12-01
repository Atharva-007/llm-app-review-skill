import anthropic
client = anthropic.Anthropic(timeout=30, max_retries=2)
MODEL = "claude-sonnet-4-5"

def run(user_msg, tools):
    msgs = [{"role": "user", "content": user_msg}]
    resp = client.messages.create(model=MODEL, max_tokens=1024, messages=msgs, tools=tools,
                                  temperature=0.2, top_p=0.9)
    while resp.stop_reason == "tool_use":
        msgs.append({"role": "assistant", "content": resp.content})
        msgs.append({"role": "user", "content": run_tools(resp)})
        resp = client.messages.create(model=MODEL, max_tokens=1024, messages=msgs, tools=tools)
    return resp
