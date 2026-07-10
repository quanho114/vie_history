"""Unit tests for Wikipedia fragment section extraction."""

from app.services.ingestion.extractor import ContentExtractor


def test_extract_wikipedia_fragment_section_with_subsections() -> None:
    html = """
    <html><body>
      <h2 id="Thời_kỳ_tiền_sử">Thời kỳ tiền sử</h2>
      <p>Nội dung tiền sử.</p>
      <h2 id="Thời_kỳ_Bắc_thuộc_(179_TCN–939_SCN)">Thời kỳ Bắc thuộc (179 TCN–939 SCN)</h2>
      <p>Nội dung Bắc thuộc chính.</p>
      <h3 id="Nhà_Triệu">Nhà Triệu</h3>
      <p>Nội dung Nhà Triệu.</p>
      <h3 id="Bắc_thuộc_lần_1">Bắc thuộc lần 1</h3>
      <p>Nội dung Bắc thuộc lần 1.</p>
      <h2 id="Thời_kỳ_quân_chủ">Thời kỳ quân chủ</h2>
      <p>Nội dung quân chủ.</p>
    </body></html>
    """
    extractor = ContentExtractor()

    section = extractor._extract_wikipedia_section_html(
        html,
        "Thời_kỳ_Bắc_thuộc_(179_TCN–939_SCN)",
    )

    assert section is not None
    assert section["title"] == "Thời kỳ Bắc thuộc (179 TCN–939 SCN)"
    assert "Nội dung Bắc thuộc chính" in section["html"]
    assert "Nội dung Nhà Triệu" in section["html"]
    assert "Nội dung Bắc thuộc lần 1" in section["html"]
    assert "Nội dung tiền sử" not in section["html"]
    assert "Nội dung quân chủ" not in section["html"]
