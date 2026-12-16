from typing import Any

from django.http import HttpRequest
from ninja import NinjaAPI

from api.parser import JsonOnlyParser
from api.routers import (
    article_items,
    articles,
    auth,
    channels,
    competitions,
    discussions,
    feed,
    follows,
    moderation,
    my_projects,
    my_review,
    notifications,
    projects,
    tags,
    users,
)

api = NinjaAPI(
    title="Project Showcase API",
    description="API for developer project showcasing platform",
    version="1.0.0",
    parser=JsonOnlyParser(),
)

# Add routers
api.add_router("/auth", auth.router)
api.add_router("/projects", projects.router)
api.add_router("/projects", discussions.router)
api.add_router("/projects", follows.router)
api.add_router("/projects", articles.router)
api.add_router("/articles", article_items.router)
api.add_router("/projects", channels.router)
api.add_router("/feed", feed.router)
api.add_router("/follows", follows.collection_router)
api.add_router("/my/projects", my_projects.router)
api.add_router("/my/reviews", my_review.router)
api.add_router("/tags", tags.router)
api.add_router("/competitions", competitions.router)
api.add_router("/users", users.router)
api.add_router("/notifications", notifications.router)
api.add_router("/moderation", moderation.router)


@api.get("/")
def root(request: HttpRequest) -> dict[str, Any]:
    return {"message": "Project Showcase API"}


@api.get("/health")
def health_check(request: HttpRequest) -> dict[str, Any]:
    return {"status": "healthy"}
