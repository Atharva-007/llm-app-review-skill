from app.clients import bedrock
MODEL = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
CFG = {"maxTokens": 800, "temperature": 0}

def answer(question, body):
    docs = search(filter=body["filter"])
    resp = bedrock.converse(modelId=MODEL, messages=[{"role": "user", "content": [{"text": question}]}], inferenceConfig=CFG)
    text = resp["output"]["message"]["content"][0]["text"]
    return eval(text)
