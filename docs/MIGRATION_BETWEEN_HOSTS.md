# Switch hosts or recover a database

1. Record the current database path, bot application ID, provider configuration, and enabled intents. The new host needs the same Discord bot identity to use the existing panels. Enter its token through the new host’s private settings.
2. Stop the old worker for the final cutover. An online SQLite backup is consistent, but later writes on the old worker would belong to a different history.
3. On the old host, run `python -m core.backup export /path/to/cosmic.db /private/transfer/cosmic-export.db`. Select a new export filename each time. The command includes committed WAL data, checks SQLite integrity and refuses to overwrite an existing destination.
4. Transfer that snapshot and the database’s sibling `transcripts/` directory privately. Compare file checksums on both hosts. Keep the old host and its backup available until verification is complete.
5. On the new host, run `python -m core.backup import /private/transfer/cosmic-export.db /persistent/new-cosmic.db`. Put transcripts in `/persistent/transcripts/`. Point `DATABASE_PATH` at the new file. The importer accepts a fresh destination. It preserves existing databases.
6. Start one worker. On startup it opens the database, applies any pending migrations, and registers stored interactive panels. Before a schema upgrade it creates a snapshot in the adjacent `backups/` directory. A newer unsupported schema stops startup.
7. Verify a saved prefix, active warnings, staff restrictions, an existing ticket panel, ticket statistics and the configured logging destination. Export and read one transcript. If recovery is needed, stop the new worker, retain its database for inspection and restart the old one or select a verified backup on its own fresh path.

A database backup captures bot records and stored permission snapshots. Discord owns live channel contents. Export ticket transcripts before deleting channels. Copying only a live SQLite main file can lose transactions still in its WAL.

