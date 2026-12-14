# Technical documentation

This index is a reading guide. Follow the order below the first time you learn the system.

Root [README.md](../README.md) is the project entry point (what Taskman is and how to run it).

## Suggested reading order

1. [philosophy.md](philosophy.md) - How we write docs (levels, principles). Read this before adding or editing documentation.
2. [code-documentation.md](code-documentation.md) - Docstrings and comments.
3. [conventions.md](conventions.md) - Commits, pull requests, and domain service shape.
4. [local-development.md](local-development.md) - Run the API, worker, and Beat on the host (development profile; infra may still use containers).
5. [api-responses.md](api-responses.md) - Shared HTTP response shapes clients and handlers rely on.
6. [auth.md](auth.md) - Access Bearer + refresh/device cookies, sessions, and email OTP registration.
7. [email-and-jobs.md](email-and-jobs.md) - Mail transport, Celery/RabbitMQ jobs (OTP, welcome, export, session purge).
8. [redis.md](redis.md) - Rate limiting (fail-closed) and task-summary caching (fail-open).
9. [logging.md](logging.md) - Stable log event tags, sinks, and `after_commit` emission.
