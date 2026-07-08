MANAGER_GROUPS = {"Managers", "Management"}
EDITOR_GROUPS = MANAGER_GROUPS | {"Wiki Editors"}


def _is_authenticated(user):
    return bool(user and user.is_authenticated)


def _in_group(user, group_names):
    return user.groups.filter(name__in=group_names).exists()


def _is_manager(user):
    return _is_authenticated(user) and (
        user.is_superuser or user.is_staff and _in_group(user, MANAGER_GROUPS)
    )


def _is_editor(user):
    return _is_authenticated(user) and (
        user.is_superuser or user.is_staff and _in_group(user, EDITOR_GROUPS)
    )


def can_read(article, user):
    return _is_authenticated(user) and user.is_staff


def can_write(article, user):
    return _is_editor(user)


def can_delete(article, user):
    return _is_manager(user)


def can_moderate(article, user):
    return _is_manager(user)


def can_change_permissions(article, user):
    return _is_manager(user)


def can_admin(article, user):
    return _is_manager(user)
