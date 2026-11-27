# Copyright (c) 2026, AG2ai, Inc., AG2ai open-source projects maintainers and core contributors
#
# SPDX-License-Identifier: Apache-2.0

import sqlite3
from pathlib import Path

import pytest

from ag2.knowledge import SqliteKnowledgeStore


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["write", "delete"])
@pytest.mark.parametrize("reuse_store", [False, True])
async def test_failed_commit_rolls_back_and_releases_the_writer_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str, reuse_store: bool
) -> None:
    database = tmp_path / "knowledge.sqlite"
    connect = sqlite3.connect

    def short_timeout_connect(database: str, *, check_same_thread: bool = True) -> sqlite3.Connection:
        return connect(database, timeout=0.01, check_same_thread=check_same_thread)

    monkeypatch.setattr(sqlite3, "connect", short_timeout_connect)
    first = SqliteKnowledgeStore(database)
    second = SqliteKnowledgeStore(database)
    await first.write("/folder/old.txt", "before")
    await second.read("/folder/old.txt")
    reader = connect(database)
    try:
        # A reader in rollback-journal mode allows the mutation but prevents commit.
        reader.execute("BEGIN")
        reader.execute("SELECT content FROM entries").fetchall()
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            if operation == "write":
                await first.write("/new.txt", "uncommitted")
            else:
                await first.delete("/folder")
        reader.rollback()

        recovery = first if reuse_store else second
        await recovery.write("/recovery.txt", "after")
        assert await second.read("/recovery.txt") == "after"
        assert await second.read("/new.txt") is None
        assert await second.read("/folder/old.txt") == "before"
    finally:
        reader.rollback()
        reader.close()
        first.close()
        second.close()
