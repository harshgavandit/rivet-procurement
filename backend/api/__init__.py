from fastapi import FastAPI

from backend.api.middleware import configure_middleware
from backend.api.routes import administration, ai_operations, knowledge, orders, purchase_requests, suppliers, system, workflows

app = FastAPI(title="Rivet Procurement", version="1.0.0")
configure_middleware(app)

for module in (system, purchase_requests, workflows, suppliers, knowledge, ai_operations, orders, administration):
    app.include_router(module.router)
