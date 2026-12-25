"""One audience request through the installed Google SDK; no hidden retries.

Run using the environment already provisioned for AIDEAL. Credentials are read
from GOOGLE_API_KEY or GEMINI_API_KEY and are never written to evidence.
"""
import hashlib
import json
import os
import sys

if __package__:
    from .response_status import classify_record
else:
    from response_status import classify_record


def response_record(response, *, detailed_usage=False):
    """Keep partial output and usage, and expose provider completion evidence."""
    # Extract the candidate text, finish information and usage from the SDK response.
    # Use the shared classifier to label completion before returning it.
    code = response.text or ''
    record = {'code': code, 'model_version': response.model_version}
    candidates = getattr(response, 'candidates', None)
    candidate = (candidates or [None])[0]
    reason = getattr(candidate, 'finish_reason', None)
    block = getattr(getattr(response, 'prompt_feedback', None), 'block_reason', None)
    record.update(finish_reason=getattr(reason, 'value', reason),
                  finish_message=getattr(candidate, 'finish_message', None),
                  prompt_block_reason=getattr(block, 'value', block),
                  completion_metadata_expected=hasattr(response, 'candidates'))
    record['truncated'] = record['finish_reason'] == 'MAX_TOKENS'
    usage = response.usage_metadata
    if usage is not None:
        record['usage'] = {
            'input_tokens': usage.prompt_token_count,
            'output_tokens': (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0),
        }
        if detailed_usage:
            record['usage'].update(
                visible_output_tokens=usage.candidates_token_count,
                thinking_tokens=usage.thoughts_token_count,
                cached_input_tokens=usage.cached_content_token_count,
                tool_use_prompt_tokens=usage.tool_use_prompt_token_count,
                total_tokens=usage.total_token_count)
    return classify_record(record)


def main(*, thinking_level=None, timeout_ms=120000):
    """Submit one stdin request. Only the Flash preview CLI supplies a thinking level."""
    request = json.load(sys.stdin)
    flash = thinking_level is not None
    if flash and request['model'] != 'gemini-3-flash-preview':
        raise ValueError('This adapter requires model gemini-3-flash-preview')
    cap = request['max_output_tokens']
    if type(cap) is not int or cap <= 0:
        raise ValueError('max_output_tokens must be a positive integer')
    key = os.environ.get('GOOGLE_API_KEY') or os.environ.get('GEMINI_API_KEY')
    if not key:
        raise RuntimeError('Set GOOGLE_API_KEY or GEMINI_API_KEY in the launching environment')

    # AIDEAL accounts for retries explicitly. Never let the SDK retry in the background.
    from google import genai
    from google.genai import types

    http = {'retry_options': types.HttpRetryOptions(attempts=1)}
    config = dict(system_instruction=request['system'], temperature=request['temperature'],
                  max_output_tokens=cap)
    client_options = {}
    if flash:
        # Preserve the preview adapter's explicit endpoint and billing settings.
        http.update(api_version='v1beta', base_url='https://generativelanguage.googleapis.com',
                    timeout=timeout_ms)
        client_options['vertexai'] = False
        config.update(candidate_count=1, thinking_config=types.ThinkingConfig(
            thinking_level=thinking_level, include_thoughts=False))

    # Break here to inspect the public text and generation options for either CLI.
    with genai.Client(api_key=key, http_options=types.HttpOptions(**http), **client_options) as client:
        response = client.models.generate_content(
            model=request['model'], contents=request['prompt'],
            config=types.GenerateContentConfig(**config))

    record = response_record(response, detailed_usage=flash)
    if flash:
        settings = {
            'model': request['model'], 'thinking_level': thinking_level,
            'include_thoughts': False, 'temperature': request['temperature'],
            'max_output_tokens': cap, 'candidate_count': 1,
            'timeout_ms': timeout_ms, 'http_attempts': 1,
            'api_version': http['api_version'], 'base_url': http['base_url'],
            'vertexai': False, 'sdk_version': genai.__version__,
        }
        record['adapter_settings'] = settings
        record['adapter_settings_sha256'] = hashlib.sha256(json.dumps(
            settings, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    print(json.dumps(record))


if __name__ == '__main__':
    main()
