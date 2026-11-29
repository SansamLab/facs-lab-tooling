# facs-lab-tooling

Claude Code tooling for the Sansam Lab's flow-cytometry analysis workflow,
built around the [`facspseudocolor`](https://github.com/SansamLab/facspseudocolor)
R package.

Three pieces, one toolchain:

| Component | What it does |
|---|---|
| `plugins/sansam-facs` | Plugin with the `facs-analyze` skill: inventory a FlowJo workspace, confirm channel and gate meanings with the experiment's owner, export gated populations with provenance, generate configs, render reports, collect quantitation. |
| `skills/facs-smoke-test` | Fresh-clones `facspseudocolor` at a given ref and renders reports for each registered real dataset, covering all three `plot_type` modes. Manual pre-release verification, not CI. |
| `skills/facs-anonymize` | Produces an anonymized, synthetic-but-realistic copy of a real `.fcs` + `.wsp` dataset, verified by re-gating, so it can be considered as a committed test fixture. |

They chain: `facs-analyze` produces the prepared input directory that
`facs-smoke-test` registers as a dataset, and `facs-anonymize` turns a real
dataset into something safe to commit upstream.

## Install the plugin

```bash
claude plugin marketplace add SansamLab/facs-lab-tooling
```

```bash
claude plugin install sansam-facs@sansam-lab
```

## Use the standalone skills

They are personal skills rather than plugin skills. Symlink them from a clone:

```bash
ln -s "$PWD/skills/facs-smoke-test" ~/.claude/skills/facs-smoke-test
```

```bash
ln -s "$PWD/skills/facs-anonymize" ~/.claude/skills/facs-anonymize
```

## Before running the smoke test

Its dataset registry is **not** in this repository. It names unpublished
experiments and holds absolute paths specific to one machine, so it is
gitignored. Create your own from the example:

```bash
cp skills/facs-smoke-test/scripts/datasets.example.json skills/facs-smoke-test/scripts/datasets.json
```

Then fill in each dataset's `input_dir` and `runs_root`. Aim to cover all
three `plot_type` modes — `edu`, `ph3` and `poi` each take a different path
through the package, and a registry covering only one will pass while the
others are broken.

## Real data

Real `.fcs`, `.wsp` and gated CSV files never enter this repository or
`facspseudocolor`. Both skills only ever read prepared inputs from where
they already live and write run outputs back beside them. Anything destined
to become a committed fixture goes through `facs-anonymize` first.

## Requirements

R with `facspseudocolor` installed, Quarto, and Python with
`flowkit pandas lxml`. Each skill documents its own setup.

## License

MIT. See `LICENSE`.
