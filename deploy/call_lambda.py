"""Send function-URL events to a locally running Lambda image and check the answers."""

import json
import sys
import time
import urllib.request

INVOKE = sys.argv[1] + "/2015-03-31/functions/function/invocations"


def get(path: str, query: str = "") -> tuple[int, str]:
    event = {
        "version": "2.0", "rawPath": path, "rawQueryString": query, "headers": {},
        "requestContext": {"http": {"method": "GET", "path": path, "sourceIp": "127.0.0.1"}},
        "isBase64Encoded": False,
    }
    request = urllib.request.Request(INVOKE, data=json.dumps(event).encode())
    with urllib.request.urlopen(request, timeout=60) as response:
        answer = json.load(response)
    if "statusCode" not in answer:
        sys.exit(f"FAILED {path}: {answer}")
    return answer["statusCode"], answer["body"]


def check(name: str, passed: bool) -> None:
    print(("ok      " if passed else "FAILED  ") + name)
    if not passed:
        sys.exit(1)


for attempt in range(30):  # the container takes a moment to start listening
    try:
        status, body = get("/health")
        break
    except OSError:
        time.sleep(1)
else:
    sys.exit("The Lambda image did not start.")
check("/health", status == 200 and json.loads(body) == {"status": "ok"})

status, body = get("/summary")
meta = json.loads(body)["meta"]
check("/summary", status == 200 and len(meta["dates"]) > 0)

status, body = get("/cascades", f"date={meta['default_date']}")
check("/cascades", status == 200 and len(json.loads(body)["cascades"]) > 0)

status, body = get("/chain", f"tail={meta['default_tail']}&date={meta['default_date']}")
check("/chain", status == 200 and len(json.loads(body)["cascades"]) > 0)

status, body = get("/")
check("/ (the page)", status == 200 and "<html" in body)

status, body = get("/cascades", "date=1999-01-01")
check("/cascades outside the data gives 404", status == 404)
