from django import template
from wiki.core.exceptions import NoRootURL
from wiki.models import URLPath


register = template.Library()


@register.inclusion_tag("wiki/includes/article_tree.html", takes_context=True)
def wiki_article_tree(context, current_urlpath=None, max_depth=4):
    request = context.get("request")
    user = getattr(request, "user", context.get("user", None))

    try:
        root = URLPath.root()
    except NoRootURL:
        return {"tree_nodes": []}

    current_path = current_urlpath.path if current_urlpath else ""
    expanded_paths = {current_path}
    if current_urlpath:
        expanded_paths.update(
            ancestor.path for ancestor in current_urlpath.cached_ancestors
        )

    def build_node(urlpath, depth):
        if not urlpath.article.can_read(user):
            return None

        children = []
        if depth < max_depth:
            child_paths = (
                urlpath.get_children()
                .active()
                .select_related_common()
                .order_by("article__current_revision__title", "slug")
            )
            for child in child_paths:
                child_node = build_node(child, depth + 1)
                if child_node:
                    children.append(child_node)

        title = urlpath.article.current_revision.title
        return {
            "children": children,
            "is_current": urlpath.path == current_path,
            "is_expanded": depth == 0 or urlpath.path in expanded_paths,
            "path": urlpath.path,
            "title": title,
        }

    root_node = build_node(root, 0)
    return {"tree_nodes": [root_node] if root_node else []}
