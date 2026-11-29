from collections import deque
import logging
import time
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

# Configure basic logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

REQUEST_LATENCY_MS = deque(maxlen=500)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        start_time = time.time()
        response = await call_next(request)
        process_time = (time.time() - start_time) * 1000
        REQUEST_LATENCY_MS.append(round(process_time, 2))
        formatted_process_time = "{0:.2f}".format(process_time)

        logger.info(
            f"Method: {request.method} Path: {request.url.path} "
            f"Status: {response.status_code} Time: {formatted_process_time}ms"
        )
        response.headers["X-Process-Time"] = str(process_time)
        return response
