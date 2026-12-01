import json

import boto3
from flask import Flask, request

app = Flask(__name__)
textract = boto3.client("textract")
bedrock = boto3.client("bedrock-runtime")


@app.post("/invoice")
def invoice():
    save_path = "/srv/in/" + request.form["name"]
    request.files["f"].save(save_path)
    blocks = textract.analyze_document(Document={"Bytes": open(save_path, "rb").read()}, FeatureTypes=["FORMS"])["Blocks"]
    ocr_text = " ".join(b["Text"] for b in blocks if "Text" in b)
    resp = bedrock.converse(modelId="anthropic.claude-3-haiku-20240307-v1:0",
                            messages=[{"role": "user", "content": [{"text": "Extract the total from: " + ocr_text}]}],
                            inferenceConfig={"maxTokens": 200})
    out = resp["output"]["message"]["content"][0]["text"]
    total = eval(out)
    return {"total": total}
