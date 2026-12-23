# Taskman

Taskman is a task management REST API built with FastAPI. It explores concepts ranging from basic CRUD operations to advanced system design. Its primary purpose is to learn and explore backend engineering.

## Contents

- [Features](#features)
- [Tech Stack](#tech-stack)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
  - [Prerequisites](#prerequisites)
  - [Environments](#environments)
  - [Setup](#setup)
  - [Run the application](#run-the-application)
- [Documentation](#documentation)
- [License](#license)

## Features

- **Authentication:** JWT-based authentication with refresh-token rotation and device-aware session management.
- **Workspace management:** Create and manage workspaces, with support for multiple members.
- **Task management:** Create, assign, and manage tasks within workspaces.
- **Access control:** Role-based permissions governing access to workspaces and their resources.
- **Email:** Registration OTPs, welcome emails, and workspace task exports delivered as CSV attachments.
- **Background processing:** Asynchronous task execution using Celery and RabbitMQ.
- **Caching and rate limiting:** Redis-backed caching and custom rate-limiting algorithms.
- **Observability:** Structured JSON logging for application events and operational visibility.

## Tech Stack

- **Language & Framework:** Python, FastAPI
- **Database & Caching:** PostgreSQL, Redis
- **ORM & Migrations:** SQLModel, Alembic
- **Messaging & Background Processing:** RabbitMQ, Celery
- **Containerization:** Docker

## Architecture

Taskman follows a **Feature-Based Modular Monolith** architecture, organizing application code around business features while keeping infrastructure concerns separate.

```mermaid
flowchart TD
    Client["Client"] -->|HTTP| API["FastAPI Application"]

    API <-->|Persistent data| DB[("PostgreSQL")]
    API <-->|Caching and rate limiting| Redis[("Redis")]

    API -->|Enqueue background jobs| Broker["RabbitMQ"]
    Beat["Celery Beat"] -->|Scheduled jobs| Broker
    Broker -->|Consume jobs| Worker["Celery Workers"]

    Worker -->|Purge sessions| DB
    Worker -->|Send emails| Email["Email Provider"]
```

## Project Structure

Simplified overview; not a full tree of every file.

```text
taskman/
├── 📁 alembic/               # Database migrations
├── 📁 app/
│   ├── 📁 auth/              # Authentication
│   ├── 📁 core/              # Core application components
│   ├── 📁 infrastructure/    # External service integrations
│   │   ├── 📁 database/
│   │   ├── 📁 email/
│   │   ├── 📁 messaging/
│   │   └── 📁 redis/
│   ├── 📁 middleware/
│   ├── 📁 observability/     # Logging
│   ├── 📁 rate_limit/        # Rate-limiting logic
│   ├── 📁 tasks/             # Task management
│   ├── 📁 users/             # User management
│   ├── 📁 workspace_members/
│   ├── 📁 workspaces/        # Workspace management
│   └── 🐍 main.py
├── 📁 docs/
│   └── 📁 standards/         # Shared development standards (submodule)
├── 📁 env-example/           # Environment configuration templates
├── 📁 tests/
│   └── 📁 integrated/
├── ⚙️ alembic.ini
├── 🐳 compose.prod.yaml
├── 🐳 compose.yaml
├── 🐳 Dockerfile
├── 🧾 justfile
├── 📦 pyproject.toml
├── 📄 README.md
└── 🔒 uv.lock
```

## Getting Started

### Prerequisites

- Git
- Docker Compose
- [Just](https://github.com/casey/just) (optional but recommended)

Taskman uses Just to provide shortcuts for common commands. You can also run the underlying commands directly.

### Environments

Taskman has four environments:

- **Development:** Local development and debugging.
- **Staging:** A production-like environment for containerized runs and pre-production verification.
- **Production:** Production deployment.
- **Test:** Quick application checks without development tooling or workflows.

The following instructions use **Staging** as the recommended containerized setup. It isn't the only way to run Taskman locally; Development is another option.

### Setup

Clone the repository, including the `docs/standards` submodule, and navigate into the project directory:

```bash
git clone --recurse-submodules https://github.com/Gerum-Berhanu/taskman.git
cd taskman
```

If you already cloned without submodules:

```bash
git submodule update --init
```

Create your local environment configuration from the provided templates:

```bash
cp -r env-example env
```

On Windows PowerShell:

```powershell
Copy-Item -Recurse env-example env
```

Configuration is split into shared, environment-specific, and container-specific settings. Containerization is provided only for Staging and Production.

Review and configure the following files:

- `env/.env` - Shared application configuration.
- `env/.env.staging` - Staging application configuration.
- `env/env-compose/.env.staging` - Staging infrastructure configuration used by Docker Compose.

### Run the application

Build and start the Staging services:

```bash
docker compose --env-file env/env-compose/.env.staging up -d --build
```

Apply database migrations:

```bash
docker compose exec api alembic upgrade head
```

If you have Just installed, you can use its shortcut instead:

```bash
just compose-staging
just migrate-staging
```

Once the services are running, check that the API is healthy:

- **Health check:** http://127.0.0.1:8080/health

Stop the Staging services when you're done:

```bash
docker compose --env-file env/env-compose/.env.staging down
```

Or, using Just:

```bash
just compose-staging-down
```

## Documentation

Detailed notes live under [`docs/`](docs/README.md). Start with the [documentation index](docs/README.md); it suggests a reading order.

There you will find, among other things:

- Shared development standards for docs, commits, pull requests, and domain services (`docs/standards`)
- A guide for running Taskman on the host without Docker Compose
- API contracts, auth, rate limits, cache, and other technical details

## License

This project is licensed under the [MIT License](LICENSE).