"""Content catalog for the development data seeder.

Holds the three things the seeder needs to invent believable content:

* ``load_personas`` reads the bundled ``personas.json`` roster.
* ``build_workflow`` turns a named recipe into an importable ``.ga`` document.
* ``dataset_content`` renders the small sample files uploaded into histories.

Workflow recipes are built exclusively from tools shipped in Galaxy's default
``tool_conf.xml.sample`` so an out-of-the-box development instance imports them
without a single "tool is not installed" warning. The names are bioinformatics
flavoured, the tools underneath are the generic text manipulation ones.
"""

import json
import os
from typing import (
    Any,
    TypedDict,
)

HERE = os.path.dirname(os.path.abspath(__file__))
PERSONAS_PATH = os.path.join(HERE, "personas.json")

# Every tool used by a recipe below, so callers can check availability up front.
TOOL_OUTPUT_NAMES = {
    "Filter1": "out_file1",
    "sort1": "out_file1",
    "Grep1": "out_file1",
    "Cut1": "out_file1",
    "cat1": "out_file1",
    "addValue": "out_file1",
    "random_lines1": "out_file1",
    "Remove beginning1": "out_file1",
    "wc_gnu": "out_file1",
}


class RecipeNode(TypedDict, total=False):
    type: str
    label: str
    tool_id: str
    state: dict[str, Any]
    connections: dict[str, int]
    annotation: str


# Each recipe is a flat list of nodes; ``connections`` maps a tool input name to
# the index of an earlier node in the same list.
RECIPES: dict[str, list[RecipeNode]] = {
    "quality_filter_and_rank": [
        {"type": "input", "label": "Variant table"},
        {
            "type": "tool",
            "tool_id": "Filter1",
            "state": {"cond": "c6>=30.0", "header_lines": "1"},
            "connections": {"input": 0},
            "annotation": "Drop calls below the QUAL 30 threshold.",
        },
        {
            "type": "tool",
            "tool_id": "sort1",
            "state": {"column": "6", "style": "num", "order": "DESC", "header_lines": "1"},
            "connections": {"input": 1},
            "annotation": "Rank the survivors by quality.",
        },
    ],
    "select_and_slim": [
        {"type": "input", "label": "Annotated features"},
        {
            "type": "tool",
            "tool_id": "Grep1",
            "state": {"pattern": "protein_coding", "invert": "false"},
            "connections": {"input": 0},
            "annotation": "Keep protein coding features only.",
        },
        {
            "type": "tool",
            "tool_id": "Cut1",
            "state": {"columnList": "c1,c2,c3,c4", "delimiter": "T"},
            "connections": {"input": 1},
            "annotation": "Reduce to the columns downstream steps need.",
        },
    ],
    "merge_and_label_replicates": [
        {"type": "input", "label": "Replicate 1 counts"},
        {"type": "input", "label": "Replicate 2 counts"},
        {
            "type": "tool",
            "tool_id": "cat1",
            "state": {},
            "connections": {"input1": 0, "queries_0|input2": 1},
            "annotation": "Concatenate both replicates into one table.",
        },
        {
            "type": "tool",
            "tool_id": "addValue",
            "state": {"exp": "merged", "iterate": "no"},
            "connections": {"input": 2},
            "annotation": "Tag every row with its batch label.",
        },
        {
            "type": "tool",
            "tool_id": "sort1",
            "state": {"column": "1", "style": "alpha", "order": "ASC", "header_lines": "0"},
            "connections": {"input": 3},
        },
    ],
    "subsample_for_smoke_test": [
        {"type": "input", "label": "Full OTU table"},
        {
            "type": "tool",
            "tool_id": "random_lines1",
            "state": {"num_lines": "50"},
            "connections": {"input": 0},
            "annotation": "Take a small random slice so the pipeline runs in seconds.",
        },
        {
            "type": "tool",
            "tool_id": "Cut1",
            "state": {"columnList": "c1,c2", "delimiter": "T"},
            "connections": {"input": 1},
        },
    ],
    "summarise_read_counts": [
        {"type": "input", "label": "Read table"},
        {
            "type": "tool",
            "tool_id": "Remove beginning1",
            "state": {"num_lines": "1"},
            "connections": {"input": 0},
            "annotation": "Strip the header before counting.",
        },
        {
            "type": "tool",
            "tool_id": "wc_gnu",
            "state": {"options": ["lines"], "include_header": "false"},
            "connections": {"input1": 1},
        },
    ],
}


def recipe_tool_ids(recipe_name: str) -> set[str]:
    """Tool ids a recipe needs, for availability checks before importing."""
    return {node["tool_id"] for node in RECIPES[recipe_name] if node["type"] == "tool"}


