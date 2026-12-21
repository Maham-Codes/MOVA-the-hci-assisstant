"""Run MOVA without changing the existing run_app.py GameFace entrypoint."""
from mova.config import Config
from mova.engine import Engine
from mova.ui import Dashboard
from mova.beyond_cursor import BeyondCursorExperience

if __name__ == '__main__':
    config = Config()
    engine = Engine(config)
    app = Dashboard(engine, config)

    def enter_mova():
        engine.start_worker()
        app.deiconify()
        try:
            app.state('zoomed')
        except Exception:
            try:
                app.attributes('-zoomed', True)
            except Exception:
                pass
        app.lift()
        app.show_page('overview')

    app.withdraw()
    try:
        BeyondCursorExperience(app, enter_mova)
    except Exception:
        enter_mova()

    app.mainloop()
