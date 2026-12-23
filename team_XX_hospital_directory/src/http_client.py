import logging
import time

import requests


RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def create_session(user_agent):
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": user_agent,
            "Accept": "application/json, text/plain, */*",
        }
    )
    return session


def _retry_after_seconds(response):
    value = response.headers.get("Retry-After")
    if not value:
        return 0

    try:
        return max(0, float(value))
    except ValueError:
        return 0


def request_with_retry(
    session,
    method,
    url,
    *,
    timeout,
    max_retries,
    backoff_seconds,
    **kwargs,
):
    logger = logging.getLogger(__name__)
    last_error = None

    for attempt in range(1, max_retries + 1):
        try:
            response = session.request(
                method=method,
                url=url,
                timeout=timeout,
                **kwargs,
            )

            if response.status_code in RETRYABLE_STATUS_CODES:
                if attempt == max_retries:
                    response.raise_for_status()

                exponential_wait = backoff_seconds * (2 ** (attempt - 1))
                wait_seconds = max(
                    exponential_wait,
                    _retry_after_seconds(response),
                )
                logger.warning(
                    "HTTP %s from %s. Retry %s/%s after %.1f seconds.",
                    response.status_code,
                    url,
                    attempt,
                    max_retries,
                    wait_seconds,
                )
                response.close()
                time.sleep(wait_seconds)
                continue

            response.raise_for_status()
            return response

        except (requests.Timeout, requests.ConnectionError) as exc:
            last_error = exc
            if attempt == max_retries:
                break

            wait_seconds = backoff_seconds * (2 ** (attempt - 1))
            logger.warning(
                "Request error: %s. Retry %s/%s after %.1f seconds.",
                exc,
                attempt,
                max_retries,
                wait_seconds,
            )
            time.sleep(wait_seconds)

        except requests.HTTPError:
            raise

    raise RuntimeError(
        f"Request failed after {max_retries} attempts: {url}"
    ) from last_error
