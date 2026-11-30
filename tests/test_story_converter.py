import json
import re
from pathlib import Path

import pytest

from StoryConverter import Story_Converter as sc

SAMPLE_MANUSCRIPT = (
    "+++Shadow Keep+++\n"
    "<++DESCRIPTION++>\n"
    "A brief descent into the forgotten keep.\n"
    "---\n"
    "++1++\n"
    "You stand before the rusted portcullis as cold wind howls.\n"
    "* Push open the gate: go to ++2++\n"
    "* Climb the ivy wall: go to ++3++\n"
    "---\n"
    "++2++\n"
    "The gate groans open into a torchlit hall.\n"
    "* Continue to the vault: go to ++3++\n"
    "---\n"
    "++3++\n"
    "You reach the inner sanctum and claim the ancient seal.\n"
)


def test_parse_story_txt_supports_lf_and_crlf(tmp_path: Path) -> None:
    # Arrange
    lf_file = tmp_path / "story_lf.txt"
    crlf_file = tmp_path / "story_crlf.txt"
    lf_file.write_bytes(SAMPLE_MANUSCRIPT.encode("utf-8"))
    crlf_file.write_bytes(SAMPLE_MANUSCRIPT.replace("\n", "\r\n").encode("utf-8"))

    # Act
    data_lf, title_lf, raw_lf, counts_lf = sc.parse_story_txt(lf_file)
    data_crlf, title_crlf, raw_crlf, counts_crlf = sc.parse_story_txt(crlf_file)

    # Assert
    assert title_lf == "Shadow Keep"
    assert data_lf["description"] == "A brief descent into the forgotten keep."
    assert len(data_lf["sections"]) == 3
    assert data_lf["sections"][0]["choices"] == [
        {"text": "Push open the gate", "nextSectionId": "2"},
        {"text": "Climb the ivy wall", "nextSectionId": "3"},
    ]
    assert data_crlf == data_lf
    assert title_crlf == title_lf
    assert counts_crlf == counts_lf
    assert "\r" not in raw_lf
    assert "\r" not in raw_crlf


def test_convert_and_save_json_happy_path(tmp_path: Path) -> None:
    # Arrange
    input_file = tmp_path / "shadow_keep.txt"
    output_file = tmp_path / "shadow_keep.json"
    used_ids_file = tmp_path / "used_section_ids.txt"
    log_file = tmp_path / "validation.log"
    input_file.write_text(SAMPLE_MANUSCRIPT, encoding="utf-8")

    # Act
    issues = sc.convert_and_save_json(
        input_path=input_file,
        output_path=output_file,
        used_ids_path=used_ids_file,
        log_path=log_file,
    )

    # Assert
    assert issues == []
    assert output_file.is_file()
    payload = json.loads(output_file.read_text(encoding="utf-8"))
    assert payload["title"] == "Shadow Keep"
    assert payload["description"] == "A brief descent into the forgotten keep."
    assert len(payload["sections"]) == 3

    section_ids = [section["id"] for section in payload["sections"]]
    assert all(re.fullmatch(r"\d{3}-[A-Z0-9]{4}", sid) for sid in section_ids)

    id_by_prefix = {sid.split("-")[0]: sid for sid in section_ids}
    first_choices = payload["sections"][0]["choices"]
    assert first_choices[0]["nextSectionId"] == id_by_prefix["002"]
    assert first_choices[1]["nextSectionId"] == id_by_prefix["003"]

    analysis_file = tmp_path / "Shadow_Keep_analysis.txt"
    assert analysis_file.is_file()
    assert "Story Analysis - Shadow Keep" in analysis_file.read_text(encoding="utf-8")
    assert log_file.is_file()
    assert "Validation passed with no issues." in log_file.read_text(encoding="utf-8")

    _, _, _, txt_word_counts = sc.parse_story_txt(input_file)
    revalidated = sc.validate_story_json(payload, txt_word_counts, output_file, log_path=None)
    assert revalidated == []


