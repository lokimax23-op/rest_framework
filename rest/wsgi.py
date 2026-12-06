"""
WSGI config for rest project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.1/howto/deployment/wsgi/
"""

import logging
import os

from django.conf import settings
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.db import DEFAULT_DB_ALIAS, connections
from django.db.migrations.executor import MigrationExecutor

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'rest.settings')

logger = logging.getLogger(__name__)


def _ensure_vercel_migrations():
    if not settings.VERCEL:
        return
    try:
        connection = connections[DEFAULT_DB_ALIAS]
        executor = MigrationExecutor(connection)
        if executor.migration_plan(executor.loader.graph.leaf_nodes()):
            call_command('migrate', verbosity=0, interactive=False)
    except Exception:
        logger.exception('Automatic Vercel migration check failed.')


application = get_wsgi_application()
_ensure_vercel_migrations()
