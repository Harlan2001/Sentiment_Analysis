"""Exercise actual SDK header/error shapes without making any network request."""

import httpx
import pytest
from openai import APIStatusError, OpenAI

from backend.common.usage_audit import observation


@pytest.mark.parametrize("status", [200, 429])
def test_actual_sdk_preserves_header_id_and_usage_on_each_attempt(status):
    attempts = []

    def respond(request):
        attempts.append(request)
        return httpx.Response(
            status,
            headers={"x-request-id": "development_test_provider_header"},
            json={
                "id": "development_test_completion_id",
                "object": "chat.completion",
                "created": 0,
                "model": "development_test",
                "choices": [],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
            },
        )

    with OpenAI(
        api_key="development_test_not_a_secret",
        base_url="https://unit.invalid/v1",
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(respond)),
    ) as client:
        if status == 200:
            response = client.chat.completions.create(model="development_test", messages=[])
            seen = observation(response=response)
            assert seen["provider_response_id"] == "development_test_completion_id"
        else:
            with pytest.raises(APIStatusError) as error:
                client.chat.completions.create(model="development_test", messages=[])
            seen = observation(error=error.value)

    assert len(attempts) == 1
    assert seen["provider_request_id"] == "development_test_provider_header"
    assert seen["tokens"] == (100, 20, 120)
    assert seen["usage_known"] is True
