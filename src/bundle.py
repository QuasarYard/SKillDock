"""Read the versioned offline pack. No dependency on any build-machine profile."""
import base64
import json
import zlib
from hashlib import sha256
from functools import lru_cache
from catalog import BY_KEY, REPOS, CATALOG
from pack_data import DIGEST, PAYLOAD
import upstream


@lru_cache(maxsize=1)
def packed():
    raw = zlib.decompress(base64.b64decode(PAYLOAD, validate=True))
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("离线包校验失败")
    data = json.loads(raw)
    if data.keys() != REPOS.keys():
        raise ValueError("离线包仓库不完整")
    packed_skills = {}
    for repo, (sha, items) in data.items():
        if items.keys() != {s.key for s in CATALOG if s.repo == repo}:
            raise ValueError("离线包技能清单不完整")
        for key, source in items.items():
            for rel in source:
                upstream.validate_path(rel)
            files = {rel:base64.b64decode(value,validate=True) for rel, value in source.items()}
            packed_skills[key] = (sha, upstream.adapt(BY_KEY[key], files))
    return packed_skills
