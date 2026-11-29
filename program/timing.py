from dataclasses import dataclass

from common import Problem


@dataclass(frozen=True)
class ChapterSpan:
    name: str
    start: int
    end: int

    @property
    def beats(self):
        return self.end - self.start


def compute_spans(chapters):
    if not isinstance(chapters, list) or not chapters:
        raise Problem('invalid_chapters', reason='empty_table')
    seen = set()
    spans = []
    start = 0
    for index, chapter in enumerate(chapters):
        if not isinstance(chapter, dict) or set(chapter) != {'name', 'beats'}:
            raise Problem('invalid_chapters', reason='chapter_fields', index=index)
        name = chapter['name']
        beats = chapter['beats']
        if not isinstance(name, str) or not name.strip():
            raise Problem('invalid_chapters', reason='chapter_name', index=index)
        if name in seen:
            raise Problem('invalid_chapters', reason='duplicate_name', index=index)
        if type(beats) is not int or beats <= 0:
            raise Problem('invalid_chapters', reason='beats', index=index)
        end = start + beats
        spans.append(ChapterSpan(name, start, end))
        start = end
        seen.add(name)
    return tuple(spans)
