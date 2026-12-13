"""Start the app:  python -m app

Options:
  --no-browser       don't open the browser
  --data-dir PATH    keep the profile and search history somewhere other than ./data
  --demo             try it with made-up data: a fictional CV and sample jobs, no online searches
                     and no AI. Runs on port 8766 in a temporary folder, so it never touches your
                     real data or a copy of Job Finder that's already running.
"""
import json
import os
import socket
import sys
import tempfile
import threading
import time
import webbrowser
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import uvicorn

HOST = "127.0.0.1"


def port_in_use(url_port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        return s.connect_ex((HOST, url_port)) == 0


def stop_running_copy(url: str, port: int) -> str:
    """If Job Finder is already running (e.g. an older copy after an update), ask it to close.
    Returns "stopped", "busy" (it's in the middle of a search), "old" (a copy too old to be
    stopped this way) or "other" (not Job Finder)."""
    try:
        meta = json.load(urlopen(f"{url}/api/meta", timeout=5))
    except (URLError, OSError, ValueError):
        return "other"
    if not isinstance(meta, dict) or "sites" not in meta:
        return "other"
    request = Request(f"{url}/api/shutdown", data=json.dumps({"confirm": True}).encode(),
                      headers={"Content-Type": "application/json"}, method="POST")
    try:
        urlopen(request, timeout=5)
    except HTTPError as e:
        if e.code == 409:
            return "busy"
        if e.code == 404:
            return "old"
    except (URLError, OSError):
        pass
    for _ in range(40):
        if not port_in_use(port):
            return "stopped"
        time.sleep(0.25)
    return "old"


def main() -> None:
    demo = "--demo" in sys.argv
    if demo:
        os.environ["JOBFINDER_DEMO"] = "1"
        # Always a fresh temporary folder, never the real data folder.
        os.environ["JOBFINDER_DATA_DIR"] = tempfile.mkdtemp(prefix="jobfinder-demo-")
    if "--data-dir" in sys.argv:
        os.environ["JOBFINDER_DATA_DIR"] = sys.argv[sys.argv.index("--data-dir") + 1]
    port = int(os.environ.get("JOBFINDER_PORT", "8766" if demo else "8765"))
    url = f"http://{HOST}:{port}"

    if port_in_use(port):
        result = stop_running_copy(url, port)
        if result == "stopped":
            print("\n  Closed the copy of Job Finder that was already running.")
        elif result == "busy":
            print(f"\n  Job Finder is already running at {url} and is in the middle of a search.\n"
                  "  Let it finish (or cancel it on the page), then start Job Finder again.\n")
            sys.exit(1)
        else:
            what = "An older copy of Job Finder" if result == "old" else "Another program"
            print(f"\n  {what} is already using {url}.\n"
                  "  Close its window (or restart your computer), then start Job Finder again.\n")
            sys.exit(1)

    if demo:
        from app import demo as demo_data  # imported after the data folder is chosen

        demo_data.seed()
        print("\n  DEMO MODE: a fictional CV and made-up jobs. Searches don't go online and nothing")
        print("  touches your real data. Close this window to end the demo.")
    print(f"\n  Job Finder is running at {url}\n  Close this window (or press Ctrl+C) to stop it.\n")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run("app.main:app", host=HOST, port=port, log_level="warning")


if __name__ == "__main__":
    main()
