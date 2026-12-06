# Online Cinema API

REST API for an online cinema platform: includes a film catalog, shopping cart, order management, and payment processing via Stripe. It features user activity tracking and sends notifications—such as replies to user comments—in real-time via WebSockets. The development pipeline incorporates automated code checks using Ruff, along with integration and end-to-end (E2E) testing; upon successful validation, the application is deployed to an AWS Amazon server.

![image_1.png](docs/image/image_1.png) ![image_2.png](docs/image/image_2.png) ![image_3.png](docs/image/image_3.png)

## Features

-   User registration, email activation, JWT authentication, and role-based access (`user` / `admin` / `moderator`)
-   Movie catalog with search, sorting, favorites, ratings, and comments
-   Shopping cart and order management
-   Payments via Stripe Checkout, webhooks, and refunds
-   User profiles with avatars stored in an S3-compatible object storage
-   Celery background tasks (expired token cleanup, automatic cancellation of unpaid orders)
-   Online user status tracking via WebSocket with storage in MongoDB
-   Notifications for replies to comments
-   Reverse proxy with Nginx
-   Email notifications: password change, account activation, and order summary

## Tech Stack

| Category | Technologies |
| :--- | :--- |
| Backend | Python 3.12, FastAPI, SQLAlchemy (async), Alembic, Pydantic |
| Databases | PostgreSQL, MongoDB, Redis |
| Background Tasks | Celery, Celery Beat |
| File Storage | MinIO / S3 |
| Payments | Stripe |
| Infrastructure | Docker, Docker Compose, Nginx, GitHub Actions, AWS EC2 |
| Code Quality & Testing | pytest, pytest-cov, Ruff |

## Start:

```bash
git clone https://github.com/spmspi/Online-Cinema.git
cd Online-Cinema
cp .env.sample .env
docker compose up --build
```

## After run:

| Service | URL |
| :--- | :--- |
| API and Swagger | [http://localhost:8000/docs](http://localhost:8000/docs) |
| MinIO console | [http://localhost:9001](http://localhost:9001) |
| Mailhog | [http://localhost:8025](http://localhost:8025) |
| Adminer | [http://localhost:8080](http://localhost:8080) |
| Flower | [http://localhost:5555](http://localhost:5555) |

## Running Tests

```bash
docker compose -p cinema_test -f docker-compose-test.yml run --rm web pytest
```

![Coverage](https://img.shields.io/badge/coverage-93%25-green)

Linter: `ruff check .`

## CI/CD

What happens automatically:

1.  On every Pull Request, lint (Ruff) and test (pytest in Docker) are triggered.
    
2.  Merging into main is only allowed when all checks pass (branch ruleset).
    
3.  After merging into main, the image is built and pushed to GitHub Container Registry.
    
4.  Deployment to AWS EC2 via SSH with database migrations is then executed automatically.
    

## Project Structure

```text
src/
├── main.py          
├── lifespan.py      
├── config/          
├── routers/         
├── dependencies/   
├── schemas/        
├── database/        
├── security/        
├── notifications/   
├── celery_app/      
├── storage/         
├── user_activity/   
├── validation/      
├── exceptions/     
└── tests/
```

![erd.png](docs/erd.png)

# Live Demo

-   API docs: http://35.156.153.28/docs#/
-   Demo access : "cinema_user" / `162534`