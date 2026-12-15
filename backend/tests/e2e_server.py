"""Backend with simulated audio + speech-to-text, for UI end-to-end runs (not shipped).

Usage: IC_TOKEN=... IC_PORT=8765 python -m tests.e2e_server
"""

import itertools

import numpy as np
import uvicorn

from app.coach.history import History
from app.config import Settings
from app.main import create_app
from app.secrets import KeyStore
from tests.fakes import MemoryKeyring, ScriptedSource, devices, silence, speechlike

LINES = {
    "meeting": itertools.cycle(
        [
            "How would you roll back a failed AKS node pool upgrade?",
            "And how do you keep secrets out of a Terraform state file?",
        ]
    ),
    "you": itertools.cycle(
        [
            "I would cordon and drain the new pool, then scale the old one back up.",
            "Use a remote backend with encryption and mark outputs as sensitive.",
        ]
    ),
}


class ScriptedEngine:
    name = "deepgram"

    def __init__(self, keys):
        self.keys = keys
        self.turn = itertools.count()

    def configured(self):
        return bool(self.keys.get("deepgram"))

    async def transcribe(self, samples):
        # Louder clips are the meeting (see factory), quieter ones are you.
        loud = float(np.abs(samples).max()) > 0.25
        return next(LINES["meeting" if loud else "you"])


SCORE = (
    '{"score": 6, "covered": ["kubectl describe pod for events", "logs --previous"], '
    '"missed": ["OOMKilled and memory limits", "kubectl debug to reproduce"], '
    '"feedback": "Good first steps. Name the common root causes and how you confirm each.", '
    '"model_answer": "I start with kubectl describe pod to read the events and exit code, then '
    "kubectl logs --previous for the crashed container.\\n```bash\\nkubectl describe pod web-1\\n"
    'kubectl logs web-1 --previous\\n```\\nIf it was OOMKilled I raise the memory limit."}'
)


class ScriptedLlm:
    name = "mistral"

    def __init__(self, keys):
        self.keys = keys

    def configured(self):
        return bool(self.keys.get("mistral"))

    async def complete(self, req):
        import asyncio

        await asyncio.sleep(1.0)
        if "is_question" in req.system:  # live copilot request
            q = req.user.split("question:\n")[-1].splitlines()[0]
            return LIVE.replace("QUESTION", q.replace('"', "'"))
        return SCORE


LIVE = (
    '{"is_question": true, "question": "QUESTION", '
    '"answer": "I keep the old node pool until the new one is healthy. If the upgrade fails, '
    'I cordon and drain the new pool and scale the old pool back up, so traffic moves back.", '
    '"key_points": ["Blue-green node pools", "cordon and drain", "PodDisruptionBudgets"], '
    '"example": "```bash\\naz aks nodepool scale -g rg -n old --cluster-name aks --node-count 3\\n'
    'kubectl drain aks-new-1 --ignore-daemonsets\\n```"}'
)


def factory(label, device):
    amp = 0.35 if label == "meeting" else 0.2
    gap = 0.5 if label == "meeting" else 2.8
    one = np.concatenate([silence(gap), speechlike(1.6, amp=amp), silence(2.6 - gap + 1.2)])
    return ScriptedSource(label, np.tile(one, 6), realtime=True)


def main():
    settings = Settings.from_env()
    keys = KeyStore(MemoryKeyring())
    app = create_app(
        settings,
        keys=keys,
        engines=[ScriptedEngine(keys)],
        source_factory=factory,
        list_devices=devices,
        llm_engines=[ScriptedLlm(keys)],
        history=History(":memory:"),
    )
    uvicorn.run(app, host="127.0.0.1", port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
