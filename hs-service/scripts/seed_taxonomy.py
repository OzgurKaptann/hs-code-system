"""
Taxonomy seed script.

Loads hs_nodes_sample.json, hs_keywords_sample.json, and hs_examples_sample.json
into the database.

Usage:
    # From hs-service/ directory with DATABASE_URL_SYNC set:
    python scripts/seed_taxonomy.py

    # Or via Docker Compose:
    docker compose exec hs-service python scripts/seed_taxonomy.py

The script is idempotent:
  - Nodes are upserted by code (no duplicate codes created on re-run).
  - Keywords are upserted by (hs_node_id, keyword, keyword_type).
  - Examples are upserted by (hs_node_id, product_name).

This script uses the SYNCHRONOUS driver (psycopg2) because it is a CLI tool
and does not need the async engine. Keep it this way.
"""

import json
import os
import re
import sys
import uuid
from pathlib import Path
from datetime import datetime, timezone

# Add parent directory to path so app modules are importable
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.models.base import Base
from app.models.hs_taxonomy import HsNode, HsKeyword, HsExample


DATA_DIR = Path(__file__).parent.parent / "data" / "seed"
NODES_FILE = DATA_DIR / "hs_nodes_sample.json"
KEYWORDS_FILE = DATA_DIR / "hs_keywords_sample.json"
EXAMPLES_FILE = DATA_DIR / "hs_examples_sample.json"


def load_json_with_comments(path: Path) -> dict:
    """
    Load JSON files that contain // line comments (our seed files use them).
    JSON spec doesn't support comments, so we strip them first.
    """
    content = path.read_text(encoding="utf-8")
    # Remove // comments (not inside strings — good enough for our controlled seed files)
    content = re.sub(r"//[^\n]*", "", content)
    return json.loads(content)


def get_engine():
    url = os.environ.get("DATABASE_URL_SYNC")
    if not url:
        raise RuntimeError(
            "DATABASE_URL_SYNC environment variable is not set.\n"
            "Set it to: postgresql://hs_user:hs_secret@localhost:5432/hs_codes"
        )
    return create_engine(url, echo=False)


def seed_nodes(session: Session, nodes_data: list) -> dict:
    """
    Insert or update hs_nodes rows.
    Returns a dict mapping code → HsNode for use by keyword seeding.
    """
    code_to_node: dict = {}

    # First pass: insert/update nodes without parent_id
    for node_def in nodes_data:
        code = node_def["code"]
        existing = session.scalar(select(HsNode).where(HsNode.code == code))

        if existing:
            existing.description = node_def["description"]
            existing.level = node_def["level"]
            existing.is_leaf = node_def["is_leaf"]
            existing.is_active = True
            code_to_node[code] = existing
        else:
            new_node = HsNode(
                code=code,
                description=node_def["description"],
                level=node_def["level"],
                is_leaf=node_def["is_leaf"],
                is_active=True,
                parent_id=None,  # Set in second pass
            )
            session.add(new_node)
            session.flush()
            code_to_node[code] = new_node

    session.flush()

    # Second pass: set parent_id
    for node_def in nodes_data:
        parent_code = node_def.get("parent_code")
        if parent_code and parent_code in code_to_node:
            node = code_to_node[node_def["code"]]
            node.parent_id = code_to_node[parent_code].id

    session.flush()
    print(f"  Seeded {len(nodes_data)} HS nodes.")
    return code_to_node


def seed_keywords(session: Session, keywords_data: list, code_to_node: dict) -> int:
    """
    Insert or update hs_keywords rows.
    """
    count = 0
    missing_codes = set()

    for kw_def in keywords_data:
        code = kw_def["hs_code"]
        if code not in code_to_node:
            missing_codes.add(code)
            continue

        node = code_to_node[code]
        keyword = kw_def["keyword"]
        keyword_type = kw_def["keyword_type"]

        # Check for existing (idempotent)
        existing = session.scalar(
            select(HsKeyword).where(
                HsKeyword.hs_node_id == node.id,
                HsKeyword.keyword == keyword,
                HsKeyword.keyword_type == keyword_type,
            )
        )

        if existing:
            existing.weight = kw_def.get("weight", 1.0)
            existing.is_hard_exclusion = kw_def.get("is_hard_exclusion", False)
        else:
            kw = HsKeyword(
                hs_node_id=node.id,
                keyword=keyword,
                keyword_type=keyword_type,
                weight=kw_def.get("weight", 1.0),
                language=kw_def.get("language", "en"),
                is_hard_exclusion=kw_def.get("is_hard_exclusion", False),
            )
            session.add(kw)
            count += 1

    if missing_codes:
        print(f"  WARNING: Keywords reference unknown HS codes: {missing_codes}")

    session.flush()
    print(f"  Seeded {count} new keywords ({len(keywords_data)} total processed).")
    return count


def seed_examples(session: Session, examples_data: list, code_to_node: dict) -> int:
    """
    Insert or update hs_examples rows.
    """
    count = 0
    missing_codes = set()

    for ex_def in examples_data:
        code = ex_def["hs_code"]
        if code not in code_to_node:
            missing_codes.add(code)
            continue

        node = code_to_node[code]
        product_name = ex_def["product_name"]

        existing = session.scalar(
            select(HsExample).where(
                HsExample.hs_node_id == node.id,
                HsExample.product_name == product_name,
            )
        )

        if existing:
            existing.product_description = ex_def.get("product_description")
            existing.source = ex_def.get("source", "manual")
            existing.is_confirmed = ex_def.get("is_confirmed", False)
        else:
            ex = HsExample(
                hs_node_id=node.id,
                product_name=product_name,
                product_description=ex_def.get("product_description"),
                source=ex_def.get("source", "manual"),
                is_confirmed=ex_def.get("is_confirmed", False),
            )
            session.add(ex)
            count += 1

    if missing_codes:
        print(f"  WARNING: Examples reference unknown HS codes: {missing_codes}")

    session.flush()
    print(f"  Seeded {count} new examples ({len(examples_data)} total processed).")
    return count


def main():
    print("HS Taxonomy Seed Script")
    print("=" * 50)

    engine = get_engine()

    print("Verifying tables exist...")
    with engine.connect() as conn:
        conn.execute(text("SELECT 1 FROM hs_nodes LIMIT 1"))
    print("  Tables OK.")

    print("\nLoading seed files...")
    nodes_data = load_json_with_comments(NODES_FILE)["hs_nodes"]
    keywords_data = load_json_with_comments(KEYWORDS_FILE)["hs_keywords"]
    examples_data = load_json_with_comments(EXAMPLES_FILE)["hs_examples"]
    print(f"  Nodes: {len(nodes_data)}, Keywords: {len(keywords_data)}, Examples: {len(examples_data)}")

    print("\nSeeding...")
    with Session(engine) as session:
        with session.begin():
            code_to_node = seed_nodes(session, nodes_data)
            seed_keywords(session, keywords_data, code_to_node)
            seed_examples(session, examples_data, code_to_node)

    print("\nDone. Taxonomy is ready for classification.")


if __name__ == "__main__":
    main()
