"""Frozen external benchmark. Fetch source text only, never import or execute it."""
import concurrent.futures as cf
import csv
import hashlib
import itertools
import json
import re
import sys
from collections import Counter
from pathlib import Path
import httpx

REPOS = {
    "walkccc/LeetCode":"9b85aa15e086d0b5dc1ead7184bca547942e6ff6",
    "neetcode-gh/leetcode":"62a83fb5de6a0bd67bc14d1554f5bbcb579243ce",
    "doocs/leetcode":"93c00af89a95735f373f51f12c86e0469c9cc255",
}

# Fixed before scoring. Keep missing files and parser abstentions visible.
TASKS = (17,19,23,36,39,46,48,54,56,72,76,79,98,102,127,131,138,146,200,207,208,212,215,295)
LANG = {"py":"python","java":"java","cpp":"cpp"}


def retrieve(repo):
    ref = REPOS[repo]
    with httpx.Client(timeout=60,transport=httpx.HTTPTransport(retries=2)) as client:
        tree = client.get(f"https://api.github.com/repos/{repo}/git/trees/{ref}?recursive=1")
        tree.raise_for_status()
        data = tree.json()
        assert not data["truncated"]
        paths = {}
        for node in data["tree"]:
            path = node["path"]
            pattern = {
                "walkccc/LeetCode":r"solutions/(\d+)\. [^/]+/\1\.(py|cpp|java)",
                "neetcode-gh/leetcode":r"(?:python|java|cpp)/(\d+)-[^/]+\.(py|cpp|java)",
                "doocs/leetcode":r"solution/[^/]+/(\d+)\.[^/]+/Solution\.(py|cpp|java)",
            }[repo]
            m = re.fullmatch(pattern,path)
            if m and int(m[1]) in TASKS:
                key = int(m[1]),LANG[m[2]]
                assert key not in paths
                paths[key] = path,node["sha"]
        out = {}
        for key,(path,sha) in sorted(paths.items()):
            url = f"https://raw.githubusercontent.com/{repo}/{ref}/{path}"
            for attempt in range(3):
                try:
                    r = client.get(url)
                    r.raise_for_status()
                    break
                except httpx.HTTPError:
                    if attempt==2:
                        raise
            body = r.content
            assert hashlib.sha1(f"blob {len(body)}\0".encode()+body).hexdigest()==sha
            out[key] = (body.decode("utf-8-sig"),path,sha)
        return out


def freeze():
    with cf.ThreadPoolExecutor(3) as pool:
        return dict(zip(REPOS,pool.map(retrieve,REPOS)))


if __name__=="__main__":
    corpus = freeze()
    print("Retrieved",[(r,len(files)) for r,files in corpus.items()],flush=True)
    from similarity_external_score import score
    score(corpus,TASKS,LANG,REPOS,Path(sys.argv[1]))
