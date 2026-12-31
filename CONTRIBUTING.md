# Contributing

Start with a reproducible example and expected output. Keep changes small and document setup requirements, especially when adding dependencies.

1. Fork or branch from the ReelWeave development branch.
2. Install prerequisites in README.
3. Run `python -m unittest discover -s tests -v`.
4. In server/, run `blood check` and `blood test` using Blood 0.0.28.
5. For render changes, include a small self-contained demo and verify the exported media using FFprobe.

Do not include credentials, copyrighted assets you cannot redistribute, private user media, or locally generated caches in contributions. Describe platform tests accurately. New optional integrations must not run code supplied by an AI prompt.
