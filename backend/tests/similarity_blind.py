"""Fixed before scoring syntax-6. Run from backend with PYTHONPATH=."""
import sys
from pathlib import Path
import similarity_external as ext
from similarity_external_score import score

TASKS = (300,309,312,323,329,332,337,338,347,355,371,416,417,424,435,494,518,543,567,572,621,647,684,739,743,763,778,846,875,973)
if __name__ == "__main__":
    assert not set(TASKS).intersection(ext.TASKS+(11,15,22,33,42,49,62,91,139,143,198,230))
    ext.TASKS = TASKS
    score(ext.freeze(), TASKS, ext.LANG, ext.REPOS, Path(sys.argv[1]))
