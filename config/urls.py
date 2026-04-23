
from django.contrib import admin
from django.urls import path, include
from django.conf import settings

urlpatterns = [
    path('admin/', admin.site.urls),
    path('s1/', include('section1_diagnose.urls')),
    path('s3/', include('section3_multitenant.urls')),
]

if settings.DEBUG:
    import debug_toolbar
    urlpatterns += [path('__debug__/', include(debug_toolbar.urls))]
    urlpatterns += [path('silk/', include('silk.urls', namespace='silk'))]
