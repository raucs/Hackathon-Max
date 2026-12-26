"""Запуск: python run.py"""
import os

import uvicorn

from app import config

if __name__ == "__main__":
    print(f"ВятГУру: http://localhost:{config.PORT}")
    uvicorn.run("app.main:app", host=os.getenv("HOST", "0.0.0.0"), port=config.PORT,
                access_log=False)  # в адресах бывают коды приглашений, в лог их не пишем
