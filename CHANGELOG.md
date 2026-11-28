# Changelog

## 0.1.1

- Keep deadline values separate from approval thresholds and preserve source constraints when applying clarifications.
- Preserve accepted decision evidence at the span limit and leave a workspace recoverable after a rejected edit.
- Reopen the current workspace after a browser refresh using only its per-tab workspace ID.
- Use portable workspace locking for native Windows, clean up expired and deleted workspace locks, and renew idle expiry without rewriting stored content on reads.
- Export UTF-8 from the CLI even when a redirected Windows terminal uses a legacy encoding.
- Validate provider URLs before sending a request.

## 0.1.0

- Initial offline browser, API and CLI workflows.
- Versioned data contracts, synthetic fixtures and evaluation runner.
- Optional bounded OpenAI-compatible provider and local Docker setup.
