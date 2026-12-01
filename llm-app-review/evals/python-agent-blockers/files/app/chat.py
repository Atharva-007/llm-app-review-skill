import datetime
from openai import OpenAI
client = OpenAI(timeout=20)
HISTORY = []
def chat(user_text):
    system = f"Today is {datetime.datetime.now()}. You are a helpful bot. <long static policy text...>"
    HISTORY.append({"role": "user", "content": user_text})
    r = client.chat.completions.create(model="gpt-4o-2024-08-06", max_tokens=500, temperature=0.3,
                                       messages=[{"role": "system", "content": system}] + HISTORY)
    HISTORY.append({"role": "assistant", "content": r.choices[0].message.content})
    return r.choices[0].message.content
