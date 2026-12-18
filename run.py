"""Start the dashboard:  python run.py   then open http://127.0.0.1:8000"""
import uvicorn

from app import config

if __name__ == "__main__":
    print(f"\n  Agri News Sentiment Dashboard  →  http://{config.HOST}:{config.PORT}\n")
    # reload=False so the daily scheduler is started only once
    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT, reload=False)
