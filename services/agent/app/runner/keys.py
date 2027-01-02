"""Own keys, held only in this process's memory (TECH_SPEC §11.3, ADR 003).

The API puts a key here when a run is created (or resumed, or its plan approved); the runner takes it when it
builds the run's context and removes it when the run stops for any reason: finished, failed, cancelled, paused
for review, or the process shutting down. Nothing here is ever written anywhere. A restart loses every key,
which is the point: an own-key run then fails with `key_required_to_resume` and the user enters the key again.
"""
from dataclasses import dataclass, field
from uuid import UUID

from pydantic import SecretStr

from app.core import redact
from app.llm.policy import OWN_KEY_MODELS, OwnProvider


@dataclass(frozen=True, eq=False)             # eq=False: compared by identity (see drop)
class OwnKey:
    provider: OwnProvider
    key: SecretStr                              # SecretStr: repr() and str() show "**********"
    strong: str
    cheap: str
    tavily: SecretStr | None = field(default=None)

    @classmethod
    def build(cls, provider: OwnProvider, key: str, strong: str | None = None, cheap: str | None = None,
              tavily: str | None = None) -> "OwnKey":
        defaults = OWN_KEY_MODELS[provider]
        return cls(provider, SecretStr(key), strong or defaults["strong"], cheap or defaults["cheap"],
                   SecretStr(tavily) if tavily else None)

    def models(self) -> dict[str, str]:
        """What may be stored about this key: which provider and models. Never the key."""
        return {"provider": self.provider, "strong": self.strong, "cheap": self.cheap,
                "own_search": self.tavily is not None}


class KeyVault:
    def __init__(self) -> None:
        self._keys: dict[UUID, OwnKey] = {}

    def put(self, run_id: UUID, own: OwnKey) -> None:
        old = self._keys.get(run_id)
        self._keys[run_id] = own
        for secret in (own.key, own.tavily):
            redact.register(secret.get_secret_value() if secret else None)
        if old is not None and old is not own:
            self._forget(old)

    def get(self, run_id: UUID) -> OwnKey | None:
        return self._keys.get(run_id)

    def has(self, run_id: UUID) -> bool:
        return run_id in self._keys

    def drop(self, run_id: UUID, own: OwnKey | None = None) -> None:
        """Remove the run's key. With `own`, only if it's still that key: the user may already have sent a
        new one (approving a plan) between the run pausing and its task finishing."""
        current = self._keys.get(run_id)
        if current is None or (own is not None and current is not own):
            return
        del self._keys[run_id]
        self._forget(current)

    def _forget(self, own: OwnKey) -> None:
        if any(k.key.get_secret_value() == own.key.get_secret_value() for k in self._keys.values()):
            return                                    # the same key is still in use by another run
        redact.unregister(own.key.get_secret_value())
        if own.tavily:
            redact.unregister(own.tavily.get_secret_value())

    def __len__(self) -> int:
        return len(self._keys)
