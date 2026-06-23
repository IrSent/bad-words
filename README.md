# bad-words

Fetch bad-word dictionaries, build Aho-Corasick automata, and store them in SQLite.

## Installation

```bash
pip install -r requirements.txt
```

or with uv:

```bash
uv pip install -r requirements.txt
```

## Usage

```
# Build all dictionaries into the default DB (obrez.db)
python bad_words.py

# Build into a custom DB path
python bad_words.py --db /path/to/my.db

# Build only one dictionary (e.g. ru-youtube)
python bad_words.py --slug ru-youtube

# Fetch words from a custom URL and save under a slug
python bad_words.py --slug my-dict --from-url https://example.com/words.txt
```

### As a CLI entry-point

After installation with pip/uv, the `bad-words` command is available:

```bash
pip install -e .
bad-words --slug ru-youtube --from-url https://example.com/words.txt
```

or just use:

```bash
uv run bad_words.py --slug ru-youtube
```

## Dictionaries

| Slug           | Source                                                                 |
|----------------|------------------------------------------------------------------------|
| ru-profanity   | [RussianBadWords/ProfanityWordsValidator](https://github.com/Vasiliy-Makogon/RussianBadWords) |
| ru-stopwords   | [RussianBadWords/StopWordsValidator](https://github.com/Vasiliy-Makogon/RussianBadWords)     |
| ru-youtube     | `lists/ru-youtube.json` in this repo                                   |

To add custom words to `ru-youtube`, edit `lists/ru-youtube.json` — it's a plain JSON array.

## Database schema

```sql
CREATE TABLE dat_registry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT,
    version INTEGER,
    description TEXT,
    words TEXT,           -- JSON word list
    data BLOB,            -- Aho-Corasick binary automaton
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(slug, version)
);
```

Each run creates a new version row per slug.
