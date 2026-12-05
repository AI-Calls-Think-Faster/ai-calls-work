from collections import OrderedDict
from dataclasses import dataclass
from math import ceil
from time import monotonic
from typing import Literal

from src.core.config import AuthSettings
from src.web.auth_errors import AuthError, AuthFailure

Action = Literal["login", "forgot", "verify"]


@dataclass
class Bucket:
    expires_at: float
    count: int = 0


class AuthRateLimiter:
    def __init__(self, settings: AuthSettings) -> None:
        self.window = settings.rate_window_s
        self.max_keys = settings.rate_max_keys
        self.limits = {
            "login": (settings.login_ip_limit, settings.login_account_limit),
            "forgot": (settings.forgot_ip_limit, settings.forgot_account_limit),
            "verify": (settings.verify_ip_limit, settings.verify_account_limit),
        }
        self._buckets: OrderedDict[tuple[str, str, str], Bucket] = OrderedDict()

    def check(self, action: Action, ip: str, email: str) -> None:
        now = monotonic()
        while self._buckets and next(iter(self._buckets.values())).expires_at <= now:
            self._buckets.popitem(last=False)

        keys = ((action, "ip", ip), (action, "account", email))
        for key, limit in zip(keys, self.limits[action], strict=True):
            bucket = self._buckets.get(key)
            if bucket and bucket.count >= limit:
                raise AuthError(AuthFailure.RATE_LIMITED, ceil(bucket.expires_at - now))

        new_buckets = sum(key not in self._buckets for key in keys)
        if len(self._buckets) + new_buckets > self.max_keys:
            raise AuthError(AuthFailure.RATE_LIMITED, self.window)
        for key in keys:
            bucket = self._buckets.setdefault(key, Bucket(now + self.window))
            bucket.count += 1
