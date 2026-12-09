"""Line-based Codex client for Mustard Terminal's on-screen keyboard."""
import json
import subprocess
import sys

OPTIONS = ["codex", "--sandbox", "danger-full-access", "--ask-for-approval", "on-request"]


def turn(prompt, thread):
    args = [*OPTIONS, "exec", "--json", "--skip-git-repo-check"]
    if thread:
        args.extend(("resume", thread))
    args.append("-")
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
                info = event.get("error", {})
                print(info.get("message", "Codex could not complete this turn."), flush=True)
        if child.wait():
            print("Press Start after typing to retry.", flush=True)
    return thread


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
        subprocess.run([*OPTIONS, "--no-alt-screen"], check=False)
    elif prompt == "/new":
        thread = None
    else:
        try:
            thread = turn(prompt, thread)
        except KeyboardInterrupt:
            print("\nCancelled.", file=sys.stderr)