def build_workflow(
    name: str,
    recipe_name: str,
    annotation: str = "",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Render a recipe as a Galaxy ``.ga`` workflow document."""
    if recipe_name not in RECIPES:
        raise KeyError(f"Unknown workflow recipe: {recipe_name}")
    steps: dict[str, Any] = {}
    for index, node in enumerate(RECIPES[recipe_name]):
        position = {"left": 20 + index * 240, "top": 200 + (index % 2) * 120}
        if node["type"] == "input":
            label = node["label"]
            steps[str(index)] = {
                "id": index,
                "type": "data_input",
                "name": "Input dataset",
                "label": label,
                "annotation": node.get("annotation", ""),
                "tool_id": None,
                "tool_state": json.dumps({"optional": False, "tag": None}),
                "inputs": [{"name": label, "description": ""}],
                "input_connections": {},
                "outputs": [],
                "position": position,
                "workflow_outputs": [],
            }
            continue
        tool_id = node["tool_id"]
        input_connections = {
            input_name: {"id": source, "output_name": _output_name_of(RECIPES[recipe_name][source])}
            for input_name, source in node.get("connections", {}).items()
        }
        steps[str(index)] = {
            "id": index,
            "type": "tool",
            "name": tool_id,
            "label": None,
            "annotation": node.get("annotation", ""),
            "tool_id": tool_id,
            "tool_state": json.dumps(node.get("state", {})),
            "inputs": [],
            "outputs": [{"name": TOOL_OUTPUT_NAMES[tool_id], "type": "input"}],
            "input_connections": input_connections,
            "position": position,
            "workflow_outputs": [],
            "post_job_actions": {},
        }
    last_index = len(RECIPES[recipe_name]) - 1
    last_step = RECIPES[recipe_name][last_index]
    if last_step["type"] == "tool":
        output_name = TOOL_OUTPUT_NAMES[last_step["tool_id"]]
        steps[str(last_index)]["workflow_outputs"] = [{"output_name": output_name, "label": "result"}]
    return {
        "a_galaxy_workflow": "true",
        "format-version": "0.1",
        "name": name,
        "annotation": annotation,
        "tags": tags or [],
        "steps": steps,
    }


def _output_name_of(node: RecipeNode) -> str:
    if node["type"] == "input":
        return "output"
    return TOOL_OUTPUT_NAMES[node["tool_id"]]


# --- sample dataset contents -------------------------------------------------

_CHROMS = ["chr1", "chr2", "chr7", "chrX"]
_GENES = ["BRCA1", "TP53", "EGFR", "MYC", "PTEN", "KRAS", "ALK", "RB1"]
_TAXA = ["Bacteroides", "Prevotella", "Faecalibacterium", "Akkermansia", "Roseburia"]


def _variant_table(rows: int) -> str:
    lines = ["#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER"]
    for i in range(rows):
        chrom = _CHROMS[i % len(_CHROMS)]
        qual = 12.0 + (i * 7 % 60)
        lines.append(f"{chrom}\t{100000 + i * 137}\trs{900000 + i}\tA\tG\t{qual:.1f}\tPASS")
    return "\n".join(lines) + "\n"


def _count_table(rows: int) -> str:
    lines = ["gene_id\tcontrol_1\tcontrol_2\ttreated_1\ttreated_2"]
    for i in range(rows):
        gene = _GENES[i % len(_GENES)] + f".{i // len(_GENES) + 1}"
        base = 50 + i * 13 % 400
        lines.append(f"{gene}\t{base}\t{base + 7}\t{base * 2}\t{base * 2 + 11}")
    return "\n".join(lines) + "\n"


def _otu_table(rows: int) -> str:
    lines = ["otu_id\tgenus\tsample_a\tsample_b\tsample_c"]
    for i in range(rows):
        lines.append(f"OTU{i + 1:04d}\t{_TAXA[i % len(_TAXA)]}\t{i * 3 % 97}\t{i * 5 % 89}\t{i * 7 % 71}")
    return "\n".join(lines) + "\n"


def _bed_regions(rows: int) -> str:
    lines = []
    for i in range(rows):
        chrom = _CHROMS[i % len(_CHROMS)]
        start = 1000 + i * 950
        lines.append(f"{chrom}\t{start}\t{start + 480}\tregion_{i + 1}\t{i % 1000}\t+")
    return "\n".join(lines) + "\n"


def _fasta_contigs(rows: int) -> str:
    blocks = []
    for i in range(rows):
        seq = "ACGT" * 15
        blocks.append(f">contig_{i + 1} length=60 cov={10 + i}\n{seq}")
    return "\n".join(blocks) + "\n"


def _feature_table(rows: int) -> str:
    lines = ["seqid\tstart\tend\tfeature\tbiotype"]
    biotypes = ["protein_coding", "lncRNA", "pseudogene", "protein_coding"]
    for i in range(rows):
        start = 5000 + i * 1200
        lines.append(
            f"{_CHROMS[i % len(_CHROMS)]}\t{start}\t{start + 900}\t{_GENES[i % len(_GENES)]}\t{biotypes[i % len(biotypes)]}"
        )
    return "\n".join(lines) + "\n"


SAMPLES = {
    "variants": _variant_table,
    "counts": _count_table,
    "otu": _otu_table,
    "regions": _bed_regions,
    "contigs": _fasta_contigs,
    "features": _feature_table,
}


def dataset_content(sample: str, rows: int = 40) -> str:
    """Render one of the named sample files."""
    if sample not in SAMPLES:
        raise KeyError(f"Unknown sample dataset: {sample}")
    return SAMPLES[sample](rows)


def load_personas(path: str = PERSONAS_PATH) -> list[dict[str, Any]]:
    """Read the bundled persona roster."""
    with open(path) as handle:
        return json.load(handle)["personas"]
