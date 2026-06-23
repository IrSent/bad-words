#!/usr/bin/env python3
"""Fetch bad-word dictionaries, build Aho-Corasick binary, save to SQLite."""

import asyncio
import json
import re
import struct

from collections import deque
from typing import Any

import requests
import typer
import aiosqlite

app = typer.Typer(help="Fetch dictionaries, build automata, and save to SQLite.")

# ---------------------------------------------------------------------------
# Dictionary sources
# ---------------------------------------------------------------------------
DICTS = {
    "ru-profanity": "https://raw.githubusercontent.com/Vasiliy-Makogon/RussianBadWords/refs/heads/main/dictionaries/ProfanityWordsValidator.php",
    "ru-stopwords": "https://raw.githubusercontent.com/Vasiliy-Makogon/RussianBadWords/refs/heads/main/dictionaries/StopWordsValidator.php",
    "ru-youtube": "https://raw.githubusercontent.com/IrSent/bad-words/refs/heads/master/lists/ru-youtube.json",
}

# ---------------------------------------------------------------------------
# Aho-Corasick binary builder  (from dat.py)
# ---------------------------------------------------------------------------

def build_binary(words_list: list[str]) -> bytes:
    """Build Aho-Corasick automaton and return as binary blob."""
    nodes: list[dict[str, Any]] = [{"fail": 0, "is_terminal": False, "edges": {}}]

    for word in words_list:
        current = 0
        for char in word:
            if char not in nodes[current]["edges"]:
                nodes[current]["edges"][char] = len(nodes)
                nodes.append({"fail": 0, "is_terminal": False, "edges": {}})
            current = nodes[current]["edges"][char]
        nodes[current]["is_terminal"] = True

    # Fail links via BFS
    queue: deque[int] = deque()
    for char, next_node in nodes[0]["edges"].items():
        queue.append(next_node)

    while queue:
        u = queue.popleft()
        for char, v in nodes[u]["edges"].items():
            f = nodes[u]["fail"]
            while f > 0 and char not in nodes[f]["edges"]:
                f = nodes[f]["fail"]
            nodes[v]["fail"] = nodes[f]["edges"].get(char, 0)
            if nodes[nodes[v]["fail"]]["is_terminal"]:
                nodes[v]["is_terminal"] = True
            queue.append(v)

    # Pack into binary
    header = struct.pack("<I", len(nodes))
    nodes_bin = bytearray()
    edges_data: dict[int, dict[str, int]] = {}

    for i, node in enumerate(nodes):
        nodes_bin.extend(struct.pack("<iB3x", node["fail"], 1 if node["is_terminal"] else 0))
        if node["edges"]:
            edges_data[i] = node["edges"]

    json_bytes = json.dumps(edges_data, ensure_ascii=False).encode("utf-8")
    return header + nodes_bin + json_bytes

# ---------------------------------------------------------------------------
# Database helpers  (from db.py — only what we need)
# ---------------------------------------------------------------------------

async def init_db(db_path: str) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA journal_mode = WAL;")
        await db.execute("PRAGMA synchronous = FULL;")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS dat_registry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT,
                version INTEGER,
                description TEXT,
                words TEXT,
                data BLOB,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(slug, version)
            );
        """)
        await db.commit()

async def save_dat(slug: str, words_json: str, blob: bytes, db_path: str) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """
            INSERT INTO dat_registry (slug, version, description, words, data)
            VALUES (
                :slug,
                (SELECT COALESCE(MAX(version), 0) + 1 FROM dat_registry WHERE slug = :slug),
                :desc,
                :words,
                :data);""",
            {"slug": slug, "desc": "", "words": words_json, "data": blob},
        )
        await db.commit()

# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

def fetch_words(url: str) -> list[str]:
    """Fetch word list from a URL — tries JSON first, then PHP-style extraction."""
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        content = response.text

        # Try JSON list
        try:
            data = json.loads(content)
            if isinstance(data, list):
                return data
        except (json.JSONDecodeError, ValueError):
            pass

        # PHP-style: extract quoted strings, filter artifacts
        words = re.findall(r"['\"](.*?)['\"]", content)
        exclude = {"php", "return", "array"}
        return [w for w in words if w.lower() not in exclude and len(w) > 1]
    except Exception as e:
        typer.echo(f"Error fetching {url}: {e}", err=True)
        return []

# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

async def _build(db_path: str, slug: str | None, from_url: str | None) -> None:
    await init_db(db_path)

    if from_url and not slug:
        typer.echo("--from-url requires --slug", err=True)
        raise typer.Exit(1)

    if from_url:
        targets = {slug: from_url}
    else:
        targets = {slug: DICTS[slug]} if slug else DICTS

    for key, url in targets.items():
        typer.echo(f"Fetching {key} …")
        words = fetch_words(url)
        if not words:
            typer.echo(f"  No words — skipping {key}", err=True)
            continue
        typer.echo(f"  {len(words)} words")
        blob = build_binary(words)
        words_json = json.dumps(words, ensure_ascii=False)
        await save_dat(key, words_json, blob, db_path)
        typer.echo(f"  Saved to {db_path}")

@app.command()
def main(
    db_path: str = typer.Option(
        "obrez.db",
        "--db",
        help="Path to the SQLite database file.",
    ),
    slug: str = typer.Option(
        None,
        "--slug",
        help="Build only this dictionary slug (default: all).",
    ),
    from_url: str = typer.Option(
        None,
        "--from-url",
        help="Fetch words from a URL instead of the built-in source. Requires --slug.",
    ),
):
    """Build dictionary automata and save to SQLite."""
    asyncio.run(_build(db_path, slug, from_url))

if __name__ == "__main__":
    app()
