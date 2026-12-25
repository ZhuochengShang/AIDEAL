"""One Gemini 3 Flash request, with explicit low/minimal thinking and no retries."""
import argparse
from functools import partial

if __package__:
    from . import model_adapter
else:
    import model_adapter


# Existing callers can still normalize a saved Flash response without a request.
base_response_record = model_adapter.response_record
response_record = partial(base_response_record, detailed_usage=True)


def main(argv=None):
    # Read one evaluator request from standard input. The CLI options choose the
    # thinking level and HTTP timeout for this one call.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--thinking-level', choices=('low', 'minimal'), default='low')
    parser.add_argument('--timeout-ms', type=int, default=120000,
                        help='SDK HTTP timeout in milliseconds (default: 120000)')
    args = parser.parse_args(argv)
    if args.timeout_ms <= 0:
        parser.error('--timeout-ms must be positive')
    model_adapter.main(thinking_level=args.thinking_level, timeout_ms=args.timeout_ms)


if __name__ == '__main__':
    main()
