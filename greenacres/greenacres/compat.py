import sys

if sys.version_info >= (3, 14):
    try:
        from django.template.context import Context
    except Exception:
        # Django not installed yet or import failed; skip patch
        pass
    else:

        def _context_copy_compat(self):
            """Compatibility copy for django.template.context.Context.

            On Python 3.14 the default super().__copy__ call can fail in
            certain Django versions; provide a safe shallow-copy fallback.
            """
            duplicate = Context()
            # copy the underlying stacks (shallow copy)
            try:
                duplicate.dicts = [
                    d.copy() if hasattr(d, "copy") else d for d in self.dicts
                ]
            except Exception:
                duplicate.dicts = list(self.dicts)
            return duplicate

        Context.__copy__ = _context_copy_compat
