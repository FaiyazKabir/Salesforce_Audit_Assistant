import os
import asyncio
# Override DATABASE_URL for local offline testing
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_flow_doc.db"

from app.db.database import init_db
from fastapi.testclient import TestClient
from app.main import app

def test_list_segments_api():
    # Initialize DB tables and seed user
    asyncio.run(init_db())

    client = TestClient(app)
    
    # 1. Login to get access token
    login_res = client.post("/api/v1/auth/login", json={"username": "Faiyaz", "password": "FaiyazSuperAdmin2026!"})
    assert login_res.status_code == 200, f"Login failed: {login_res.text}"
    token = login_res.json()["access_token"]

    # 2. Call GET /api/v1/segments
    res = client.get("/api/v1/segments", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200, f"List segments failed: {res.text}"
    
    data = res.json()
    assert "segments" in data
    assert data["total"] > 0
    print(f"\nSUCCESS: /api/v1/segments returned {data['total']} segments successfully!")
    print("Sample segment:", data["segments"][0])

if __name__ == "__main__":
    test_list_segments_api()
