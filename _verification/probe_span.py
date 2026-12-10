"""直接调 start_observation 看单个 span 能不能到云端。"""
import base64
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
from dotenv import load_dotenv
load_dotenv()

from langfuse import Langfuse

lf = Langfuse(
    public_key=os.environ["LANGFUSE_PUBLIC_KEY"],
    secret_key=os.environ["LANGFUSE_SECRET_KEY"],
    host=os.environ.get("LANGFUSE_BASE_URL", "https://jp.cloud.langfuse.com"),
)
lf.start_observation(
    trace_context={"trace_id": "e" * 32},
    name="probe_span_test",
    as_type="span",
    input={"x": 1},
    output={"y": 2},
    metadata={"m": 1},
)
lf.flush()

auth = "Basic " + base64.b64encode(
    f"{os.environ['LANGFUSE_PUBLIC_KEY']}:{os.environ['LANGFUSE_SECRET_KEY']}".encode()
).decode()
for i in range(5):
    req = urllib.request.Request(
        f"{os.environ.get('LANGFUSE_BASE_URL','https://jp.cloud.langfuse.com')}/api/public/v2/observations",
        headers={"Authorization": auth},
    )
    with urllib.request.urlopen(req) as r:
        data = json.load(r)
    names = [o.get("name") for o in data.get("data", [])]
    print(f"poll {i}: probe_span_test in cloud:", "probe_span_test" in names)
    if "probe_span_test" in names:
        break
    time.sleep(8)
print("note: Langfuse flush() 保证投递到 API，但服务端摄取是异步的，"
      "可能需要 15-30s 才可查（见 langfuse.flush 文档）。")