def test_id_collision_avoidance_and_single_write_deduplication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    input_file = tmp_path / "story.txt"
    output_file = tmp_path / "story.json"
    used_ids_file = tmp_path / "used_section_ids.txt"
    log_file = tmp_path / "validation.log"
    input_file.write_text(SAMPLE_MANUSCRIPT, encoding="utf-8")

    preexisting_ids = ["001-AAAA", "002-BBBB", "003-CCCC"]
    used_ids_file.write_text("\n".join(preexisting_ids) + "\n", encoding="utf-8")

    # Force a collision on the very first draw for section 001, then return fresh suffixes
    suffix_draws = iter(
        [
            list("AAAA"),  # Collides with preexisting 001-AAAA
            list("WXYZ"),  # Fresh for 001
            list("MNPQ"),  # Fresh for 002
            list("RSTV"),  # Fresh for 003
        ]
    )
    monkeypatch.setattr(sc.random, "choices", lambda charset, k: next(suffix_draws))

    # Act
    issues = sc.convert_and_save_json(
        input_path=input_file,
        output_path=output_file,
        used_ids_path=used_ids_file,
        log_path=log_file,
    )

    # Assert
    assert issues == []
    payload = json.loads(output_file.read_text(encoding="utf-8"))
    generated_ids = [section["id"] for section in payload["sections"]]
    assert generated_ids == ["001-WXYZ", "002-MNPQ", "003-RSTV"]
    assert set(generated_ids).isdisjoint(preexisting_ids)

    persisted_lines = [line.strip() for line in used_ids_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(persisted_lines) == len(preexisting_ids) + len(generated_ids)
    assert len(persisted_lines) == len(set(persisted_lines))
    for new_id in generated_ids:
        assert persisted_lines.count(new_id) == 1


def test_validate_story_json_flags_broken_link(tmp_path: Path) -> None:
    # Arrange
    payload = {
        "title": "Broken Link",
        "description": "",
        "sections": [
            {
                "id": "001-ABCD",
                "text": "Start of story.",
                "choices": [{"text": "Jump nowhere", "nextSectionId": "999-XXXX"}],
            }
        ],
    }
    txt_word_counts = {"001": 3}

    # Act
    issues = sc.validate_story_json(payload, txt_word_counts, tmp_path / "out.json", log_path=None)

    # Assert
    assert any("unknown section ID: 999-XXXX" in issue for issue in issues)


def test_validate_story_json_flags_unreachable_section(tmp_path: Path) -> None:
    # Arrange
    payload = {
        "title": "Orphaned Node",
        "description": "",
        "sections": [
            {
                "id": "001-ABCD",
                "text": "Opening room.",
                "choices": [{"text": "Enter hall", "nextSectionId": "002-EFGH"}],
            },
            {
                "id": "002-EFGH",
                "text": "Final hall.",
                "choices": [],
            },
            {
                "id": "003-IJKL",
                "text": "Secret unreachable passage.",
                "choices": [],
            },
        ],
    }
    txt_word_counts = {"001": 2, "002": 2, "003": 3}

    # Act
    issues = sc.validate_story_json(payload, txt_word_counts, tmp_path / "out.json", log_path=None)

    # Assert
    assert any("Unreachable sections: 003" in issue for issue in issues)


def test_validate_story_json_flags_word_count_drift(tmp_path: Path) -> None:
    # Arrange
    payload = {
        "title": "Drift Story",
        "description": "",
        "sections": [
            {
                "id": "001-ABCD",
                "text": "Only three words.",
                "choices": [],
            }
        ],
    }
    txt_word_counts = {"001": 10}

    # Act
    issues = sc.validate_story_json(payload, txt_word_counts, tmp_path / "out.json", log_path=None)

    # Assert
    assert any("Word count mismatch in section 001: TXT=10, JSON=3" in issue for issue in issues)


def test_validate_story_json_flags_empty_choice_text_or_target(tmp_path: Path) -> None:
    # Arrange
    payload = {
        "title": "Malformed Choices",
        "description": "",
        "sections": [
            {
                "id": "001-ABCD",
                "text": "A fork in the road.",
                "choices": [
                    {"text": "", "nextSectionId": "002-EFGH"},
                    {"text": "Missing destination", "nextSectionId": ""},
                ],
            },
            {
                "id": "002-EFGH",
                "text": "The road ends.",
                "choices": [],
            },
        ],
    }
    txt_word_counts = {"001": 5, "002": 3}
    log_file = tmp_path / "unused.log"

    # Act
    issues = sc.validate_story_json(payload, txt_word_counts, tmp_path / "out.json", log_path=None)

    # Assert
    empty_choice_issues = [issue for issue in issues if "Empty choice text or target" in issue]
    assert len(empty_choice_issues) == 2
    assert not log_file.exists()


def test_analyze_text_reports_readability_profanity_and_wordnet_synonyms(tmp_path: Path) -> None:
    # Arrange
    # "cower" and "apprehension" are WordNet synonyms of EMOTION_TAGS["fear"], not literal seed words
    assert "cower" not in sc.EMOTION_TAGS["fear"]
    assert "apprehension" not in sc.EMOTION_TAGS["fear"]
    sample_text = (
        "**1**\n"
        "Damn, the cavern grows dark and travelers cower in quiet apprehension.\n"
        "A cold blade glints beside the tomb.\n"
    )

    # Act
    analysis_path = sc.analyze_text(sample_text, "Dark Cavern", tmp_path)

    # Assert
    assert analysis_path == tmp_path / "Dark_Cavern_analysis.txt"
    assert analysis_path.is_file()
    report = analysis_path.read_text(encoding="utf-8")
    assert re.search(r"Flesch Reading Ease:\s*-?\d+\.\d+", report)
    assert re.search(r"Flesch-Kincaid Grade Level:\s*-?\d+\.\d+", report)
    assert "Estimated Age:" in report
    assert "Profanity Detected: Yes" in report
    assert re.search(r"-\s+fear:\s+[1-9]\d*\s+matches", report)
    assert re.search(r"-\s+death:\s+[1-9]\d*\s+matches", report)


def test_ensure_nltk_ready_raises_clear_lookup_error_when_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    def _raise_lookup(_text: str) -> list[str]:
        raise LookupError("punkt_tab missing")

    monkeypatch.setattr(sc, "sent_tokenize", _raise_lookup)

    # Act & Assert
    with pytest.raises(LookupError, match="punkt"):
        sc.ensure_nltk_ready()
