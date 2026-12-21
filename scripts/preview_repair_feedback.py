"""Preview concise JVM repair messages on a frozen discovery pilot.

Read-only. No model calls, candidate execution, or rescoring. The old pilot keeps
its own prompt formatter. A future study must freeze this policy separately.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from statistics import median

POLICY = 'discovery-compiler-feedback-v2'
LIMIT = 500
HEADER = re.compile(r'Candidate\.(scala|java):\d+: error: .+')
DECLARATION = {
    'scala': re.compile(r'^\s*def\s+solve\s*\(', re.M),
    'java': re.compile(r'^\s*(?:public\s+)?static\s+int\s*\[\s*]\s+solve\s*\(', re.M),
}


def compact_feedback(code, previous, worker):
    """Keep the public headline. Add only verified facts about the submitted code.

    Never forward raw standard error, runtime values, test inputs, or expected
    answers. In particular, the extra words below come from fixed templates.
    """
    header = HEADER.fullmatch(previous)
    if not header or worker.get('status') != 'compile' or worker.get('diagnostic') != previous:
        return previous
    detail = worker.get('detail', {})
    if detail.get('returncode') != 1:
        return previous
    language = header[1]
    additions = []
    # The checker already wraps the proposed body in solve. A second definition
    # is legal as a local Scala definition but returns Unit when it ends a block.
    declaration = DECLARATION[language].search(code)
    if declaration:
        line = code.count('\n', 0, code.index('solve', declaration.start())) + 1
        additions.append(f'Your line {line} declares solve. The checker already declares it. '
                         'Return only the method body, without its signature or outer braces.')
        additions.append('End with an Array[Int] expression.' if language == 'scala'
                         else 'Use a return statement with an int[] value.')
    stderr = detail.get('stderr', '')
    # Only report a type pair actually present in the compiler diagnostics.
    # The mismatch may follow another error, so retain the first error as well.
    if language == 'scala' and re.search(
        r'(?m)^Candidate\.scala:\d+: error: type mismatch;[ \t]*\n'
        r'[ \t]*found\s*:\s*Unit\s*\n[ \t]*required\s*:\s*Array\[Int\][ \t]*$', stderr
    ):
        additions.append('Compiler found Unit where Array[Int] was required.')
    if language == 'java' and previous.endswith('cannot find symbol'):
        # A javac headline omits the missing name. Allow only a token also
        # present in the agent's source and only from this diagnostic block.
        _, marker, rest = stderr.partition(previous + '\n')
        first = re.split(r'(?m)^\S+\.(?:java|scala):\d+:', rest)[0]
        missing = re.search(r'(?m)^\s*symbol:\s+(method|class|variable)\s+(\w+)', first)
        if marker and missing and re.search(r'\b' + re.escape(missing[2]) + r'\b', code):
            additions.append(f'Check the {missing[1]} {missing[2]} against the public API.')
    message = previous
    for addition in additions:
        if len(message) + len(addition) + 1 <= LIMIT:
            message += '\n' + addition
    return message


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def with_feedback(result, code, evidence):
    """Adapt one verified discovery verdict without changing the grade or raw log."""
    previous = result['public_feedback']
    if result['passed'] or not HEADER.fullmatch(previous):
        return result
    receipt = read(evidence / 'worker-0000.json')
    if receipt['status'] != 0:
        raise ValueError('Unverified compiler receipt at ' + str(evidence))
    message = compact_feedback(code, previous, json.loads(receipt['stdout']))
    return dict(result, public_feedback=message)


def evaluate(study, library, case, code, enabled, evidence, *, accept_matching_header=False):
    """Opt-in replacement for pilot_checks.evaluate in a separately frozen run.

    Keep format handling independent of feedback quality. Enable the header
    option only under a policy that accepts both forms. Never change a score
    after execution. The existing chain appends the message to its next request.
    """
    try:
        from studies.discovery import pilot_checks
    except ModuleNotFoundError as exc:
        if exc.name != 'studies.discovery':
            raise
        raise ValueError('Replay requires the frozen study package. For public results, run scripts/discovery_metrics.py.') from exc
    if library not in ('rdpro', 'thumbnailator'):
        return pilot_checks.evaluate(study, library, case, code, enabled, evidence)
    from scripts.replay_discovery_jvm import method_body
    import hashlib
    submitted = method_body(library, code) if accept_matching_header else code
    # A previous worker may have returned before the controller checkpointed
    # the verdict. Keep that receipt and read only the current invocation's log.
    if (evidence/'feedback-policy.json').exists() or any(evidence.glob('worker-*.json')):
        from tempfile import mkdtemp
        evidence = Path(mkdtemp(prefix='recheck-', dir=evidence))
    result = pilot_checks.evaluate(study, library, case, submitted, enabled, evidence)
    result = with_feedback(result, submitted, evidence)
    # Keep the policy receipt private and separate from the model's request.
    evidence.mkdir(parents=True, exist_ok=True)
    with (evidence / 'feedback-policy.json').open('x', encoding='utf-8') as f:
        json.dump(dict(policy=POLICY, accept_matching_header=accept_matching_header,
                       removed_header=code != submitted,
                       original_sha256=hashlib.sha256(code.encode()).hexdigest(),
                       submitted_sha256=hashlib.sha256(submitted.encode()).hexdigest()), f)
    return result


def preview(root):
    """Compare the two messages for real R1/R2 requests. Never rewrite a trial."""
    counts = Counter()
    lengths = {k: [] for k in ('input tokens', 'output tokens', 'feedback characters',
                                'documentation share (%)', 'preview characters')}
    examples = {}
    for path in sorted((root / 'run/chains').glob('*/R*/request.json')):
        stage = path.parent
        prompt = read(path)['prompt']
        response = read(stage / 'response.json')['body']
        counts['responses'] += 1
        counts['stopped normally'] += int(response['finish_reason'] == 'STOP' and
                                          not response['truncated'] and not response['prompt_block_reason'])
        for field in ('input', 'output'):
            lengths[field+' tokens'].append(response['usage'][field+'_tokens'])
        if stage.name == 'R0':
            continue
        prior = stage.parent / ('R' + str(int(stage.name[1:]) - 1))
        verdict = read(prior / 'verdict.json')['body']
        original = verdict['public_feedback']
        base = read(stage.parent / 'R0/request.json')['prompt']
        if prompt != base + '\n\nCOMPLETE PREVIOUS SOLUTION\n' + verdict['code'] + '\n\nEXECUTION FEEDBACK\n' + original:
            raise ValueError('Unrecognized repair format at ' + str(stage))
        counts['retries'] += 1
        lengths['feedback characters'].append(len(original))
        lengths['documentation share (%)'].append(100 * len(base.split('\n\nDOCUMENTATION\n', 1)[1]) / len(prompt))
        if not HEADER.fullmatch(original):
            continue
        message = with_feedback(verdict, verdict['code'], prior/'private')['public_feedback']
        counts['compiler retries'] += 1
        if message != original:
            counts['expanded compiler feedback'] += 1
            lengths['preview characters'].append(len(message))
            language = HEADER.fullmatch(original)[1]
            if 'declares solve' in message:
                counts['declaration reminders'] += 1
                if language == 'java' or 'type mismatch' in original:
                    examples.setdefault(language, message)
    if not counts['responses']:
        raise ValueError('Expected the discovery pilot directory containing run/chains.')
    print(POLICY, 'offline preview only')
    print(dict(counts))
    for name, values in lengths.items():
        if values:
            print(f'{name}: median {median(values):.1f}, maximum {max(values):.1f}')
    for language, message in examples.items():
        print('\n' + language + '\n' + message)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pilot', type=Path)
    preview(parser.parse_args().pilot)
