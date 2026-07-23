"""Production WSGI entry point."""

from painting_app import create_app

application = create_app()
