from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import include, path, re_path

from . import views

urlpatterns = [
    path("admin/", views.catalog),
    path("admin/login/", auth.LoginView.as_view(template_name="login.html")),
    path("admin/logout/", auth.LogoutView.as_view()),
    path("admin/password/", auth.PasswordChangeView.as_view(template_name="password.html", success_url="/admin/")),
    path("admin/accounts/", admin.site.urls),
    path("admin/wiki/", include("wiki.urls")),
    path("admin/editor/", views.editor),
    re_path(r"^admin/catalog/(?P<key>[1-9][0-9]{0,9})/(?P<part>avatar|portrait)$", views.picture),
    re_path(r"^admin/(?P<route>api/[a-zA-Z0-9/_-]+|assets/[a-zA-Z0-9_.-]+|THIRD_PARTY_NOTICES\.txt)$", views.proxy),
]
