# Requirements-to-Tasks Agent

Requirements-to-Tasks Agent turns text or Markdown into source-linked requirements,
stories, acceptance criteria, and tasks. It surfaces open questions and tracks what
changes between revisions.

![Source-linked invoice requirements and the open approval-threshold question](docs/screenshots/invoice-evidence.png)

*The invoice example shows a provisional plan with the source evidence highlighted.*

## Revision impact

![The revised invoice approval threshold with affected tasks, criterion, and story](docs/screenshots/revision-impact.png)

*The new EUR 2,000 threshold stays linked to the requirement and the work it affects.*

[Setup guide](docs/GETTING_STARTED.md)

## Inputs and outputs

Accepts UTF-8 text and Markdown up to 256 KiB, 60,000 Unicode characters,
2,000 lines, and 100 requirements. **Offline rules** recognize explicit
requirement labels, bullets, and documented English and German obligation
forms. They require no API key. [Optional Live AI and its data handling](docs/PROVIDERS.md)

An unresolved decision keeps the plan provisional. A ready plan passes
structural checks and has no recorded blockers. Business interpretation
still requires human judgment.

JSON includes the normalized source, revision metadata, and identity information.
Markdown is a readable plan. CSV includes formula-safe spreadsheet fields.
Treat saved exports as source data. [Data model](docs/DATA_MODEL.md)

## Kurz auf Deutsch

Die Anwendung erzeugt aus Textanforderungen einen nachvollziehbaren Aufgabenplan.
Quellenstellen, offene Fragen und Änderungen zwischen Versionen bleiben sichtbar.
Der Offline-Modus benötigt keinen API-Schlüssel.

## Project documentation

[Architecture](docs/ARCHITECTURE.md) · [Evaluation](docs/EVALUATION.md) ·
[Delivery report](docs/DELIVERY_REPORT.md) · [Specification](docs/IMPLEMENTATION_SPEC.md) ·
[Demo script](docs/PORTFOLIO.md) · [Contributing](CONTRIBUTING.md)

A reusable assistant procedure is available in the Skill Scout gallery.
[Skill Scout acceptance criteria example](https://github.com/nadirshahbazov/skill-scout/tree/main/examples/skills/draft-acceptance-criteria)

The independent MIT-licensed implementation draws inspiration from Claude Task
Master. [Claude Task Master](https://github.com/eyaltoledano/claude-task-master)
