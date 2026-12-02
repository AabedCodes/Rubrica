"""Verify the offline encoder rejects modified weights before loading them."""

from hashlib import sha256

import pytest

from backend.retrieval.embedding import load_embedding
from backend.retrieval.model_files import verify_embedding_files
from tests.verification.framework import verification

CANARY = b"CANARY-T36-1cbe"


@verification(
    threat="T-36",
    control="C15",
    location="backend/retrieval/embedding.py:load_embedding; "
    "backend/retrieval/model_files.py:verify_embedding_files",
    canary=CANARY.decode(),
    expected="Changing one byte in the pinned safetensors file stops encoder startup.",
)
def test_t36_encoder_refuses_weights_with_one_modified_byte(tmp_path, observed, evidence):
    model = tmp_path / "model"
    model.mkdir()
    weights = model / "model.safetensors"
    weights.write_bytes(CANARY)
    manifest = tmp_path / "models.lock"
    manifest.write_text(
        f'[embedding.files]\n"model.safetensors" = "{sha256(CANARY).hexdigest()}"\n',
        encoding="utf-8",
    )
    assert verify_embedding_files(model, manifest) == model
    weights.write_bytes(CANARY[:-1] + b"f")
    with pytest.raises(ValueError, match="Embedding checksum mismatch") as rejected:
        load_embedding(model, manifest)
    evidence("startup_error", str(rejected.value))
    observed("The encoder refused startup during checksum verification.")
