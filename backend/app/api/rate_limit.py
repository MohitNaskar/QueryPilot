"""The shared rate limiter (slowapi).

The counters live in this process's memory and the client is identified by its IP address. Behind a
reverse proxy (for example Render) every request may appear to come from the proxy; configure the proxy
headers and move the storage to Redis before running more than one instance.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import settings

limiter = Limiter(key_func=get_remote_address, enabled=settings.rate_limit_enabled, headers_enabled=False)
