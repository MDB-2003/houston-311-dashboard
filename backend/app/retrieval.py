"""Small, deterministic lexical retrieval over local project documentation."""
import hashlib
import math
import re
from pathlib import Path
from .analytics import ROOT
from .models import Evidence

STOP = set('the a an is are was were what which how do does to of and or in on for should i when it this that with can be about me consider interpreting data project'.split())


def tokens(text):
    return set(re.findall(r'[a-z]+', text.lower())) - STOP


class DocumentIndex:
    def __init__(self, root=ROOT):
        self.chunks = []
        for relative in ['backend/docs/data-definitions.md', 'README.md']:
            text = (root / relative).read_text()
            for section in re.split(r'(?m)^## ', text)[1:]:
                title, _, body = section.partition('\n')
                if relative == 'README.md' and title not in ('Data provenance', 'Reliability policy', 'Exact selected-scope resolution median'):
                    continue
                # Paragraph boundaries preserve readable source excerpts.
                for excerpt in re.split(r'\n\s*\n', body.strip()):
                    if excerpt and not excerpt.startswith(('```', '###')):
                        self.chunks.append((relative, title, excerpt, tokens(title+' '+excerpt)))
        self.frequencies = {word: sum(word in c[3] for c in self.chunks) for c in self.chunks for word in c[3]}

    def search(self, question, limit=3):
        query = tokens(question)
        if query & {"limitations", "caveats", "careful"}:
            query |= {"closure", "duplicates", "observation", "limitations"}
        ranked = []
        for path, title, text, words in self.chunks:
            common = query & words
            score = sum(math.log(1 + len(self.chunks)/self.frequencies[word]) for word in common)
            score += 2 * len(query & tokens(title))
            if path == "backend/docs/data-definitions.md":
                score *= 1.5
            if common:
                ranked.append((score, path, title, text))
        ranked.sort(key=lambda x: (-x[0], x[1], x[2]))
        return [Evidence(kind='document', source=f'{path} · {title}',
                         detail=f'{text}\n[excerpt sha256: {hashlib.sha256(text.encode()).hexdigest()}]')
                for _, path, title, text in ranked[:limit]]
