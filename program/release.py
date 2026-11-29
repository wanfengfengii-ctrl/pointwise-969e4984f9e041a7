from common import Problem
from program.catalog import PublishedEdition, store_edition
from program.draft import load_draft
from program.proof import get_proof


def publish_edition(db, draft_id):
    draft = load_draft(db, draft_id)
    proof = get_proof(db, draft.draft_id)
    if proof is None:
        raise Problem('proof_required', draft_id=draft.draft_id)
    edition = PublishedEdition(
        edition_id=f'edition:{draft.draft_id}',
        draft_id=draft.draft_id,
        lecture=draft.lecture,
        chapters=proof.chapters,
    )
    return store_edition(db, edition)
