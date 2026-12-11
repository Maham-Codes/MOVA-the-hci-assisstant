"""Run MOVA without changing the existing run_app.py GameFace entrypoint."""
from mova.config import Config
from mova.engine import Engine
from mova.ui import Dashboard

if __name__ == '__main__':
    config = Config()
    engine = Engine(config)
    app = Dashboard(engine, config)
    engine.start_worker()
    app.mainloop()
