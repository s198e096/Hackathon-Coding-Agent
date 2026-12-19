#!/usr/bin/env python3
"""Build upload-ready folders for Agentverse-hosted agents: hosted/<agent>/*.py

Agentverse hosted agents are flat folders (agent.py plus helper modules imported by name),
so this copies the shared code from dw/ and agents/ and rewrites package imports to flat ones.
Rerun after changing code in dw/ or agents/.
"""
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "hosted"

AGENTS = {
    "filing-watcher": {"agent.py": "hosted_src/watcher_agent.py",
                       "messages.py": "agents/messages.py", "scan.py": "dw/scan.py",
                       "sec.py": "dw/sec.py", "signals.py": "dw/signals.py", "ai.py": "dw/ai.py",
                       "llm.py": "dw/llm.py", "notify.py": "dw/notify.py",
                       "chat_common.py": "agents/chat_common.py", "README.md": "agents/README_watcher.md"},
    "dilution-calculator": {"agent.py": "hosted_src/calculator_agent_main.py",
                            "calculator_agent.py": "agents/calculator_agent.py",
                            "messages.py": "agents/messages.py", "calculator.py": "dw/calculator.py",
                            "market.py": "dw/market.py", "ai.py": "dw/ai.py", "llm.py": "dw/llm.py", "sec.py": "dw/sec.py",
                            "signals.py": "dw/signals.py", "chat_common.py": "agents/chat_common.py",
                            "README.md": "agents/README_calculator.md"},
    "risk-analyst": {"agent.py": "hosted_src/analyst_agent_main.py",
                     "analyst_agent.py": "agents/analyst_agent.py",
                     "messages.py": "agents/messages.py", "llm.py": "dw/llm.py", "sec.py": "dw/sec.py",
                     "chat_common.py": "agents/chat_common.py",
                     "marketplace_agents.py": "agents/marketplace_agents.py",
                     "README.md": "agents/README_analyst.md"},
}


def flatten(src: str) -> str:
    src = re.sub(r"^from dw import (\w+)", r"import \1", src, flags=re.M)
    src = re.sub(r"^from dw\.(\w+) import", r"from \1 import", src, flags=re.M)
    src = re.sub(r"^from \. import (\w+)", r"import \1", src, flags=re.M)
    src = re.sub(r"^from \.(\w+) import", r"from \1 import", src, flags=re.M)
    return src


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    for name, files in AGENTS.items():
        d = OUT / name
        d.mkdir(parents=True)
        for dest, src in files.items():
            text = (ROOT / src).read_text()
            (d / dest).write_text(flatten(text) if dest.endswith(".py") else text)
        print(f"hosted/{name}/: {', '.join(files)}")
    shutil.copy(ROOT / "hosted_src" / "DEPLOY.md", OUT / "DEPLOY.md")


if __name__ == "__main__":
    main()
