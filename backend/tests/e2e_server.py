"""Backend with simulated audio + speech-to-text, for UI end-to-end runs (not shipped).

Usage: IC_TOKEN=... IC_PORT=8765 python -m tests.e2e_server
"""

import itertools
import json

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


CHAT_ANSWERS = {
    "aks": "I keep the old node pool running until the new one is healthy. If the upgrade fails, "
    "I cordon and drain the new pool and scale the old pool back up, so workloads move back "
    "without downtime.\n\n```bash\nkubectl cordon aks-new-1\nkubectl drain aks-new-1 "
    "--ignore-daemonsets\naz aks nodepool scale -g rg --cluster-name aks -n old -c 3\n```\n\n"
    "**Key points**\n- Blue-green node pools\n- PodDisruptionBudgets protect availability\n"
    "- Roll back by moving workloads, not by downgrading",
    "terraform": "I never put secrets in plain variables: I read them from Key Vault at apply "
    "time, mark outputs as `sensitive`, and keep state in an encrypted remote backend with "
    "locked-down access.\n\n**Key points**\n- Remote, encrypted state\n- `sensitive = true`\n"
    "- Key Vault data sources",
    "short": "Keep the old pool, drain the new one, scale the old one back up.",
    "other": "Here's how I'd approach it: start from the requirement, pick the simplest design "
    "that meets it, and add monitoring from day one.",
}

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

    async def stream(self, req):
        """Chat answers arrive a few words at a time, like the real providers."""
        import asyncio

        if req.want_json:  # structured requests (scoring, screen) are not streamed
            yield await self.complete(req)
            return
        latest = req.user.split("Respond to this message:")[-1]
        if "shorter" in latest.lower():
            text = CHAT_ANSWERS["short"]
        elif "Terraform" in latest:
            text = CHAT_ANSWERS["terraform"]
        elif "roll back" in latest:
            text = CHAT_ANSWERS["aks"]
        else:
            text = CHAT_ANSWERS["other"]
        await asyncio.sleep(0.6)
        for word in text.split(" "):
            await asyncio.sleep(0.04)
            yield word + " "

    async def complete(self, req):
        import asyncio

        await asyncio.sleep(1.0)
        if "OCR" in req.user:  # screen solver request
            return SCREEN_SOLUTION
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


SCREEN_SOLUTION = json.dumps(
    {
        "is_question": True,
        "question": "1. Two Sum",
        "problem": "Return the indices of the two numbers that add up to target; "
        "each input has exactly one solution and an element can't be used twice.",
        "language": "Python",
        "extracted_code": "class Solution:\n    def twoSum(self, nums: List[int], target: int)"
        " -> List[int]:\n        for i in range(len(nums)):\n"
        "            for j in range(i, len(nums)):\n",
        "solution_code": "class Solution:\n    def twoSum(self, nums: List[int], target: int)"
        " -> List[int]:\n        seen = {}\n        for i, n in enumerate(nums):\n"
        "            if target - n in seen:\n                return [seen[target - n], i]\n"
        "            seen[n] = i\n        return []",
        "steps": [
            "Bug: j starts at i, so the same element is used twice ([3,2,4], 6 gives [0,0]).",
            "Walk the array once, remembering each value's index in a hash map.",
            "For each number, check whether target - number was already seen.",
        ],
        "time_complexity": "O(n), one pass",
        "space_complexity": "O(n) for the map",
        "examples": [
            {"input": "nums = [3,2,4], target = 6", "output": "[1,2]", "explanation": ""},
            {"input": "nums = [3,3], target = 6", "output": "[0,1]", "explanation": ""},
        ],
        "edge_cases": ["Duplicates like [3,3]", "Negative numbers", "Pair at the very end"],
        "answer": "Your loop let j equal i, so an element pairs with itself. I'd replace the "
        "double loop with one pass and a hash map, which also makes it O(n).",
    }
)


async def _fake_capture():
    from pathlib import Path

    return Path("e2e-window.png"), "Google Chrome"


SCREEN_FAKES = {
    "capture": _fake_capture,
    "capture_window": _fake_capture,
    "ocr": lambda path: (
        "1. Two Sum\nGiven an array of integers nums and an integer target, "
        "return indices of the two numbers such that they add up to target."
    ),
    "discard_image": lambda path: None,
    "prepare": lambda path: (b"jpg", "image/jpeg"),
}


class E2ELive:
    """Simulated Deepgram live stream: words arrive one by one while 'the interviewer' talks."""

    QUESTION = "How would you roll back a failed AKS node pool upgrade?"

    def __init__(self, on_event):
        self.on_event = on_event
        self.chunks = 0
        self.speaking = False

    async def start(self):
        return None

    def send(self, chunk):
        import asyncio

        self.chunks += 1
        if self.chunks == 10:  # one second into the meeting audio
            asyncio.get_running_loop().create_task(self._talk())

    async def _talk(self):
        import asyncio

        words = self.QUESTION.split(" ")
        self.speaking = True
        for i in range(1, len(words)):
            await self.on_event({"kind": "interim", "text": " ".join(words[:i])})
            await asyncio.sleep(0.25)
        self.speaking = False
        await asyncio.sleep(0.4)  # Deepgram's end-of-speech delay
        await self.on_event({"kind": "final", "text": self.QUESTION, "start": 1.0, "duration": 2.5})
        await asyncio.sleep(1.0)
        await self.on_event({"kind": "interim", "text": "And how would you size"})
        await asyncio.sleep(0.3)
        await self.on_event(
            {"kind": "interim", "text": "And how would you size the node pools for"}
        )

    async def close(self):
        return None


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
        screen=SCREEN_FAKES,
        live_factory=lambda on_event: E2ELive(on_event),
    )
    uvicorn.run(app, host="127.0.0.1", port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
