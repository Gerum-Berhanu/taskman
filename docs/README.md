# Technical documentation

This index is a reading guide. Follow the order below the first time you learn the system.

Root [README.md](../README.md) is the project entry point (what Taskman is and how to run it).

Shared writing and working standards live in the [`docs/standards`](standards/README.md).

## Suggested reading order

1. [standards/philosophy.md](standards/philosophy.md) - How we write docs (levels, principles). Read this before adding or editing documentation.
2. [standards/code-documentation.md](standards/code-documentation.md) - Docstrings and comments.
3. [standards/conventions.md](standards/conventions.md) - Commits, pull requests, and domain service shape.
4. [app-structure.md](app-structure.md) - Domain vs shared layout under `app/`, including `internal/`.
5. [local-development.md](local-development.md) - Run the API, worker, and Beat on the host (development profile; infra may still use containers).
6. [api-responses.md](api-responses.md) - Shared HTTP response shapes clients and handlers rely on.
7. [auth.md](auth.md) - Access Bearer + refresh/device cookies, sessions, and email OTP registration.
8. [email-and-jobs.md](email-and-jobs.md) - Mail transport, Celery/RabbitMQ jobs (OTP, welcome, export, session purge).
9. [redis.md](redis.md) - Rate limiting (fail-closed) and task-summary caching (fail-open).
10. [logging.md](logging.md) - Stable log event tags, sinks, and `after_commit` emission.
