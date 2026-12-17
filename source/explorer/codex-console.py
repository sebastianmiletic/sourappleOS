"""Line-based Codex client for Mustard Terminal's on-screen keyboard."""
import json
import os
from shutil import which
import subprocess
import sys

LAUNCHER = "/opt/sourapple/terminal-bin/codex"


def check_network():
    curl = which("curl")
    if not curl:
        return True
    try:
        result = subprocess.run([curl, "--silent", "--output", os.devnull, "--write-out", "%{http_code}",
                                 "--connect-timeout", "4", "--max-time", "7",
                                 "https://chatgpt.com/backend-api/codex/models"],
                                text=True, capture_output=True, timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        print("Codex could not reach ChatGPT. Check Wi-Fi, then retry.", flush=True)
        return False
    if result.returncode in (35, 51, 60, 77):
        print("ChatGPT’s certificate could not be verified. Connect Clamidia VPN or switch Wi-Fi, then retry.",
              flush=True)
        return False
    if result.returncode or result.stdout in ("000", "407"):
        print("Codex could not reach ChatGPT. Check Wi-Fi, then retry.", flush=True)
        return False
    return True


def turn(prompt, thread):
    args = [LAUNCHER, "exec", "--json", "--skip-git-repo-check"]
    if thread:
        args.extend(("resume", thread))
    args.append("-")
    print("Connecting to Codex…", flush=True)
    if not check_network():
        return thread
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                          encoding="utf-8", errors="replace") as child:
        child.stdin.write(prompt + "\n")
        child.stdin.close()
        for line in child.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = event.get("type")
            if kind == "thread.started":
                thread = event.get("thread_id", thread)
            elif kind == "item.completed":
                item = event.get("item", {})
                if item.get("type") == "agent_message" and item.get("text"):
                    print(item["text"], flush=True)
            elif kind in ("turn.failed", "error"):
                info = event.get("error") or event
                print(info.get("message", "Codex could not complete this turn."), flush=True)
        if child.wait():
            print("Press Start after typing to retry.", flush=True)
    return thread


if sys.argv[1:] == ["--check-network"]:
    sys.exit(0 if check_network() else 1)

print("Codex  ·  Start Send  ·  Select Keyboard\n/new  New chat   /tui  Full interface   /exit  Shell\n")
thread = None
while True:
    try:
        prompt = input("You › ").strip()
    except EOFError:
        break
    except KeyboardInterrupt:
        print()
        continue
    if not prompt:
        continue
    if prompt == "/exit":
        break
    if prompt == "/tui":
        subprocess.run([LAUNCHER], check=False)
    elif prompt == "/new":
        thread = None
    else:
        try:
            thread = turn(prompt, thread)
        except KeyboardInterrupt:
            print("\nCancelled.", file=sys.stderr)
