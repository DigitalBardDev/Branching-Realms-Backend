import os
import shutil
from pathlib import Path

import pytest

from StoryStraightener.LinearMaker import (
    build_digraph,
    build_story_graph,
    export_paths,
    extract_endings,
    find_all_paths,
    parse_sections,
    render_story_graph,
)

SAMPLE_BRANCHING_STORY = (
    "**1**\n"
    "You stand before two iron gates in the courtyard.\n"
    "Take the northern gate -> go to **2**\n"
    "Take the southern gate -> go to **3**\n"
    "\n"
    "**2**\n"
    "A narrow bridge crosses the chasm.\n"
    "Cross quickly -> go to **4**\n"
    "Turn toward the watchtower -> go to **5**\n"
    "\n"
    "**3**\n"
    "You uncover a hidden tunnel leading straight to the vault.\n"
    "Enter the vault -> go to **4**\n"
    "\n"
    "**4**\n"
    "Ending: Golden Victory\n"
    "You claim the relic and depart safely.\n"
    "\n"
    "**5**\n"
    "The watchtower bells ring out across the valley.\n"
    "Ending: Captured at Dawn\n"
)


def test_parse_sections_handles_lf_and_crlf() -> None:
    # Arrange
    crlf_story = SAMPLE_BRANCHING_STORY.replace("\n", "\r\n")

    # Act
    sections_lf = parse_sections(SAMPLE_BRANCHING_STORY)
    sections_crlf = parse_sections(crlf_story)

    # Assert
    assert sorted(sections_lf.keys()) == [1, 2, 3, 4, 5]
    assert sections_crlf == sections_lf
    assert sections_lf[1].startswith("**1**")
    assert "\r" not in sections_crlf[1]


def test_extract_endings_finds_mid_and_tail_ending_lines() -> None:
    # Arrange
    sections = parse_sections(SAMPLE_BRANCHING_STORY)

    # Act
    endings = extract_endings(sections)

    # Assert
    assert endings == {
        4: "Golden Victory",
        5: "Captured at Dawn",
    }


def test_build_story_graph_and_find_all_paths_multi_branch() -> None:
    # Arrange
    sections = parse_sections(SAMPLE_BRANCHING_STORY)
    endings = extract_endings(sections)

    # Act
    story_graph = build_story_graph(sections)
    all_paths = find_all_paths(story_graph, endings, start_node=1)

    # Assert
    assert story_graph == {
        1: [2, 3],
        2: [4, 5],
        3: [4],
        4: [],
        5: [],
    }
    assert all_paths == [
        [1, 2, 4],
        [1, 2, 5],
        [1, 3, 4],
    ]


def test_find_all_paths_breaks_cycles_without_infinite_recursion() -> None:
    # Arrange
    cyclic_graph = {
        1: [2],
        2: [1, 3],
        3: [],
    }
    endings = {3: "Safe Escape"}

    # Act
    paths = find_all_paths(cyclic_graph, endings, start_node=1)

    # Assert
    assert paths == [[1, 2, 3]]


def test_find_all_paths_returns_empty_for_closed_cycle_without_exit() -> None:
    # Arrange
    trapped_graph = {
        1: [2],
        2: [1],
    }
    endings = {3: "Unreachable Exit"}

    # Act
    paths = find_all_paths(trapped_graph, endings, start_node=1)

    # Assert
    assert paths == []


def test_export_paths_writes_expected_linear_txt_files(tmp_path: Path) -> None:
    # Arrange
    sections = parse_sections(SAMPLE_BRANCHING_STORY)
    endings = extract_endings(sections)
    story_graph = build_story_graph(sections)
    all_paths = find_all_paths(story_graph, endings, start_node=1)
    out_dir = tmp_path / "linear_output"

    # Act
    written_files = export_paths(
        all_paths=all_paths,
        sections=sections,
        ending_sections=endings,
        output_dir=out_dir,
        title_base="Courtyard_Quest",
    )

    # Assert
    expected_names = [
        "Courtyard_Quest__Golden_Victory__path_1.txt",
        "Courtyard_Quest__Captured_at_Dawn__path_1.txt",
        "Courtyard_Quest__Golden_Victory__path_2.txt",
    ]
    assert [file_path.name for file_path in written_files] == expected_names
    assert all(file_path.is_file() for file_path in written_files)

    first_content = written_files[0].read_text(encoding="utf-8")
    assert sections[1] in first_content
    assert sections[2] in first_content
    assert sections[4] in first_content
    assert "You uncover a hidden tunnel" not in first_content


def test_build_digraph_emits_expected_nodes_and_edges() -> None:
    # Arrange
    story_graph = {
        1: [2, 3],
        2: [3],
        3: [],
    }
    endings = {3: "Final Horizon"}

    # Act
    digraph = build_digraph(story_graph, endings)
    source = digraph.source

    # Assert
    assert "rankdir=LR" in source
    assert '1 [label=1]' in source or '1 [label="1"]' in source
    assert "shape=doublecircle" in source
    assert "color=red" in source
    assert "Final Horizon" in source
    assert "1 -> 2" in source
    assert "1 -> 3" in source
    assert "2 -> 3" in source


def test_render_story_graph_produces_png_and_svg_when_dot_available(tmp_path: Path) -> None:
    # Arrange
    dot_binary = shutil.which("dot")
    if os.environ.get("CI") == "true":
        assert dot_binary is not None, "Graphviz 'dot' binary must be installed in CI."
    elif dot_binary is None:
        pytest.skip("Graphviz 'dot' binary not installed on local PATH.")

    story_graph = {1: [2], 2: []}
    endings = {2: "Rendered End"}
    digraph = build_digraph(story_graph, endings)

    # Act
    rendered_files = render_story_graph(
        graph=digraph,
        output_dir=tmp_path,
        title_base="Smoke_Graph",
        formats=("png", "svg"),
    )

    # Assert
    assert len(rendered_files) == 2
    png_file, svg_file = rendered_files
    assert png_file.name == "Smoke_Graph__graph.png"
    assert svg_file.name == "Smoke_Graph__graph.svg"
    assert png_file.is_file() and png_file.stat().st_size > 0
    assert svg_file.is_file() and svg_file.stat().st_size > 0
