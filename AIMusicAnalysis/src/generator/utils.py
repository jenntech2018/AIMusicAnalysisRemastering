# generator/utils.py

def celery_available():
    """
    Checks whether Celery is running by trying to ping it.
    Returns True if Celery is available, otherwise False.
    """
    try:
        from celery import Celery
        app = Celery('generator')
        result = app.control.ping(timeout=0.5)

        return bool(result)
    except Exception:
        return False
