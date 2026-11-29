from hashlib import sha256

from common import Problem, decode_json, encode_json
from program.timing import ChapterSpan


def _check_samples(samples):
    if not isinstance(samples, list) or not samples:
        raise Problem('invalid_samples', reason='empty_or_invalid_window')
    for index, sample in enumerate(samples):
        if type(sample) is not int:
            raise Problem('invalid_samples', reason='sample_type', index=index)


def cut_samples(samples, span: ChapterSpan):
    _check_samples(samples)
    if len(samples) != span.beats:
        raise Problem('sample_count', expected=span.beats, actual=len(samples))
    return list(samples)


def encode_samples(samples):
    _check_samples(samples)
    return encode_json(samples)


def decode_samples(payload):
    samples = decode_json(payload)
    _check_samples(samples)
    return samples


def sample_digest(payload):
    return sha256(payload).hexdigest()
