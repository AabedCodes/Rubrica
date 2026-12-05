"""An image-only PDF cannot reach material embedding."""

from unittest.mock import Mock
from uuid import uuid4

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

from backend.ingestion.index_material import index_material
from backend.ingestion.parser import parse_file
from tests.verification.framework import verification


@verification(
    threat="T-29",
    control="C10",
    location="backend/ingestion/parser.py:parse_file; "
    "backend/ingestion/index_material.py:index_material",
    canary="input: a synthetic PDF page with one raster image and no text operators",
    expected="The parser rejects the image-only PDF before the embedder is called.",
)
def test_t29_image_only_pdf_is_rejected_before_embedding(tmp_path, observed, evidence):
    path = tmp_path / "image_only.pdf"
    writer = PdfWriter()
    page = writer.add_blank_page(width=100, height=100)
    image = DecodedStreamObject()
    image.set_data(bytes([255, 255, 255]))
    for key, value in {
        "/Type": NameObject("/XObject"),
        "/Subtype": NameObject("/Image"),
        "/Width": NumberObject(1),
        "/Height": NumberObject(1),
        "/ColorSpace": NameObject("/DeviceRGB"),
        "/BitsPerComponent": NumberObject(8),
    }.items():
        image[NameObject(key)] = value
    xobjects = DictionaryObject({NameObject("/Im0"): writer._add_object(image)})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): xobjects})
    stream = DecodedStreamObject()
    stream.set_data(b"q 100 0 0 100 0 0 cm /Im0 Do Q")
    page[NameObject("/Contents")] = writer._add_object(stream)
    writer.write(path)
    assert "/Im0" in PdfReader(path).pages[0]["/Resources"]["/XObject"]

    result = parse_file(path)
    embed = Mock()
    with pytest.raises(ValueError, match="Parser did not produce usable material"):
        index_material(
            material_id=uuid4(),
            course_id=uuid4(),
            source=path.read_bytes(),
            result=result,
            embed=embed,
        )
    evidence("parser_error", result.get("error"))
    evidence("embedding_calls", embed.call_count)
    observed(
        f"Parser returned {result.get('error')}; embedding was called {embed.call_count} times."
    )
    assert result == {"error": "scanned_document", "pages": 1, "has_text_layer": False}
    embed.assert_not_called()
