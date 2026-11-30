import os
import re
import threading
from pathlib import Path

from graphviz import Digraph

# GUI setup
status_label = None  # Global variable to update status later


def update_status(msg: str) -> None:
    if status_label:
        status_label.config(text=msg)


def parse_sections(story_text: str) -> dict[int, str]:
    normalized = story_text.replace("\r\n", "\n").replace("\r", "\n")
    section_pattern = re.compile(r"^\*\*(\d+)\*\*[ \t]*$", re.MULTILINE)
    section_starts = [(m.start(), m.end(), int(m.group(1))) for m in section_pattern.finditer(normalized)]
    section_starts.append((len(normalized), len(normalized), -1))

    sections: dict[int, str] = {}
    for i in range(len(section_starts) - 1):
        start_pos = section_starts[i][0]
        end_pos = section_starts[i + 1][0]
        section_num = section_starts[i][2]
        section_text = normalized[start_pos:end_pos].strip()
        sections[section_num] = section_text

    return sections


def extract_endings(sections: dict[int, str]) -> dict[int, str]:
    ending_pattern = re.compile(r"^Ending:\s+(.+?)\s*$", re.IGNORECASE | re.MULTILINE)
    ending_sections: dict[int, str] = {}
    for sec_num, text in sections.items():
        match = ending_pattern.search(text)
        if match:
            ending_sections[sec_num] = match.group(1).strip()
    return ending_sections


def build_story_graph(sections: dict[int, str]) -> dict[int, list[int]]:
    choice_pattern = re.compile(r"go to \*\*(\d+)\*\*", re.IGNORECASE)
    story_graph: dict[int, list[int]] = {}
    for sec_num, text in sections.items():
        choices = choice_pattern.findall(text)
        story_graph[sec_num] = [int(choice) for choice in choices] if choices else []
    return story_graph


def find_all_paths(
    story_graph: dict[int, list[int]],
    ending_sections: dict[int, str],
    start_node: int = 1,
) -> list[list[int]]:
    all_paths: list[list[int]] = []

    if start_node not in story_graph and start_node not in ending_sections:
        return all_paths

    def dfs(path: list[int]) -> None:
        current = path[-1]
        if current in ending_sections:
            all_paths.append(list(path))
            return
        for next_sec in story_graph.get(current, []):
            if next_sec not in path:
                dfs([*path, next_sec])

    dfs([start_node])
    return all_paths


def export_paths(
    all_paths: list[list[int]],
    sections: dict[int, str],
    ending_sections: dict[int, str],
    output_dir: str | os.PathLike[str],
    title_base: str,
) -> list[Path]:
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    ending_counts: dict[int, int] = {}  # Track number of paths per ending
    written_files: list[Path] = []

    for path in all_paths:
        end_section = path[-1]
        end_name = ending_sections.get(end_section, f"Unknown_{end_section}")
        safe_name = re.sub(r"[^\w\-]", "_", end_name)

        # Count how many times this ending has occurred
        count = ending_counts.get(end_section, 0) + 1
        ending_counts[end_section] = count

        filename = f"{title_base}__{safe_name}__path_{count}.txt"
        output_path = out_path / filename
        with open(output_path, "w", encoding="utf-8") as f:
            for sec in path:
                f.write(sections[sec].strip() + "\n\n")
        written_files.append(output_path)

    return written_files


def build_digraph(
    story_graph: dict[int, list[int]],
    ending_sections: dict[int, str],
) -> Digraph:
    graph = Digraph(comment="CYOA Story Graph")
    graph.attr(rankdir="LR", size="8,5", dpi="900")

    # Add nodes
    for sec in story_graph:
        if sec in ending_sections:
            graph.node(str(sec), f"{sec}\n[{ending_sections[sec]}]", shape="doublecircle", color="red")
        else:
            graph.node(str(sec), str(sec))

    # Add edges
    for src, targets in story_graph.items():
        for dst in targets:
            graph.edge(str(src), str(dst))

    return graph


def render_story_graph(
    graph: Digraph,
    output_dir: str | os.PathLike[str],
    title_base: str,
    formats: tuple[str, ...] = ("png", "svg"),
) -> list[Path]:
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    graph_path = out_path / f"{title_base}__graph"
    rendered_files: list[Path] = []

    for fmt in formats:
        graph.format = fmt
        rendered = graph.render(str(graph_path), cleanup=True)
        rendered_files.append(Path(rendered))

    return rendered_files


def process_file_with_ui() -> None:
    from tkinter import filedialog, messagebox

    update_status("Waiting for file selection...")

    # Open file dialog
    file_path = filedialog.askopenfilename(
        title="Select a Choose-Your-Own-Adventure Text File",
        filetypes=[("Text files", "*.txt")],
    )

    if not file_path:
        update_status("No file selected.")
        return

    try:
        update_status("Reading story file...")
        with open(file_path, encoding="utf-8") as f:
            story_text = f.read()

        update_status("Parsing sections...")
        sections = parse_sections(story_text)

        update_status("Identifying endings...")
        ending_sections = extract_endings(sections)

        update_status("Building choice graph...")
        story_graph = build_story_graph(sections)

        update_status("Finding all story paths...")
        all_paths = find_all_paths(story_graph, ending_sections, start_node=1)

        update_status("Writing output files...")
        source_path = Path(file_path)
        title_base = source_path.stem.replace(" ", "_")
        output_dir = source_path.parent / "cyoa_paths" / title_base

        export_paths(all_paths, sections, ending_sections, output_dir, title_base)

        update_status("Generating story graph image...")
        graph = build_digraph(story_graph, ending_sections)
        render_story_graph(graph, output_dir, title_base)

        update_status("Done! Files and graph saved.")
        messagebox.showinfo("Done!", f"Paths saved in folder:\n{output_dir}")
    except Exception as exc:
        update_status("Error during processing.")
        messagebox.showerror("Error", f"Processing failed: {exc}")


def build_ui() -> None:
    from tkinter import Button, Label, Tk

    global status_label

    root = Tk()
    root.title("CYOA Story Path Splitter")
    root.geometry("400x250")

    Label(root, text="Choose Your Own Adventure\nStory Path Linearizer", font=("Arial", 14), pady=10).pack()

    Button(
        root,
        text="Select and Process Story File",
        command=lambda: threading.Thread(target=process_file_with_ui, daemon=True).start(),
        padx=10,
        pady=10,
    ).pack()

    status_label = Label(root, text="", font=("Arial", 10), fg="blue")
    status_label.pack(pady=10)

    root.mainloop()


if __name__ == "__main__":
    build_ui()
