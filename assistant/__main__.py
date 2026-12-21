"""Run with python -m assistant, or add --web for the local dashboard."""

import argparse
import asyncio
import json

from .agents.calendar import due_reminders
from .memory import Store
from .orchestrator import Assistant
from .server import serve


async def watch_reminders(store):
    while True:
        for text in due_reminders(store):
            print(f"\nReminder · {text}", flush=True)
        await asyncio.sleep(15)


async def chat(bot):
    print(
        "Try 'Show my tasks' or 'Research recursion, plan 3 days of study, then email the plan to priya@example.com'."
    )
    print("Type exit to quit.")
    watcher = asyncio.create_task(watch_reminders(bot.store))
    try:
        while True:
            request = (await asyncio.to_thread(input, "\nYou > ")).strip()
            if request.lower() in {"quit", "exit"}:
                break
            if not request:
                continue
            if len(request) > 2000:
                print("Please keep requests under 2001 characters.")
                continue
            report = await bot.ask(request)
            while action := report["approval"]:
                print("Review", action["tool"], "(simulated)")
                for key, value in action["args"].items():
                    print(f"{key}\n{value}")
                decision = await asyncio.to_thread(input, "Approve this exact action? [y/N] ")
                report = await bot.approve(
                    action["token"], decision.strip().lower() in {"yes", "y"}
                )
            print(" → ".join(f"{s['tool']} [{s['status']}]" for s in report["steps"]))
            print(report["answer"])
            print(f"{report['status']} · {report['latency_ms']} ms · {json.dumps(report['usage'])}")
    finally:
        watcher.cancel()


def main():
    parser = argparse.ArgumentParser(description="Study desk · personal assistant")
    parser.add_argument("--web", action="store_true", help="start the local browser interface")
    parser.add_argument("--port", type=int, default=8765, help="dashboard port (default 8765)")
    parser.add_argument(
        "--db", default="study.sqlite3", help="SQLite path or :memory: for a disposable session"
    )
    parser.add_argument(
        "--online",
        action="store_true",
        help="allow public lookups and model planning with an environment API key",
    )
    options = parser.parse_args()
    if not 1 <= options.port <= 65535:
        parser.error("Choose a port from 1 to 65535.")
    store = Store(options.db)
    bot = Assistant(store, online=options.online)
    print(f"Study desk · {bot.mode} · local calendar · simulated email")
    if options.online:
        print(
            "Online research shares queries. Model planning shares the request, preferences and recent topics when a key is set."
        )
    try:
        if options.web:
            serve(bot, options.port)
        else:
            asyncio.run(chat(bot))
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        store.close()


if __name__ == "__main__":
    main()
