"""Claude Code runs this when Claude ends its turn: send it back to the waiting loop."""
import json
import urllib.request

from .config import RUNTIME, read_json


def main():
    runtime = read_json(RUNTIME)
    if not runtime:
        return
    request = urllib.request.Request(f"http://127.0.0.1:{runtime['port']}/bridge/status",
                                     headers={"X-Studio-Token": runtime["token"]})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=3) as response:
            state = json.load(response)["claude"]
    except (OSError, ValueError):
        return                      # Studio closed: let Claude stop
    if state in ("busy", "not_listening"):
        print(json.dumps({"decision": "block", "reason":
              "The user only sees the Studio. If a request is unanswered, call reply_and_wait with your answer; "
              "otherwise call wait_for_request."}))


if __name__ == "__main__":
    main()
