"""Check the file list and SHA-256 digests of the extracted reproduction package."""
from pathlib import Path
import hashlib
import json

ROOT=Path(__file__).resolve().parents[1]


def verify(root):
    manifest=json.loads((root/'SHA256.json').read_text(encoding='utf-8'))
    if not manifest:
        raise ValueError('Empty file list')
    for name,expected in manifest.items():
        file=root/name
        if (not file.resolve().is_relative_to(root.resolve()) or not file.is_file()
                or hashlib.sha256(file.read_bytes()).hexdigest()!=expected):
            raise ValueError('Missing or changed file: '+name)
    return len(manifest)


if __name__=='__main__':
    print('Verified',verify(ROOT),'packaged files')
