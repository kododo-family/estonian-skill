# estonian-skill

An agent skill for Estonian text: spelling, morphology, full inflection paradigms, case government, compounds, commas, numbers, capitalization, translationese, officialese (kantseliit), register, synonyms, terminology consistency and legal usage. Results are JSON from a local CLI. It runs offline and calls no third-party services.

It ports [silly-geese/estonian-mcp](https://github.com/silly-geese/estonian-mcp) (v1.2.0) to a Claude Code skill: the same 28 tools on EstNLTK, Vabamorf, Estonian WordNet and fastText, called directly instead of through an MCP server. For the same input, every tool returns the same JSON as the server.

## Install

Requires [uv](https://docs.astral.sh/uv/). The first run installs Python and the pinned dependencies.

```bash
git clone https://github.com/kododo-family/estonian-skill ~/.claude/skills/estonian
uv run ~/.claude/skills/estonian/scripts/estonian.py setup   # once: ~60 MB of models into ~/.cache/estnltk-mcp
```

For one project only, clone it into `<project>/.claude/skills/estonian` instead. Other agents can call the CLI the same way.

## Use

```bash
E=~/.claude/skills/estonian/scripts/estonian.py
uv run $E paradigm beebi
uv run $E proofread "Hea Mari, saab olema tore."
uv run $E proofread --json --placeholders < et.json
uv run $E --help
```

See [SKILL.md](SKILL.md) for every tool and option.

## License

Apache-2.0, like upstream. `scripts/data/crawl_compounds.txt.gz` is CC-BY-SA-3.0. See [NOTICE](NOTICE) for every component and data license.
