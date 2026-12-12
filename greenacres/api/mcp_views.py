"""HTTP endpoint for the CrossCut MCP server (MCP Streamable HTTP, JSON only)."""

from __future__ import annotations

from urllib.parse import urlparse

from django.conf import settings
from django.http import HttpResponse
from drf_spectacular.utils import extend_schema
from rest_framework.authentication import TokenAuthentication
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from .mcp import protocol


def _origin_allowed(request) -> bool:
    """Reject browser requests from foreign origins (DNS-rebinding guard).

    Non-browser MCP clients send no Origin header and are unaffected; the
    token requirement is the real gate.
    """
    origin = request.headers.get("Origin")
    if not origin:
        return True
    if origin in getattr(settings, "CSRF_TRUSTED_ORIGINS", []):
        return True
    return urlparse(origin).netloc == request.get_host()


@extend_schema(exclude=True)
class McpView(APIView):
    """JSON-RPC endpoint for MCP clients. Token authentication required."""

    authentication_classes = [TokenAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]
    renderer_classes = [JSONRenderer]

    def post(self, request):
        if not _origin_allowed(request):
            return Response({"detail": "Origin not allowed."}, status=403)

        payload, error = protocol.parse_body(request.body)
        if error:
            return Response(error, status=400)

        response, has_response = protocol.handle_payload(payload, request.user)
        if not has_response:
            return HttpResponse(status=202)
        return Response(response)
