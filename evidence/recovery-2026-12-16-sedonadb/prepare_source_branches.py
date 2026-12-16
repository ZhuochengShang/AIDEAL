"""Prepare all eight SedonaDB study refs without switching the user's checkout.

The recorded cluster tree IDs bind the treatment source. Building these commits
does not establish that a wheel passed its controls. Publish treatment refs
only after verifying the separate native admission receipt.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PREFIX = 'study/2026-12-16-gemini-3.1-flash-lite/'
ARMS = (
    ('original', 'baseline', False), ('readme-only', 'baseline', True),
    ('alias-only', 'alias', False), ('error-hints-only', 'hint', False),
    ('readme-alias', 'alias', True), ('readme-error-hints', 'hint', True),
    ('alias-error-hints', 'combined', False), ('combined', 'combined', True),
)


def prepare(repo):
    proof = json.loads((HERE/'SOURCE_TREE_COMPARISON.json').read_bytes())
    patch = (HERE/'CANDIDATE_SOURCE.patch').read_bytes()

    def git(*args, stdin=None, environment=None):
        result = subprocess.run(['git', '-C', str(repo), *args], input=stdin,
                                env=environment, check=True, stdout=subprocess.PIPE)
        return result.stdout

    rows, new = [], []
    for arm, variant, generated in ARMS:
        base = proof['public_generated_readme' if generated else 'public_original']
        expected = (proof['expected_trees_with_generated_readme'][variant] if generated else
                    proof['cluster_source'][variant]['tracked_source_tree'])
        name = PREFIX + arm
        ref = 'refs/heads/' + name
        existing = git('for-each-ref', '--format=%(refname) %(objectname)', ref).decode()
        current = dict(line.split() for line in existing.splitlines()).get(ref)
        if generated:
            doc = git('show', base + ':' + proof['document_path'])
            if hashlib.sha256(doc).hexdigest() != proof['generated_readme_sha256']:
                raise ValueError('Generated README differs from the measured file')
        paths = proof['cluster_source'][variant]['changed_paths']
        with TemporaryDirectory() as tmp:
            env = {**os.environ, 'GIT_INDEX_FILE': str(Path(tmp)/'index')}
            git('read-tree',base,environment=env)
            if paths:
                git('apply','--cached',*['--include='+p for p in paths],'-',stdin=patch,environment=env)
            tree = git('write-tree',environment=env).decode().strip()
        if tree != expected:
            raise ValueError(f'{name} differs from checked source tree {expected}')
        if variant == 'baseline':
            commit = base
        elif current:
            commit = current
        else:
            message = f'SedonaDB 0.5.0 study: {arm}\n\nUpstream source {proof["upstream_commit"]}\n'
            commit = git('commit-tree',tree,'-p',base,stdin=message.encode()).decode().strip()
        if (git('rev-parse',commit+'^{tree}').decode().strip() != tree
                or (current and current != commit)
                or (variant != 'baseline' and git('show','-s','--format=%P',commit).decode().strip() != base)):
            raise ValueError('Existing branch has a different source or parent: '+name)
        if current is None:
            new.append(f'create {ref} {commit}')
        rows.append({'condition':arm, 'git_branch':name, 'commit':commit, 'tree':tree,
                     'document':'Generated README' if generated else 'Original',
                     'source_variant':variant,'changed_source_paths':paths})
    if new:
        transaction='\n'.join(['start',*new,'prepare','commit',''])
        git('update-ref','--stdin',stdin=transaction.encode())
    for row in rows:
        if git('rev-parse','refs/heads/'+row['git_branch']).decode().strip()!=row['commit']:
            raise ValueError('Branch did not resolve to its prepared commit')
    return {'upstream_commit':proof['upstream_commit'], 'patch_sha256':hashlib.sha256(patch).hexdigest(),
            'source_tree_evidence_sha256':hashlib.sha256((HERE/'SOURCE_TREE_COMPARISON.json').read_bytes()).hexdigest(),
            'branches':rows}


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source_repository',type=Path)
    args=parser.parse_args()
    print(json.dumps(prepare(args.source_repository.resolve(strict=True)),indent=2))
