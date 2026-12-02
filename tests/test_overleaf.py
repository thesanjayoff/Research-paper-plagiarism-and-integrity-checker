import zipfile

import pytest

from nermai.overleaf import MAX_ZIP_ENTRIES, OverleafProjectError, extract_overleaf_project, find_main_tex_file


def _make_zip(path, files: dict[str, str]):
    with zipfile.ZipFile(path, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return path


def test_extract_overleaf_project_finds_main_tex_and_resolves_includes(tmp_path):
    zip_path = _make_zip(tmp_path / "project.zip", {
        "main.tex": r"\documentclass{article}\begin{document}\input{sections/intro}\end{document}",
        "sections/intro.tex": "This is the introduction content, resolved from an included file.",
    })
    main = extract_overleaf_project(zip_path, tmp_path / "extracted")
    assert main.name == "main.tex"
    assert (main.parent / "sections" / "intro.tex").exists()


def test_find_main_tex_prefers_documentclass_when_no_main_tex(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "chapter1.tex").write_text("Just some notes, not the root file.", encoding="utf-8")
    (project / "paper.tex").write_text(r"\documentclass{article}\begin{document}Hi\end{document}", encoding="utf-8")
    main = find_main_tex_file(project)
    assert main.name == "paper.tex"


def test_find_main_tex_raises_when_no_tex_files(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "notes.txt").write_text("no tex here", encoding="utf-8")
    with pytest.raises(OverleafProjectError):
        find_main_tex_file(project)


def test_extract_rejects_path_traversal(tmp_path):
    zip_path = tmp_path / "evil.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("../../escape.tex", "malicious content")
    with pytest.raises(OverleafProjectError):
        extract_overleaf_project(zip_path, tmp_path / "extracted")


def test_extract_rejects_too_many_entries(tmp_path, monkeypatch):
    import nermai.overleaf as overleaf

    monkeypatch.setattr(overleaf, "MAX_ZIP_ENTRIES", 3)
    zip_path = tmp_path / "many.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for i in range(5):
            zf.writestr(f"file{i}.tex", "x")
    with pytest.raises(OverleafProjectError):
        overleaf.extract_overleaf_project(zip_path, tmp_path / "extracted")
