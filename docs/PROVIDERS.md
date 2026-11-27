# Providers

Set these variables in the application process environment. `.env.example` is a
reference. Docker Compose passes through the same four settings.

```dotenv
LLM_PROVIDER=demo
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=
LLM_API_KEY=
```

**Offline rules** makes zero provider calls. **Live AI** uses
`LLM_PROVIDER=openai_compatible` and requires an explicit model. Set the base URL
to the provider's API prefix. The server appends `/chat/completions`. A configured
remote endpoint must use HTTPS. The local HTTP exception is for a trusted loopback
endpoint that you explicitly configure. Remote providers use a bearer key. A
trusted local endpoint may operate without one. Loopback refers to the machine
or container running the application. Provider URLs cannot contain credentials,
queries or fragments. The adapter does not follow redirects.

The HTTP adapter asks for schema-conforming JSON in the prompt and validates
the decoded response with Pydantic. It works with compatible transports that
lack a native JSON-schema option. It sends `max_completion_tokens` to the
OpenAI endpoint and `max_tokens` to other compatible endpoints. Availability,
model capabilities and inference costs depend on the configured endpoint.

Explicit live analysis sends the selected normalized document, and relevant planning and clarification context, to the configured provider. Choose Offline rules to keep the document local.

A run is capped at six provider calls, including at most two repairs, with a total 180-second budget. Authentication, connection and validation failures have typed errors.
Transient retries count toward the same total. A failed live operation stays
visible. Choose Offline rules explicitly to retry with the deterministic path.

Default tests use a controlled transport. Real-provider verification was
**not run — no authorized provider available**.
