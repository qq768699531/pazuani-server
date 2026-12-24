"""The public catalog is a projection. Only allowlisted requests reach the editor."""

from http.client import HTTPConnection, HTTPException
import json
import re
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import render
from django.utils.cache import patch_cache_control
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods


EDITORS = "资料编辑"
ADMINS = "管理员"
READ = re.compile(
    r"assets/[a-zA-Z0-9_-]+\.(?:js|css)|THIRD_PARTY_NOTICES\.txt|"
    r"api/(?:characters(?:/[0-9]+(?:/(?:avatar|portrait))?)?|character-versions|image-versions|"
    r"attribute-icons/[0-9]+|special-types/[0-9]+/icon|resources(?:/model/[0-9]+/(?:avatar|portrait))?|"
    r"stars(?:/[0-9]+)?|atlas|skills|specials|stories|items)"
)
WRITE = {"api/" + route for route in (
    "characters", "character-statistics", "character-initial-values", "skills", "skill-type",
    "skill-effect", "specials", "special-effect", "stories", "items",
)}


def role(user):
    if not user.is_authenticated or not user.is_active:
        return "guest"
    if user.is_superuser:
        return "admin"
    groups = set(user.groups.values_list("name", flat=True))
    return "admin" if ADMINS in groups else "editor" if EDITORS in groups else "guest"


def restrict_wiki(get_response):
    def middleware(request):
        if request.path.startswith("/admin/wiki/") and role(request.user) == "guest":
            return HttpResponseForbidden() if request.user.is_authenticated else redirect_to_login(request.path)
        if request.path.startswith("/admin/accounts/") and not request.user.is_superuser:
            return HttpResponseForbidden()
        response = get_response(request)
        if request.path == "/admin/logout/" and request.method == "POST":
            response["Clear-Site-Data"] = '"cache"'
        return response
    return middleware


def internal(request, path):
    game = settings.GAME
    origin = game["public_origin"]
    headers = {"Host": urlsplit(origin).netloc, "X-Forwarded-Proto": urlsplit(origin).scheme,
               "X-Real-IP": request.META["REMOTE_ADDR"], "X-Pazuani-Gateway": settings.GATEWAY_KEY}
    if request.method == "POST":
        if request.content_type != "application/json":
            return JsonResponse({"error": "需要 JSON 请求"}, status=400)
        headers.update({"Origin": origin, "Content-Type": "application/json"})
    elif request.headers.get("If-None-Match"):
        headers["If-None-Match"] = request.headers["If-None-Match"]
    conn = HTTPConnection(game["bind"], game.get("port", 80), timeout=55)
    try:
        query = request.GET.urlencode()
        conn.request(request.method, path + ("?" + query if query else ""),
                     request.body if request.method == "POST" else None, headers)
        result = conn.getresponse()
        response = HttpResponse(result.read(), status=result.status, content_type=result.getheader("Content-Type"))
        for key in ("Cache-Control", "ETag", "Content-Security-Policy"):
            if result.getheader(key):
                response[key] = result.getheader(key)
        return response
    except (OSError, HTTPException):
        return JsonResponse({"error": "游戏服务暂时不可用"}, status=502)
    finally:
        conn.close()


@never_cache
@require_GET
def catalog(request):
    data = internal(request, "/admin/api/public-catalog")
    if data.status_code != 200:
        return data
    return render(request, "catalog.html", {"catalog": json.loads(data.content),
                                           "role": role(request.user), "q": request.GET.get("q", "")})


@require_GET
def picture(request, key, part):
    return internal(request, f"/admin/catalog/{key}/{part}")


@never_cache
@require_GET
def editor(request):
    access = role(request.user)
    if access == "guest":
        return HttpResponseForbidden() if request.user.is_authenticated else redirect_to_login(request.path)
    response = internal(request, "/admin/")
    if response.status_code == 200:
        meta = (f'<meta name="portal-role" content="{access}">'
                f'<meta name="csrf-token" content="{get_token(request)}">')
        response.content = response.content.replace(b"</head>", meta.encode() + b"</head>", 1)
    return response


@require_http_methods(["GET", "POST"])
def proxy(request, route):
    access = role(request.user)
    allowed = READ.fullmatch(route) if request.method == "GET" else route in WRITE
    if access == "guest" or (access != "admin" and not allowed):
        return JsonResponse({"error": "请登录或联系管理员授权"}, status=403)
    response = internal(request, "/admin/" + route)
    patch_cache_control(response, private=True)
    return response
