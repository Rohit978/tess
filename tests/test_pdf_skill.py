import os
from tess_cli.skills.pdf_skill import PDFSkill


def test_pdf_run_handles_none_extras():
    skill = PDFSkill()
    res = skill.run("extract_text", None, extras=None)
    assert "Error" in res or "not found" in res


def test_pdf_none_source_guards():
    skill = PDFSkill()
    assert "Error" in skill.merge(None, "out.pdf")
    assert "Error" in skill.split(None, "1", "out.pdf")
    assert "Error" in skill.extract_text(None)
    assert "Error" in skill.replace_text(None, "a", "b", "out.pdf")


def test_pdf_create_and_extract_roundtrip(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    skill = PDFSkill()
    create_res = skill.handle_action({
        "action": "pdf_op",
        "sub_action": "create",
        "content": "Hello TESS PDF roundtrip!",
        "output_name": "sample.pdf",
    })
    assert "Successfully created PDF" in create_res
    pdf_path = os.path.join(str(tmp_path), "sample.pdf")
    assert os.path.exists(pdf_path)

    extracted = skill.handle_action({
        "action": "pdf_op",
        "sub_action": "extract_text",
        "source": pdf_path,
    })
    assert "Hello TESS PDF roundtrip!" in extracted
