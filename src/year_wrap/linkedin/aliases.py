"""Versioned table of the header text the parser recognizes.

Sheets and columns are found by matching normalized header text against this
table, never by position, sheet name or filename. Version 1 is the English
layout, as observed in one real export.
"""

SCHEMA_VERSION = "1"
SUPPORTED_SCHEMA_VERSIONS = (SCHEMA_VERSION,)

# Tool name of a column -> header texts, normalized.
COLUMNS: dict[str, frozenset[str]] = {
    "category": frozenset({"top demographics"}),
    "date": frozenset({"date"}),
    "engagements": frozenset({"engagements"}),
    "impressions": frozenset({"impressions"}),
    "new_followers": frozenset({"new followers"}),
    # Marks the sheet of most recent posts, which is not the top posts table.
    "post_type": frozenset({"post type"}),
    "post_url": frozenset({"post url"}),
    "publish_date": frozenset({"post publish date"}),
    "share": frozenset({"percentage"}),
    "value": frozenset({"value"}),
}

# Tool name of a label/value pair in the overview sheet -> label texts.
LABELS: dict[str, frozenset[str]] = {
    "impressions_total": frozenset({"impressions"}),
    "members_reached": frozenset({"members reached"}),
    "window": frozenset({"overall performance"}),
}

# Tool name of a demographic category -> texts in the category column.
CATEGORIES: dict[str, frozenset[str]] = {
    "companies": frozenset({"companies", "company"}),
    "company_size": frozenset({"company size", "company sizes"}),
    "industries": frozenset({"industries", "industry"}),
    "job_titles": frozenset({"job title", "job titles"}),
    "locations": frozenset({"location", "locations"}),
    "seniority": frozenset({"seniorities", "seniority"}),
}

# What a demographics sheet describes -> a word in its sheet name. The two
# sheets have the same header, so only the name tells them apart.
DEMOGRAPHIC_SHEETS: dict[str, str] = {
    "audience": "audience",
    "content": "content",
}

# Tool name of a table -> the columns that identify its header row.
TABLES: dict[str, tuple[str, ...]] = {
    "daily": ("date", "impressions", "engagements"),
    "demographics": ("category", "value", "share"),
    "followers": ("date", "new_followers"),
    "top_posts": ("post_url",),
}

# Tool name of a table -> the sheet LinkedIn is expected to put it in. Used in
# error messages only.
EXPECTED_SHEETS: dict[str, str] = {
    "daily": "ENGAGEMENT",
    "demographics": "CONTENT DEMOGRAPHICS",
    "followers": "FOLLOWERS",
    "overview": "DISCOVERY",
    "top_posts": "TOP POSTS",
}


def normalize(text: str) -> str:
    """Fold case, collapse whitespace and drop a trailing colon."""
    return " ".join(text.split()).casefold().rstrip(":").rstrip()


def column_for(text: object) -> str | None:
    """Return the tool name of the column whose header is ``text``, if any."""
    return _lookup(COLUMNS, text)


def label_for(text: object) -> str | None:
    """Return the tool name of the overview label ``text``, if any."""
    return _lookup(LABELS, text)


def category_for(text: object) -> str | None:
    """Return the tool name of the demographic category ``text``, if any."""
    return _lookup(CATEGORIES, text)


def _lookup(table: dict[str, frozenset[str]], text: object) -> str | None:
    if not isinstance(text, str):
        return None
    wanted = normalize(text)
    for name, texts in table.items():
        if wanted in texts:
            return name
    return None
