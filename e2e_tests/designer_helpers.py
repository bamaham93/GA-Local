"""Keep synchronous Django login setup outside Playwright's event-loop thread."""

from concurrent.futures import ThreadPoolExecutor


def designer_session_cookie(username, *, staff=False):
    def create_session():
        from django.contrib.auth import get_user_model
        from django.db import connections
        from django.test import Client

        try:
            user = get_user_model().objects.create_user(
                username=username, is_staff=staff
            )
            client = Client()
            client.force_login(user)
            return client.cookies["sessionid"].value
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(create_session).result()
