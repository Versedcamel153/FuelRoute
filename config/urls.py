from django.urls import path
from planner.views import home, plan_route, health

urlpatterns = [
    path("", home, name="home"),
    path("api/route/", plan_route, name="plan-route"),
    path("api/health/", health, name="health"),
]
